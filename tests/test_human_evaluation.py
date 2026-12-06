import hashlib
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from analytics.calibration import sentiment_thresholds
from analytics.embeddings.scripts.evaluate_tech import dictionary_version
from api.config import Settings
from api.main import create_app
from scripts.evaluate_human_snapshot import evaluate_neighbors, export_snapshot, score


def make_snapshot(path, frozen=None):
    source = json.dumps([{'id': '1:rust', 'story_id': '10', 'comment_id': '1', 'tech': 'rust',
                          'title': 'Rust', 'text': 'Useful compiler', 'split': 'test'},
                         {'id': '2:rust', 'story_id': '11', 'comment_id': '2', 'tech': 'rust',
                          'title': 'Rust', 'text': 'Another compiler', 'split': 'train'}])
    with sqlite3.connect(path) as connection:
        connection.executescript('''
            CREATE TABLE reviewers(id TEXT,name TEXT);
            CREATE TABLE snapshots(dataset TEXT,digest TEXT,content TEXT);
            CREATE TABLE freezes(reviewer TEXT,digest TEXT);
            CREATE TABLE annotations(reviewer TEXT,dataset TEXT,item TEXT,payload TEXT,status TEXT,reviewed_at TEXT);
        ''')
        connection.execute("INSERT INTO reviewers VALUES ('a','Private Reviewer')")
        connection.execute('INSERT INTO snapshots VALUES (?,?,?)',
                           ('comments', hashlib.sha256(source.encode()).hexdigest(), source))
        connection.execute('INSERT INTO annotations VALUES (?,?,?,?,?,?)',
                           ('a', 'comments', '1:rust', json.dumps({'label_comment': 0,
                            'label_tech': 'unattributed'}), 'reviewed', '2026-12-06'))
        connection.execute('INSERT INTO annotations VALUES (?,?,?,?,?,?)',
                           ('a', 'comments', '2:rust', json.dumps({'label_comment': 1,
                            'label_tech': 1}), 'draft', None))
        if frozen:
            connection.execute('INSERT INTO freezes VALUES (?,?)', ('a', frozen))


def test_snapshot_excludes_drafts_and_preserves_unattributed_and_split(tmp_path):
    path = tmp_path / 'annotation.db'
    make_snapshot(path)
    before = path.read_bytes()
    rows, progress, version = export_snapshot(path, tmp_path / 'export')
    assert rows['comments'][0]['label_tech'] is None
    assert rows['comments'][0]['split'] == 'test'
    assert rows['comments'][0]['annotation_source'].startswith('Human-reviewed:')
    assert progress['comments']['completed'] == 1
    assert progress['comments']['total'] == 2
    assert version == dictionary_version()
    assert path.read_bytes() == before


def test_source_corruption_is_rejected(tmp_path):
    path = tmp_path / 'annotation.db'
    make_snapshot(path)
    with sqlite3.connect(path) as connection:
        connection.execute("UPDATE snapshots SET digest='invalid'")
    with pytest.raises(ValueError, match='digest'):
        export_snapshot(path, tmp_path / 'export')


def test_unknown_neighbors_are_not_neutral_or_false():
    result = evaluate_neighbors([{'tech': 'rust', 'human_relevant': value} for value in ('yes', 'no', 'unknown')])
    assert result['relevance_on_judged'] == .5
    assert result['coverage'] == pytest.approx(2 / 3)
    assert result['unknown'] == 1


def test_abstentions_count_as_errors_and_bootstrap_is_reproducible():
    result = score([-1, 0, 1], [-1, 0, 2], ['a', 'a', 'b'])
    assert result['coverage'] == pytest.approx(2 / 3)
    assert result['accuracy'] == pytest.approx(2 / 3)
    assert result['per_class']['1']['recall'] == 0
    assert result['macro_f1_ci95'] == score([-1, 0, 1], [-1, 0, 2], ['a', 'a', 'b'])['macro_f1_ci95']


def test_calibration_defaults_and_invalid_values(tmp_path):
    path = tmp_path / 'summary.json'
    assert sentiment_thresholds(path) == (.12, .12)
    path.write_text(json.dumps({'production': {'method': 'vader', 'whole_threshold': .5, 'aspect_threshold': .4}}))
    assert sentiment_thresholds(path) == (.5, .4)
    path.write_text(json.dumps({'production': {'method': 'vader', 'whole_threshold': 2, 'aspect_threshold': .4}}))
    with pytest.raises(ValueError):
        sentiment_thresholds(path)


def test_public_api_filters_private_fields_and_detects_stale_report(db_url, tmp_path):
    path = tmp_path / 'summary.json'
    settings = Settings(db_url=db_url, evaluation_report=str(path))
    with TestClient(create_app(settings)) as client:
        assert client.get('/api/evaluation').json()['status'] == 'not_computed'
        path.write_text(json.dumps({'status': 'available', 'dictionary_sha256': dictionary_version(),
                                    'reviewer_name': 'Private Reviewer', 'text': 'PRIVATE ANNOTATION'}))
        response = client.get('/api/evaluation')
        assert response.status_code == 200
        assert 'PRIVATE' not in response.text and 'Private Reviewer' not in response.text
        path.write_text(json.dumps({'status': 'available', 'dictionary_sha256': 'changed'}))
        assert client.get('/api/evaluation').status_code == 503
