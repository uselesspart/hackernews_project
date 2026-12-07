import gzip
import json
import sqlite3
import threading
from datetime import UTC, datetime, timedelta

import pytest
import requests

from scripts.backfill import (
    configure,
    discover,
    exclusive_run,
    export_items,
    fetch_items,
    open_state,
    save_item,
    status,
)


class FakeApi:
    def __init__(self, values):
        self.values = values
        self.calls = []
        self.stop = threading.Event()

    def item(self, item_id):
        self.calls.append(item_id)
        value = self.values[item_id]
        if isinstance(value, Exception):
            raise value
        return value


def configured(tmp_path, comments='tech'):
    connection = open_state(tmp_path)
    config = configure(connection, 1, False, comments, datetime(2026, 12, 7, tzinfo=UTC))
    with connection:
        connection.execute('DELETE FROM windows')
    return connection, config


def enqueue(connection, item_id=100):
    with connection:
        connection.execute("INSERT INTO items(id,kind,root_id) VALUES(?,'story',?)", (item_id, item_id))


def test_frozen_period_survives_resume_and_option_changes_are_rejected(tmp_path):
    connection = open_state(tmp_path)
    now = datetime(2026, 12, 7, 18, tzinfo=UTC)
    first = configure(connection, 52, True, 'tech', now)
    assert datetime.fromtimestamp(first['start'], UTC).date().isoformat() == '2025-12-08'
    assert first['end'] == int(now.timestamp())
    connection.close()
    connection = open_state(tmp_path)
    assert configure(connection, 52, True, 'tech', now + timedelta(days=8)) == first
    with pytest.raises(ValueError, match='different snapshot'):
        configure(connection, 53, True, 'tech', now)
    connection.close()


@pytest.mark.parametrize(('count', 'exhaustive'), [(1, False), (2, True)])
def test_non_exhaustive_or_truncated_window_is_split_and_resumed(tmp_path, count, exhaustive):
    connection, config = configured(tmp_path)
    start = config['start']
    with connection:
        connection.execute('INSERT INTO windows(start,stop) VALUES(?,?)', (start, start + 2))

    class Search:
        def search(self, a, b):
            return {'hits': [{'objectID': str(a), 'created_at_i': a}],
                    'nbHits': count if b - a == 2 else 1,
                    'exhaustiveNbHits': exhaustive if b - a == 2 else True}

    discover(connection, Search(), limit=1)
    assert status(connection)['windows'] == {'pending': 2, 'split': 1}
    assert not status(connection)['items']
    connection.close()
    connection = open_state(tmp_path)
    discover(connection, Search())
    assert status(connection)['windows'] == {'done': 2, 'split': 1}
    assert connection.execute('SELECT count(*) FROM items').fetchone()[0] == 2
    connection.close()


def test_resume_retries_only_unfinished_items_and_follows_full_tree(tmp_path):
    connection, config = configured(tmp_path)
    enqueue(connection)
    timestamp = config['start'] + 100
    first = FakeApi({100: {'id': 100, 'type': 'story', 'title': 'Rust', 'time': timestamp, 'kids': [200]}})
    fetch_items(connection, config, first, workers=1, limit=1)
    assert status(connection)['items'] == {'done': 1, 'pending': 1}
    connection.close()

    connection = open_state(tmp_path)
    second = FakeApi({200: {'id': 200, 'type': 'comment', 'time': timestamp, 'parent': 100, 'kids': [201]},
                      201: requests.ConnectionError('connection lost')})
    with pytest.raises(RuntimeError, match='same command'):
        fetch_items(connection, config, second, workers=1)
    assert second.calls == [200, 201]
    assert status(connection)['items'] == {'done': 2, 'error': 1}
    connection.close()

    connection = open_state(tmp_path)
    third = FakeApi({201: {'id': 201, 'type': 'comment', 'parent': 200, 'time': timestamp, 'text': 'Useful'}})
    fetch_items(connection, config, third, workers=1)
    assert third.calls == [201]
    assert status(connection)['complete']
    with gzip.open(export_items(connection, tmp_path), 'rt', encoding='utf-8') as stream:
        rows = [json.loads(line) for line in stream]
    assert [row['id'] for row in rows] == [100, 200, 201]
    assert rows[-1]['parent'] == 200
    connection.close()


