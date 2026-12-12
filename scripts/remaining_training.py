"""Run the remaining analytics and monitor an independent local job."""
import argparse
import csv
import hashlib
import json
import logging
import math
import os
import shutil
import sqlite3
import sys
import threading
import time
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

from scripts.download_monitor import bar, enable_ansi, number, percent, quit_pressed, safe_line
from utils.training_resources import rss_bytes

STAGES = ("prepare", "profiles", "forecast", "verify")
PHASES = {
    "prepare": "Копия подготовленной базы", "story_stats": "Статистика статей",
    "ingest": "Импорт докачки", "classify": "Обновление связей технологий",
    "neighbors": "Соседи Word2Vec и карта технологий", "irr_read": "Чтение статей для IRR",
    "irr_features": "Распознавание технологий для IRR", "irr_poisson": "IRR: начальная модель Пуассона",
    "irr_negbin": "IRR: отрицательная биномиальная модель", "sentiment": "VADER и частоты слов",
    "publish": "Сохранение метрик", "weekly": "Недельные агрегаты",
    "forecast": "Подбор и проверка прогнозов", "verify": "Проверка результатов", "complete": "Завершено",
}


def now():
    return datetime.now(UTC).isoformat()


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False, default=str), encoding="utf-8")
    for attempt in range(5):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(.02)


@contextmanager
def job_lock(directory):
    with (directory / ".analytics.lock").open("a+b") as handle:
        handle.seek(0, 2)
        if not handle.tell():
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise RuntimeError("Another analytics job is using this directory") from error
        yield


class JobProgress:
    def __init__(self, directory, *, limit_mib=3072, signature=None):
        self.directory = Path(directory)
        self.path = self.directory / "state.json"
        self.lock = threading.RLock()
        self.stopping = threading.Event()
        self.thread = None
        previous = json.loads(self.path.read_text(encoding="utf-8")) if self.path.is_file() else {}
        if previous.get("signature") != signature and previous:
            raise ValueError("Job inputs changed; use a different output directory")
        self.data = previous or {"schema": "analytics-1", "completed_stages": [], "started_at": now()}
        self.data.update(status="running", pid=os.getpid(), signature=signature,
                         resumed_at=now(), error=None, max_memory_mib=limit_mib)
        self.started = time.monotonic()
        self.last_wall, self.last_cpu = self.started, time.process_time()

    def __enter__(self):
        self.save()
        self.thread = threading.Thread(target=self._heartbeat, name="analytics-progress", daemon=True)
        self.thread.start()
        return self

    def save(self):
        with self.lock:
            wall, cpu = time.monotonic(), time.process_time()
            memory = rss_bytes()
            memory_mib = memory / 1024 ** 2 if memory is not None else None
            self.data.update(updated_at=time.time(), elapsed_seconds=wall - self.started, memory_mib=memory_mib)
            if memory_mib is not None:
                self.data["observed_peak_memory_mib"] = max(
                    self.data.get("observed_peak_memory_mib", 0), memory_mib)
            if wall - self.last_wall >= .25:
                self.data["cpu_percent"] = min(100, 100 * max(0, cpu - self.last_cpu)
                    / (wall - self.last_wall) / (os.cpu_count() or 1))
                self.last_wall, self.last_cpu = wall, cpu
            write_json(self.path, self.data)

    def _heartbeat(self):
        while not self.stopping.wait(1):
            try:
                self.save()
                with self.lock:
                    limit, memory = self.data["max_memory_mib"], self.data["memory_mib"]
                    if limit and memory is not None and memory > limit:
                        self.data.update(status="failed", error=f"Memory limit exceeded: {memory:.0f} > {limit} MiB")
                        self.save()
                        print(self.data["error"], file=sys.stderr, flush=True)
                        os._exit(137)  # Only this job; its SQLite transaction recovers on restart.
            except OSError:
                pass  # A temporarily open viewer must not interrupt calculations.

    def report(self, event):
        with self.lock:
            if event.get("phase") != self.data.get("phase"):
                for key in ("current", "iteration", "processed", "total", "features"):
                    self.data.pop(key, None)
            self.data.update(event)

    def begin(self, name):
        with self.lock:
            self.data.update(stage=name, stage_started_at=now())
            self.report({"phase": name, "processed": None, "total": None})
            self.save()
        logging.info("Starting stage: %s", name)

    def complete_stage(self, name):
        with self.lock:
            if name not in self.data["completed_stages"]:
                self.data["completed_stages"].append(name)
            self.save()
        logging.info("Completed stage: %s", name)

    def __exit__(self, kind, error, tb):
        self.stopping.set()
        if self.thread:
            self.thread.join()
        with self.lock:
            if kind is not None:
                self.data.update(status="interrupted" if issubclass(kind, KeyboardInterrupt) else "failed",
                                 error=str(error), failed_at=now())
            else:
                self.data.update(status="completed", phase="complete", completed_at=now())
            self.save()


