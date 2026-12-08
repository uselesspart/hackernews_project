import json

import pytest

from scripts import backfill
from scripts.download_monitor import percent, render
from scripts.download_progress import DownloadProgress
from tests.test_backfill import FakeApi, configured, enqueue


def tracker(directory, connection, config):
    covered = connection.execute(
        "SELECT coalesce(sum(stop-start),0) FROM windows WHERE state='done'").fetchone()[0]
    return DownloadProgress(directory, config, backfill.status(connection), covered_seconds=covered, interval=0.01)


def test_discovery_coverage_uses_time_not_number_of_split_windows(tmp_path):
    connection, config = configured(tmp_path)
    start = config["start"]
    with connection:
        connection.execute("INSERT INTO windows(start,stop) VALUES(?,?)", (start, start + 4))

    class Search:
        def search(self, a, b):
            return {"hits": [{"objectID": str(a), "created_at_i": a}], "nbHits": 1,
                    "exhaustiveNbHits": b - a <= 2}

    with tracker(tmp_path, connection, config) as progress:
        backfill.discover(connection, Search(), limit=2, progress=progress)
        data = progress.snapshot()
        assert data["covered_seconds"] == 2  # one of two equal leaf intervals
        assert data["windows"] == backfill.status(connection)["windows"]
        assert data["items"]["pending"] == 1
        progress.finish(False)
    with tracker(tmp_path, connection, config) as resumed:
        assert resumed.snapshot()["covered_seconds"] == 2
        backfill.discover(connection, Search(), progress=resumed)
        assert resumed.snapshot()["covered_seconds"] == 4
    connection.close()


def test_growing_tree_progress_matches_committed_queue_and_export(tmp_path):
    connection, config = configured(tmp_path)
    enqueue(connection)
    timestamp = config["start"] + 1
    api = FakeApi({
        100: {"id": 100, "type": "story", "title": "Rust", "time": timestamp, "kids": [200]},
        200: {"id": 200, "type": "comment", "parent": 100, "time": timestamp,
              "text": "Great work", "kids": [201, 202, 203]},
        **{i: {"id": i, "type": "comment", "parent": 200, "time": timestamp, "text": "Reply"}
           for i in [201, 202, 203]},
    })
    with tracker(tmp_path, connection, config) as progress:
        progress.phase("fetch")
        backfill.fetch_items(connection, config, api, workers=2, limit=1, progress=progress)
        first = progress.snapshot()
        assert percent(first["items"]["done"], sum(first["items"].values())) == 50
        backfill.fetch_items(connection, config, api, workers=2, limit=1, progress=progress)
        second = progress.snapshot()
        assert percent(second["items"]["done"], sum(second["items"].values())) == 40
        backfill.fetch_items(connection, config, api, workers=2, progress=progress)
        data = progress.snapshot()
        assert {k: v for k, v in data["items"].items() if v} == backfill.status(connection)["items"]
        assert data["downloaded"] == {"story": 1, "comment": 4}
        assert not data["active"]
        assert data["last_object"]["kind"] == "comment"
        archive = backfill.export_items(connection, tmp_path, progress=progress)
        assert archive.is_file()
        assert progress.snapshot()["exported"] == progress.snapshot()["export_total"] == 5
        assert progress.snapshot()["state"] != "complete"
        progress.finish(True)
    saved = json.loads((tmp_path / "progress.json").read_text(encoding="utf-8"))
    assert saved["state"] == "complete" and not saved["running"]
    connection.close()


def test_failed_requests_and_resume_do_not_double_count(tmp_path):
    connection, config = configured(tmp_path)
    enqueue(connection)
    with pytest.raises(RuntimeError, match="same command"), tracker(tmp_path, connection, config) as progress:
        backfill.fetch_items(connection, config, FakeApi({100: OSError("offline")}), 1, progress=progress)
    saved = json.loads((tmp_path / "progress.json").read_text(encoding="utf-8"))
    assert saved["state"] == "failed"
    assert saved["items"]["error"] == 1 and not saved["active"]
    with tracker(tmp_path, connection, config) as resumed:
        backfill.fetch_items(connection, config, FakeApi({
            100: {"id": 100, "type": "story", "title": "Rust", "time": config["start"] + 1}
        }), 1, progress=resumed)
        assert resumed.snapshot()["items"] == {"pending": 0, "error": 0, "done": 1}
    connection.close()