def test_parent_and_child_checkpoint_roll_back_together_on_failed_write(tmp_path):
    connection, config = configured(tmp_path)
    enqueue(connection)
    connection.execute('''CREATE TRIGGER simulate_disk_failure BEFORE INSERT ON items
                          WHEN NEW.kind='comment' BEGIN SELECT RAISE(ABORT,'simulated write failure'); END''')
    value = {'id': 100, 'type': 'story', 'time': config['start'] + 1, 'title': 'Python', 'kids': [200]}
    with pytest.raises(sqlite3.IntegrityError, match='simulated write failure'):
        save_item(connection, config, (100, 'story', 100, None), value)
    assert connection.execute('SELECT state,payload FROM items WHERE id=100').fetchone() == ('pending', None)
    assert connection.execute('SELECT count(*) FROM items').fetchone()[0] == 1
    connection.execute('DROP TRIGGER simulate_disk_failure')
    save_item(connection, config, (100, 'story', 100, None), value)
    assert status(connection)['items'] == {'done': 1, 'pending': 1}
    connection.close()


@pytest.mark.parametrize(('mode', 'title', 'follows'), [('tech', 'Rust', True), ('tech', 'Gardening', False),
                                                     ('all', 'Gardening', True), ('none', 'Rust', False)])
def test_comment_selection_keeps_all_story_metadata(tmp_path, mode, title, follows):
    connection, config = configured(tmp_path, mode)
    enqueue(connection)
    save_item(connection, config, (100, 'story', 100, None),
              {'id': 100, 'type': 'story', 'time': config['start'] + 1, 'title': title, 'kids': [200]})
    assert status(connection)['downloaded']['story'] == 1
    assert bool(connection.execute('SELECT 1 FROM items WHERE id=200').fetchone()) is follows
    connection.close()


def test_deleted_comment_keeps_ancestry_and_children_but_late_comments_are_not_exported(tmp_path):
    connection, config = configured(tmp_path)
    with connection:
        connection.execute("INSERT INTO items(id,kind,root_id,parent_id) VALUES(200,'comment',100,100)")
    save_item(connection, config, (200, 'comment', 100, 100), {'id': 200, 'deleted': True, 'kids': [201]})
    save_item(connection, config, (201, 'comment', 100, 200),
              {'id': 201, 'type': 'comment', 'parent': 200, 'time': config['end'], 'kids': [202]})
    assert not connection.execute('SELECT 1 FROM items WHERE id=202').fetchone()
    with gzip.open(export_items(connection, tmp_path), 'rt', encoding='utf-8') as stream:
        rows = [json.loads(line) for line in stream]
    assert rows == [{'id': 200, 'deleted': True, 'kids': [201], 'type': 'comment', 'parent': 100}]
    connection.close()


def test_second_process_lock_is_rejected_and_released_lock_can_be_reused(tmp_path):
    with exclusive_run(tmp_path), pytest.raises(ValueError, match='Another downloader'), exclusive_run(tmp_path):
        pytest.fail('Two writers acquired the same lock')
    with exclusive_run(tmp_path):
        pass


def test_unavailable_or_invalid_item_is_not_acknowledged(tmp_path):
    connection, config = configured(tmp_path)
    enqueue(connection)
    with pytest.raises(ValueError, match='mismatched'):
        fetch_items(connection, config, FakeApi({100: None}), workers=1)
    assert status(connection)['items'] == {'pending': 1}
    assert not status(connection)['complete']
    connection.close()


def test_status_cli_does_not_make_requests_or_change_snapshot(tmp_path, monkeypatch, run_cli, capsys):
    from scripts import backfill
    connection, config = configured(tmp_path)
    enqueue(connection)
    connection.close()
    monkeypatch.setattr(backfill, 'Api', lambda *args: pytest.fail('Status must not use the network'))
    assert run_cli(backfill.main, '--output', tmp_path, '--status') == 0
    result = json.loads(capsys.readouterr().out)
    assert result['items'] == {'pending': 1}
    assert result['start_utc'] == datetime.fromtimestamp(config['start'], UTC).isoformat()


def test_export_is_compatible_with_existing_database_importer(tmp_path, db_url):
    from db.session import get_engine
    from hackernews_handler import HNHandler
    connection, config = configured(tmp_path)
    enqueue(connection)
    save_item(connection, config, (100, 'story', 100, None),
              {'id': 100, 'type': 'story', 'title': 'Python', 'time': config['start'] + 1, 'kids': [200]})
    save_item(connection, config, (200, 'comment', 100, 100),
              {'id': 200, 'type': 'comment', 'time': config['start'] + 2, 'text': 'Good', 'parent': 100})
    counts = HNHandler(get_engine(db_url)).ingest_from_path(export_items(connection, tmp_path))
    assert counts == {'stories': 1, 'comments': 1}
    connection.close()