def read_state(directory):
    try:
        data = json.loads((Path(directory) / "state.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) and data.get("schema") == "analytics-1" else None
    except (OSError, ValueError):
        return None


def render_state(data, width=100, height=30):
    width = max(30, min(width - 1, 132))
    lines = ["HN ANALYTICS  |  МОНИТОР РАСЧЁТОВ", "─" * (width - 1)]
    if data is None:
        lines += ["Ожидание запуска. Состояние ещё не опубликовано."]
    else:
        completed = len(data["completed_stages"])
        phase = data.get("phase", data.get("stage", "prepare"))
        lines += [f"Статус: {data['status']}  |  PID: {data['pid']}",
                  f"Этап: {PHASES.get(phase, phase)}", "",
                  f"Завершено этапов: {completed}/{len(STAGES)} (это не процент времени)",
                  bar(percent(completed, len(STAGES)), 28)]
        if data.get("total"):
            lines += ["Прогресс текущей операции:", bar(percent(data.get("processed") or 0, data["total"]), 28),
                      f"Обработано: {number(data.get('processed') or 0)} / {number(data['total'])}"]
        elif data.get("iteration"):
            lines += [f"Итерация подбора: {data['iteration']} (до сходимости)"]
        else:
            lines += ["Текущая операция: выполняется; точный процент пока неизвестен."]
        if data.get("current"):
            lines += [f"Сейчас: {data['current']}"]
        memory = data.get("memory_mib")
        lines += ["", f"RAM: {memory:.0f} МиБ / лимит {data['max_memory_mib']} МиБ" if memory is not None else "RAM: —",
                  f"CPU: {data.get('cpu_percent', 0):.1f}% всего процессора",
                  f"Время текущего запуска: {data.get('elapsed_seconds', 0) / 60:.1f} мин"]
        if data.get("error"):
            lines += ["", f"Ошибка: {data['error']}"]
        elif data["status"] == "completed":
            lines += ["", "Расчёты завершены. Отчёт: results.json"]
        elif time.time() - data.get("updated_at", 0) > 5:
            lines += ["", "Нет свежих обновлений. Проверьте analysis-errors.log."]
    lines += ["", "Q / Ctrl+C — закрыть только монитор; фоновый расчёт продолжится."]
    if len(lines) >= height:
        lines = lines[:max(1, height - 3)] + lines[-2:]
    return "\n".join(safe_line(line, width) for line in lines)


def monitor(directory, once=False):
    ansi = enable_ansi() if not once else False
    previous = None
    if ansi:
        sys.stdout.write("\x1b[2J\x1b[H\x1b[?25l")
    try:
        while True:
            previous = read_state(directory) or previous
            size = shutil.get_terminal_size((100, 30))
            frame = render_state(previous, size.columns, size.lines)
            if ansi:
                sys.stdout.write("\x1b[H" + frame + "\x1b[J")
                sys.stdout.flush()
            else:
                print(frame, flush=True)
            if once or not sys.stdout.isatty() or quit_pressed():
                return 0
            time.sleep(1)
    except KeyboardInterrupt:
        return 0
    finally:
        if ansi:
            sys.stdout.write("\x1b[?25h\n")
            sys.stdout.flush()


def refresh_inputs(directory, coverage):
    directory = Path(directory).resolve()
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    if not manifest.get("complete") or manifest.get("comments") != coverage.get("comments"):
        raise ValueError("Refresh must be complete and use the same comments policy")
    start, end = (datetime.fromisoformat(manifest[key]) for key in ("start_utc", "end_exclusive_utc"))
    base_start, base_end = (datetime.fromisoformat(coverage[key]) for key in ("start_utc", "end_exclusive_utc"))
    if not base_start <= start <= base_end <= end or start >= end:
        raise ValueError("Refresh coverage must overlap the base and extend it without a gap")
    payload = directory / "items.jsonl.gz"
    with payload.open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    return {"directory": str(directory), "manifest": manifest, "payload_sha256": digest}


def merge_refresh(engine, refresh, coverage, progress):
    """Upsert a completed overlap snapshot and verify the union of primary keys."""
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session

    from analytics.embeddings.scripts.classify_tech import classify_stories
    from db.models import Comment, Story
    from hackernews_handler import HNHandler
    from utils.io import iter_jsonl

    progress({"phase": "ingest", "processed": None, "total": None})
    payload = Path(refresh["directory"]) / "items.jsonl.gz"
    ids = {"story": set(), "comment": set()}
    for item in iter_jsonl(payload):
        kind, item_id = item.get("type"), item.get("id")
        if kind not in ids or type(item_id) is not int or item_id in ids[kind]:
            raise ValueError("Refresh contains unsupported or duplicate item IDs")
        ids[kind].add(item_id)
    if {kind: len(values) for kind, values in ids.items()} != refresh["manifest"]["downloaded"]:
        raise ValueError("Refresh payload does not match its manifest")
    expected, overlap = {}, {}
    with Session(engine) as session:
        for kind, model in (("story", Story), ("comment", Comment)):
            before = session.scalar(select(func.count()).select_from(model))
            if before != coverage["downloaded"][kind]:
                raise ValueError("Base database population does not match its manifest")
            values = sorted(ids[kind])
            overlap[kind] = sum(session.scalar(select(func.count()).select_from(model).where(
                model.id.in_(values[start:start + 500]))) for start in range(0, len(values), 500))
            expected[kind] = before + len(values) - overlap[kind]
    HNHandler(engine).ingest_from_path(payload)
    progress({"phase": "classify", "processed": None, "total": None})
    with Session(engine) as session:
        classify_stories(session)
        actual = {kind: session.scalar(select(func.count()).select_from(model))
                  for kind, model in (("story", Story), ("comment", Comment))}
    if actual != expected:
        raise ValueError("Merged population differs from the verified union of IDs")
    merged = {key: value for key, value in coverage.items() if key not in ("windows", "items")}
    return {**merged, "end_exclusive_utc": refresh["manifest"]["end_exclusive_utc"],
            "downloaded": actual, "complete": True,
            "refresh": {"payload_sha256": refresh["payload_sha256"],
                        "coverage": refresh["manifest"], "overlapping_ids": overlap,
                        "new_ids": {kind: len(ids[kind]) - overlap[kind] for kind in ids}},
            "coverage": coverage.get("coverage", "") + " Overlap refreshed by ID; counts are the merged population."}


def run_job(args):
    from sqlalchemy import delete, func, select
    from sqlalchemy.orm import Session

    from analytics.embeddings.scripts.precompute import precompute
    from analytics.forecast import run_forecasts
    from db.models import Comment, Story, Tech, TechForecast, TechMetrics
    from db.session import get_engine

    source, model = args.source_db.resolve(), args.context_model.resolve()
    if not source.is_file() or not model.is_file():
        raise ValueError("Source database and trained context vectors must exist")
    coverage = json.loads(args.dataset_manifest.read_text(encoding="utf-8"))
    if not coverage.get("complete"):
        raise ValueError("A completed source dataset is required")
    model_files = {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                   for path in model.parent.glob(model.name + "*") if path.is_file()}
    config = {"source": str(source), "source_size": source.stat().st_size,
              "source_mtime": source.stat().st_mtime_ns, "context_model": str(model),
              "model_sha256": model_files, "coverage": coverage,
              "threshold": args.threshold, "aspect_threshold": args.aspect_threshold,
              "min_irr_stories": args.min_irr_stories}
    refresh_directory = getattr(args, "refresh_dir", None)
    refresh = refresh_inputs(refresh_directory, coverage) if refresh_directory else None
    if refresh:
        config["refresh"] = refresh
    signature = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
    args.output.mkdir(parents=True, exist_ok=True)
    with job_lock(args.output), JobProgress(args.output, limit_mib=args.max_memory_mib, signature=signature) as job:
        write_json(args.output / "inputs.json", config)
        database = args.output / "hn.db"
        if "prepare" not in job.data["completed_stages"]:
            job.begin("prepare")
            temporary = database.with_suffix(".db.part")
            with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src, \
                    closing(sqlite3.connect(temporary)) as dst:
                src.backup(dst, pages=256, progress=lambda status, left, total: job.report(
                    {"phase": "prepare", "processed": total - left, "total": total}))
            temporary.replace(database)
            if refresh:
                merge_engine = get_engine("sqlite:///" + database.as_posix())
                try:
                    coverage = merge_refresh(merge_engine, refresh, coverage, job.report)
                finally:
                    merge_engine.dispose()
            write_json(args.output / "manifest.json", coverage)
            job.complete_stage("prepare")
        elif not database.is_file():
            raise ValueError("The prepared database is missing; use a fresh output directory")
        elif refresh:
            coverage = json.loads((args.output / "manifest.json").read_text(encoding="utf-8"))
        engine = get_engine("sqlite:///" + database.as_posix())
        try:
            if "profiles" not in job.data["completed_stages"]:
                job.begin("profiles")
                report = {}
                with Session(engine) as session:
                    counts = precompute(session, context_model=str(model), threshold=args.threshold,
                                        aspect_threshold=args.aspect_threshold, lemmatize=False,
                                        min_irr_stories=args.min_irr_stories, progress=job.report, irr_report=report)
                    failures = session.scalar(select(func.count()).select_from(TechMetrics).where(
                        TechMetrics.irr_status == "model_failed"))
                    if failures:
                        raise RuntimeError(f"IRR fit failed for {failures} technologies: {report.get('error')}")
                write_json(args.output / "profiles.json", counts)
                write_json(args.output / "irr.json", report)
                if report.get("coefficients"):
                    with (args.output / "irr-coefficients.csv").open("w", encoding="utf-8-sig", newline="") as handle:
                        writer = csv.DictWriter(handle, fieldnames=list(report["coefficients"][0]))
                        writer.writeheader()
                        writer.writerows(report["coefficients"])
                job.complete_stage("profiles")
            if "forecast" not in job.data["completed_stages"]:
                job.begin("forecast")
                with Session(engine) as session:
                    weekly, results, predictions = run_forecasts(
                        session, coverage_start=coverage["start_utc"], coverage_end=coverage["end_exclusive_utc"],
                        progress=job.report)
                    weekly.to_csv(args.output / "weekly_shares.csv", index=False)
                    predictions.to_csv(args.output / "backtest.csv", index=False)
                    write_json(args.output / "forecasts.json", results)
                    session.execute(delete(TechForecast))
                    for key, tech_id in session.execute(select(Tech.name, Tech.id)):
                        session.add(TechForecast(tech_id=tech_id, payload=results.get(key, {
                            "status": "insufficient_data", "weeks": 0, "mentions": 0}),
                            computed_at=datetime.now(UTC).replace(tzinfo=None)))
                    session.commit()
                job.complete_stage("forecast")
            job.begin("verify")
            with Session(engine) as session:
                summary = {"stories": session.scalar(select(func.count()).select_from(Story)),
                           "comments": session.scalar(select(func.count()).select_from(Comment)),
                           "technologies": session.scalar(select(func.count()).select_from(Tech)),
                           "profiles": session.scalar(select(func.count()).select_from(TechMetrics)),
                           "forecasts": session.scalar(select(func.count()).select_from(TechForecast)),
                           "irr_available": session.scalar(select(func.count()).select_from(TechMetrics).where(
                               TechMetrics.irr_status == "available"))}
                if summary["profiles"] != summary["technologies"] or summary["forecasts"] != summary["technologies"]:
                    raise ValueError("Incomplete derived tables")
                if (summary["stories"], summary["comments"]) != (
                        coverage["downloaded"]["story"], coverage["downloaded"]["comment"]):
                    raise ValueError("Source population changed")
                rows = session.execute(select(Tech.name, TechMetrics).join(TechMetrics)).all()
                metrics = [{"tech": key, **{c.name: getattr(values, c.name) for c in TechMetrics.__table__.columns}}
                           for key, values in rows]
            write_json(args.output / "tech_metrics.json", metrics)
            write_json(args.output / "results.json", {"completed_at": now(), "database": str(database),
                       "counts": summary, "context_model": str(model), "coverage": coverage,
                       "method": "VADER, negative-binomial IRR, Word2Vec neighbors and chronological weekly forecasts"})
            job.complete_stage("verify")
        finally:
            engine.dispose()
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source-db", type=Path)
    parser.add_argument("--context-model", type=Path)
    parser.add_argument("--dataset-manifest", type=Path)
    parser.add_argument("--refresh-dir", type=Path, help="Completed overlapping snapshot to merge before calculations")
    parser.add_argument("--threshold", type=float, default=.05)
    parser.add_argument("--aspect-threshold", type=float, default=.05)
    parser.add_argument("--min-irr-stories", type=int, default=30)
    parser.add_argument("--max-memory-mib", type=int, default=3072)
    parser.add_argument("--monitor", action="store_true")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    if args.monitor:
        return monitor(args.output, args.once)
    if not all((args.source_db, args.context_model, args.dataset_manifest)):
        parser.error("--source-db, --context-model and --dataset-manifest are required for calculation")
    if (args.max_memory_mib < 0 or not math.isfinite(args.threshold) or not 0 <= args.threshold <= 1
            or not math.isfinite(args.aspect_threshold) or not 0 <= args.aspect_threshold <= 1
            or args.min_irr_stories < 1):
        parser.error("Invalid memory limit or threshold")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stdout)
    try:
        return run_job(args)
    except Exception:
        logging.exception("Analytics job failed")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
