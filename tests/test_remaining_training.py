import gzip
import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest
from gensim.models import Word2Vec
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from analytics.embeddings.scripts.classify_tech import classify_stories
from analytics.forecast import run_forecasts
from db.models import TechForecast, TechMetrics
from db.queries import count_tech_thread_comments, iter_tech_thread_comments
from hackernews_handler import HNHandler
from scripts import remaining_training as job
from tests.conftest import write_jsonl


def test_count_matches_stream_including_replies_below_deleted_parents(classified_db):
    engine = create_engine(classified_db)
    with Session(engine) as session:
        assert count_tech_thread_comments(session) == len(list(iter_tech_thread_comments(session))) == 4
    engine.dispose()


@pytest.mark.parametrize("with_refresh", [False, True])
def test_remaining_job_runs_on_copy_and_monitor_is_read_only(tmp_path, run_cli, capsys, with_refresh):
    rng = np.random.default_rng(42)
    start = datetime(2025, 1, 6, tzinfo=UTC)
    items = []
    for week in range(20):
        for offset, title in enumerate(["Rust internals", "Python tools", "General news"]):
            sid = week * 3 + offset + 1
            items.append({"id": sid, "type": "story", "title": title,
                          "time": int((start + timedelta(weeks=week, hours=12)).timestamp()),
                          "descendants": int(rng.poisson(25 if offset == 0 else 8))})
            if offset < 2:
                items.append({"id": 1000 + sid, "type": "comment", "parent": sid,
                              "time": items[-1]["time"] + 1, "text": title.split()[0] + " is great!"})
    source = tmp_path / "source.db"
    engine = create_engine(f"sqlite:///{source.as_posix()}")
    HNHandler(engine).ingest_from_path(write_jsonl(tmp_path / "items.jsonl", items))
    with Session(engine) as session:
        classify_stories(session)
        weekly, _, _ = run_forecasts(session, coverage_start=start, coverage_end=start + timedelta(weeks=20))
        assert weekly.week.nunique() == 20
    engine.dispose()
    source_before = source.read_bytes()
    vectors = tmp_path / "context.kv"
    model = Word2Vec([["rust", "python", "code"]] * 10, vector_size=4, min_count=1, workers=1, seed=42)
    model.wv.save(str(vectors), separately=["vectors"])
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"complete": True, "start_utc": start.isoformat(),
        "end_exclusive_utc": (start + timedelta(weeks=20)).isoformat(),
        "downloaded": {"story": 60, "comment": 40}}), encoding="utf-8")
    output = tmp_path / "result"
    arguments = ["--output", output, "--source-db", source, "--context-model", vectors,
                 "--dataset-manifest", manifest, "--min-irr-stories", "2", "--max-memory-mib", "0"]
    if with_refresh:
        refresh = tmp_path / "refresh"
        refresh.mkdir()
        timestamp = int((start + timedelta(weeks=20, hours=12)).timestamp())
        updated = [dict(items[0], title="Python internals"), dict(items[1], deleted=True),
                   {"id": 5000, "type": "story", "title": "Rust tools", "time": timestamp, "descendants": 15},
                   {"id": 5001, "type": "comment", "parent": 5000, "text": "Rust is wonderful!", "time": timestamp + 1}]
        with gzip.open(refresh / "items.jsonl.gz", "wt", encoding="utf-8") as handle:
            handle.write("\n".join(json.dumps(item) for item in updated) + "\n")
        (refresh / "manifest.json").write_text(json.dumps({"complete": True,
            "start_utc": (start + timedelta(weeks=19)).isoformat(),
            "end_exclusive_utc": (start + timedelta(weeks=21)).isoformat(),
            "downloaded": {"story": 2, "comment": 2}}), encoding="utf-8")
        arguments += ["--refresh-dir", refresh]
    assert run_cli(job.main, *arguments) == 0
    state = job.read_state(output)
    assert state["status"] == "completed" and state["completed_stages"] == list(job.STAGES)
    assert source.read_bytes() == source_before
    result = json.loads((output / "results.json").read_text(encoding="utf-8"))
    assert (result["counts"]["stories"], result["counts"]["comments"]) == (60 + with_refresh, 40 + with_refresh)
    if with_refresh:
        assert result["coverage"]["refresh"]["new_ids"] == {"story": 1, "comment": 1}
        assert result["coverage"]["refresh"]["overlapping_ids"] == {"story": 1, "comment": 1}
        from db.models import Comment, Story, Tech, story_tech
        check_engine = create_engine(f"sqlite:///{(output / 'hn.db').as_posix()}")
        with Session(check_engine) as session:
            assert session.get(Story, 1).title == "Python internals"
            assert session.get(Comment, 1001).deleted is True
            names = session.scalars(select(Tech.name).join(story_tech).where(story_tech.c.story_id == 1)).all()
            assert names == ["python"]
        check_engine.dispose()
    assert result["counts"]["irr_available"] >= 1
    result_engine = create_engine(f"sqlite:///{(output / 'hn.db').as_posix()}")
    with Session(result_engine) as session:
        assert session.scalar(select(TechMetrics.sentiment_n).where(TechMetrics.sentiment_n > 0))
        assert len(session.scalars(select(TechForecast)).all()) == result["counts"]["technologies"]
    result_engine.dispose()
    before_monitor = (output / "state.json").read_bytes()
    assert run_cli(job.main, "--output", output, "--monitor", "--once") == 0
    assert (output / "state.json").read_bytes() == before_monitor
    assert "МОНИТОР" in capsys.readouterr().out
    assert run_cli(job.main, *arguments) == 0  # Resume uses completed stages safely.


