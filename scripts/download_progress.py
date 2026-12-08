"""Small atomic telemetry snapshots; queue transactions remain the durable source."""
import copy
import json
import os
import sys
import threading
import time
from collections import deque
from pathlib import Path

from utils.clean_text import clean_text


def preview(value, limit=180):
    text = " ".join(clean_text(str(value) if value is not None else "").split())
    return "".join(char for char in text if char.isprintable())[:limit]


class DownloadProgress:
    def __init__(self, directory, config, initial, covered_seconds=0, interval=0.5):
        self.path = Path(directory) / "progress.json"
        self.interval = interval
        self.lock = threading.RLock()
        self.stopping = threading.Event()
        self.thread = None
        self.started = time.monotonic()
        self.samples = deque([(self.started, initial["items"].get("done", 0))], maxlen=512)
        self.data = {
            "schema": 1, "pid": os.getpid(), "executable": sys.executable,
            "started_at": time.time(), "running": True, "state": "running", "phase": "discovery",
            "start_utc": initial["start_utc"], "end_exclusive_utc": initial["end_exclusive_utc"],
            "windows": dict(initial["windows"]), "items": dict(initial["items"]),
            "downloaded": dict(initial["downloaded"]),
            "covered_seconds": covered_seconds, "period_seconds": config["end"] - config["start"],
            "current_window": None, "active": {}, "recent": [], "last_object": None,
            "exported": 0, "export_total": 0, "error": None,
        }

    def __enter__(self):
        self.publish()
        self.thread = threading.Thread(target=self._loop, name="download-progress", daemon=True)
        self.thread.start()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.stopping.set()
        if self.thread:
            self.thread.join()
        with self.lock:
            self.data["running"] = False
            self.data["active"].clear()
            if exc_type is not None:
                self.data["state"] = "interrupted" if issubclass(exc_type, KeyboardInterrupt) else "failed"
                self.data["error"] = preview(str(exc) or exc_type.__name__, 400)
            elif self.data["state"] == "running":
                self.data["state"] = "paused"
        self.publish()

    def _loop(self):
        while not self.stopping.wait(self.interval):
            self.publish()

    def snapshot(self):
        with self.lock:
            result = copy.deepcopy(self.data)
            now = time.monotonic()
            while len(self.samples) > 1 and self.samples[1][0] < now - 30:
                self.samples.popleft()
            then, done = self.samples[0]
            elapsed = max(0.001, now - then)
            result["rate"] = max(0, result["items"].get("done", 0) - done) / elapsed
            result["elapsed_seconds"] = now - self.started
            result["updated_at"] = time.time()
            result["active"] = sorted(result["active"].values(), key=lambda row: row["id"], reverse=True)
            return result

    def publish(self):
        temporary = self.path.with_name(f".progress-{os.getpid()}.tmp")
        try:
            temporary.write_text(json.dumps(self.snapshot(), ensure_ascii=False), encoding="utf-8")
            temporary.replace(self.path)
        except OSError:
            # Telemetry is optional. A briefly open Windows reader must not abort the download.
            pass

    def phase(self, phase):
        with self.lock:
            self.data["phase"] = phase
            if phase == "fetch":
                self.samples.clear()
                self.samples.append((time.monotonic(), self.data["items"].get("done", 0)))

    def begin_window(self, start, end):
        with self.lock:
            self.data["current_window"] = {"start": start, "end": end}

    def discovered(self, start, end, *, split, inserted=0, new_windows=0):
        with self.lock:
            counts = self.data["windows"]
            counts["pending"] = counts.get("pending", 0) - 1 + new_windows
            key = "split" if split else "done"
            counts[key] = counts.get(key, 0) + 1
            if not split:
                self.data["covered_seconds"] += end - start
            items = self.data["items"]
            items["pending"] = items.get("pending", 0) + inserted

    def retried(self, count):
        with self.lock:
            items = self.data["items"]
            items["error"] = items.get("error", 0) - count
            items["pending"] = items.get("pending", 0) + count

    def started_item(self, job):
        item_id, kind, root, parent = job
        with self.lock:
            self.data["active"][item_id] = {
                "id": item_id, "kind": kind, "root_id": root, "parent_id": parent,
                "started_at": time.time(), "state": "waiting", "attempt": 1,
            }

    def request_state(self, item_id, state, attempt=1):
        with self.lock:
            if row := self.data["active"].get(item_id):
                row.update(state=state, attempt=attempt)

    def completed_item(self, job, value, inserted, eligible):
        item_id, kind, root, _ = job
        with self.lock:
            self.data["active"].pop(item_id, None)
            counts = self.data["items"]
            counts["pending"] = counts.get("pending", 0) - 1 + inserted
            counts["done"] = counts.get("done", 0) + 1
            if eligible:
                kinds = self.data["downloaded"]
                kinds[kind] = kinds.get(kind, 0) + 1
            item = {"id": item_id, "kind": kind, "root_id": root,
                    "text": preview(value.get("title") or value.get("text") or "[deleted / empty]"),
                    "at": time.time()}
            self.data["last_object"] = item
            self.data["recent"] = [item, *self.data["recent"][:5]]
            self.samples.append((time.monotonic(), counts["done"]))

    def failed_item(self, job, error):
        with self.lock:
            self.data["active"].pop(job[0], None)
            counts = self.data["items"]
            counts["pending"] = counts.get("pending", 0) - 1
            counts["error"] = counts.get("error", 0) + 1
            self.data["error"] = preview(str(error), 400)

    def begin_export(self):
        with self.lock:
            self.data["phase"] = "export"
            self.data["export_total"] = sum(self.data["downloaded"].values())
            self.data["exported"] = 0

    def exported(self, count):
        with self.lock:
            self.data["exported"] = count

    def finish(self, complete):
        with self.lock:
            self.data["phase"] = "complete" if complete else self.data["phase"]
            self.data["state"] = "complete" if complete else "paused"