def test_active_worker_ids_are_visible_while_request_is_running(tmp_path):
    connection, config = configured(tmp_path)
    enqueue(connection)
    with tracker(tmp_path, connection, config) as progress:
        class Inspect:
            def item(self, item_id):
                active = progress.snapshot()["active"]
                assert [row["id"] for row in active] == [100]
                assert active[0]["kind"] == "story"
                return {"id": 100, "type": "story", "title": "Rust", "time": config["start"] + 1}
        backfill.fetch_items(connection, config, Inspect(), 1, progress=progress)
        assert progress.snapshot()["active"] == []
    connection.close()


def test_telemetry_file_failure_does_not_break_queue(tmp_path, monkeypatch):
    from pathlib import Path
    original = Path.replace

    def busy(path, target):
        if str(target).endswith("progress.json"):
            raise PermissionError("Windows reader has this file open")
        return original(path, target)

    connection, config = configured(tmp_path)
    enqueue(connection)
    monkeypatch.setattr(Path, "replace", busy)
    with tracker(tmp_path, connection, config) as progress:
        backfill.fetch_items(connection, config, FakeApi({
            100: {"id": 100, "type": "story", "title": "Rust", "time": config["start"] + 1}
        }), 1, progress=progress)
        assert backfill.status(connection)["items"] == {"done": 1}
    connection.close()


def test_monitor_does_not_lock_queue_or_use_network(tmp_path, monkeypatch, run_cli, capsys):
    connection, config = configured(tmp_path)
    enqueue(connection)
    with tracker(tmp_path, connection, config):
        pass
    connection.close()
    original = (tmp_path / "download.sqlite3").read_bytes()
    monkeypatch.setattr(backfill, "Api", lambda *a, **k: pytest.fail("Monitor must not make requests"))
    with backfill.exclusive_run(tmp_path):
        assert run_cli(backfill.main, "--output", tmp_path, "--monitor", "--once") == 0
    assert "МОНИТОР" in capsys.readouterr().out
    assert (tmp_path / "download.sqlite3").read_bytes() == original


def test_frame_fits_terminal_and_escapes_remote_control_characters(tmp_path):
    connection, config = configured(tmp_path)
    with tracker(tmp_path, connection, config) as progress:
        for i in range(12):
            progress.started_item((i + 1, "comment", 100, 100))
        data = progress.snapshot()
    data["last_object"] = {"kind": "story", "id": 100, "text": "\x1b[2J\x07\n" + "Title " * 80}
    text = render(data, width=80, height=24)
    assert "\x1b" not in text and "\x07" not in text
    assert len(text.splitlines()) <= 23
    assert all(len(line) <= 79 for line in text.splitlines())
    assert "Ctrl+C" in text
    connection.close()


def test_api_retry_state_is_visible_without_changing_retry_semantics(tmp_path):
    connection, config = configured(tmp_path)
    with tracker(tmp_path, connection, config) as progress:
        progress.started_item((100, "story", 100, None))
        api = backfill.Api(progress=progress)
        api.stop.wait = lambda delay: False
        attempts = []

        class Session:
            def get(self, *args, **kwargs):
                row = progress.snapshot()["active"][0]
                attempts.append((row["state"], row["attempt"]))
                if len(attempts) == 1:
                    raise backfill.requests.ConnectionError("temporary")
                class Response:
                    def raise_for_status(self):
                        pass
                    def json(self):
                        return {"id": 100}
                return Response()

        api.local.session = Session()
        assert api.item(100) == {"id": 100}
        assert attempts == [("http", 1), ("http", 2)]
    connection.close()