@pytest.mark.parametrize("start,end,complete", [
    ("2025-01-21T00:00:00+00:00", "2025-01-27T00:00:00+00:00", True),
    ("2025-01-13T00:00:00+00:00", "2025-01-19T00:00:00+00:00", True),
    ("2025-01-13T00:00:00+00:00", "2025-01-27T00:00:00+00:00", False),
])
def test_refresh_rejects_gaps_shorter_coverage_and_incomplete_downloads(tmp_path, start, end, complete):
    base = {"start_utc": "2025-01-06T00:00:00+00:00", "end_exclusive_utc": "2025-01-20T00:00:00+00:00"}
    (tmp_path / "manifest.json").write_text(json.dumps({"complete": complete,
        "start_utc": start, "end_exclusive_utc": end}), encoding="utf-8")
    with pytest.raises(ValueError):
        job.refresh_inputs(tmp_path, base)


def test_lightweight_monitor_import_and_memory_guard(tmp_path):
    code = "import scripts.remaining_training,sys; assert not {'numpy','gensim','pandas'} & set(sys.modules)"
    subprocess.run([sys.executable, "-c", code], check=True, capture_output=True)
    code = ("import time; from pathlib import Path; from scripts.remaining_training import JobProgress; "
            f"directory=Path({str(tmp_path)!r}); "
            "progress=JobProgress(directory,limit_mib=1); progress.__enter__(); time.sleep(8)")
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, timeout=15)
    assert result.returncode == 137
    assert job.read_state(tmp_path)["status"] == "failed"
    assert "Memory limit" in job.read_state(tmp_path)["error"]


def test_job_marks_failures_and_rejects_changed_inputs(tmp_path):
    with pytest.raises(RuntimeError, match="test"), job.JobProgress(tmp_path, signature="one"):
        raise RuntimeError("test")
    assert job.read_state(tmp_path)["status"] == "failed"
    with pytest.raises(ValueError, match="inputs changed"):
        job.JobProgress(tmp_path, signature="two")


def test_monitor_sanitizes_text_and_fits_window():
    state = {"schema": "analytics-1", "completed_stages": [], "status": "running", "pid": 1,
             "phase": "irr_negbin", "iteration": 4, "current": "\x1b[2Jmalicious",
             "max_memory_mib": 3072, "memory_mib": 100, "updated_at": 10**12}
    text = job.render_state(state, width=80, height=24)
    assert "\x1b" not in text
    assert len(text.splitlines()) <= 23
    assert "Ctrl+C" in text
