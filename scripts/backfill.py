"""Download a dated HN snapshot with a durable SQLite queue and automatic resume."""
import argparse
import gzip
import hashlib
import json
import os
import re
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import requests

from analytics.embeddings.patterns import COMPILED_PATTERNS
from utils.cli import cli_main

ALGOLIA = 'https://hn.algolia.com/api/v1/search_by_date'
FIREBASE = 'https://hacker-news.firebaseio.com/v0/item/'


@contextmanager
def exclusive_run(directory):
    """OS releases this lock even when the process is killed; never unlink the lock file."""
    lock = (Path(directory) / '.download.lock').open('a+b')
    try:
        lock.seek(0, 2)
        if not lock.tell():
            lock.write(b'0')
            lock.flush()
        lock.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError('Another downloader is using this output directory') from exc
        yield
    finally:
        lock.close()


class Api:
    def __init__(self, rate=10, timeout=20):
        self.rate = rate
        self.timeout = timeout
        self.local = threading.local()
        self.gate = threading.Lock()
        self.next_request = 0.0
        self.stop = threading.Event()

    def get(self, url, params=None):
        if not hasattr(self.local, 'session'):
            self.local.session = requests.Session()
            self.local.session.headers['User-Agent'] = 'HN-Analytics-Backfill/1.0'
        for attempt in range(4):
            if self.stop.is_set():
                raise RuntimeError('Download interrupted')
            with self.gate:
                delay = max(0, self.next_request - time.monotonic())
                self.next_request = time.monotonic() + delay + 1 / self.rate
            if self.stop.wait(delay):
                raise RuntimeError('Download interrupted')
            try:
                response = self.local.session.get(url, params=params, timeout=(5, self.timeout))
                response.raise_for_status()
                value = response.json()
                if value is None:
                    raise ValueError('API returned null; item remains unfinished')
                return value
            except (requests.RequestException, ValueError):
                if attempt == 3:
                    raise
                if self.stop.wait(min(30, 2 ** attempt)):
                    raise RuntimeError('Download interrupted') from None

    def search(self, start, end):
        return self.get(ALGOLIA, {'tags': 'story', 'numericFilters':
                       f'created_at_i>={start},created_at_i<{end}', 'hitsPerPage': 1000, 'page': 0})

    def item(self, item_id):
        return self.get(f'{FIREBASE}{item_id}.json')


def open_state(directory):
    connection = sqlite3.connect(Path(directory) / 'download.sqlite3', timeout=30)
    connection.execute('PRAGMA journal_mode=WAL')
    connection.execute('PRAGMA synchronous=FULL')
    connection.executescript('''
        CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS windows(
            start INTEGER, stop INTEGER, state TEXT NOT NULL DEFAULT 'pending',
            PRIMARY KEY(start,stop));
        CREATE TABLE IF NOT EXISTS items(
            id INTEGER PRIMARY KEY, kind TEXT NOT NULL, root_id INTEGER NOT NULL,
            parent_id INTEGER, state TEXT NOT NULL DEFAULT 'pending',
            attempts INTEGER NOT NULL DEFAULT 0, error TEXT, payload TEXT,
            eligible INTEGER NOT NULL DEFAULT 0, downloaded_at TEXT);
        CREATE INDEX IF NOT EXISTS backfill_items_state ON items(state,id);
    ''')
    return connection


def configure(connection, weeks, include_current, comments, now=None):
    saved = connection.execute("SELECT value FROM meta WHERE key='config'").fetchone()
    if saved:
        config = json.loads(saved[0])
        if (weeks, include_current, comments) != (config['weeks'], config['include_current'], config['comments']):
            raise ValueError('Output belongs to a different snapshot; keep original options or use another directory')
        return config
    now = now or datetime.now(UTC)
    monday = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=now.weekday())
    start = int((monday - timedelta(weeks=weeks)).timestamp())
    end = int((now if include_current else monday).timestamp())
    patterns = {key: [pattern.pattern, pattern.flags] for key, pattern in COMPILED_PATTERNS.items()}
    config = {'version': 1, 'weeks': weeks, 'include_current': include_current, 'comments': comments,
              'start': start, 'end': end, 'created_at': now.isoformat(), 'patterns': patterns,
              'patterns_sha256': hashlib.sha256(json.dumps(patterns, sort_keys=True).encode()).hexdigest(),
              'discovery_source': ALGOLIA, 'item_source': FIREBASE,
              'coverage': 'Stories discovered in the Algolia index; not a certified census of all HN.'}
    with connection:
        connection.execute("INSERT INTO meta VALUES('config',?)", (json.dumps(config),))
        connection.executemany('INSERT INTO windows(start,stop) VALUES(?,?)',
                               ((a, min(a + 86400, end)) for a in range(start, end, 86400)))
    return config


def discover(connection, api, limit=0):
    processed = 0
    while row := connection.execute(
            "SELECT start,stop FROM windows WHERE state='pending' ORDER BY start DESC LIMIT 1").fetchone():
        if limit and processed >= limit:
            break
        start, end = row
        response = api.search(start, end)
        hits = response.get('hits')
        count = response.get('nbHits')
        exhaustive = response.get('exhaustiveNbHits', response.get('exhaustive', {}).get('nbHits'))
        if not isinstance(hits, list) or not isinstance(count, int) or count < len(hits):
            raise ValueError('Invalid discovery response; window was not acknowledged')
        if exhaustive is not True or count > len(hits):
            if end - start <= 1:
                raise ValueError('Search cannot exhaust a one-second window; stopping without skipping it')
            middle = (start + end) // 2
            with connection:
                connection.executemany('INSERT OR IGNORE INTO windows(start,stop) VALUES(?,?)',
                                       [(start, middle), (middle, end)])
                connection.execute("UPDATE windows SET state='split' WHERE start=? AND stop=?", row)
        else:
            ids = set()
            for hit in hits:
                item_id = int(hit['objectID'])
                created = int(hit['created_at_i'])
                if item_id <= 0 or not start <= created < end:
                    raise ValueError('Search returned a record outside its window; window remains pending')
                ids.add(item_id)
            if len(ids) != count:
                raise ValueError('Duplicate search hits; window remains pending')
            with connection:
                connection.executemany('INSERT OR IGNORE INTO items(id,kind,root_id) VALUES(?,\'story\',?)',
                                       ((item_id, item_id) for item_id in ids))
                connection.execute("UPDATE windows SET state='done' WHERE start=? AND stop=?", row)
        processed += 1
        print(f'Discovery: {processed} window(s) this run; current={datetime.fromtimestamp(start, UTC).date()}',
              flush=True)


def save_item(connection, config, job, value):
    item_id, kind, root_id, parent_id = job
    if not isinstance(value, dict) or value.get('id') != item_id:
        raise ValueError('Missing or mismatched item ID')
    if value.get('type', kind) != kind:
        raise ValueError('Unexpected item type')
    if 'type' not in value and not (value.get('deleted') or value.get('dead')):
        raise ValueError('Item has neither a type nor a tombstone flag')
    value = dict(value)
    value.setdefault('type', kind)
    if kind == 'comment':
        value.setdefault('parent', parent_id)
        if value['parent'] != parent_id:
            raise ValueError('Comment parent differs from discovery tree')
    timestamp = value.get('time')
    if timestamp is None and not (value.get('deleted') or value.get('dead')):
        raise ValueError('Live item has no creation time')
    eligible = timestamp is None or config['start'] <= int(timestamp) < config['end']
    kids = value.get('kids') or []
    if not isinstance(kids, list) or any(type(child) is not int or child <= 0 or child == item_id for child in kids):
        raise ValueError('Malformed child IDs')
    follow = eligible
    if kind == 'story':
        follow = follow and not (value.get('deleted') or value.get('dead'))
        if config['comments'] == 'none':
            follow = False
        elif config['comments'] == 'tech':
            follow = follow and any(re.search(pattern, value.get('title') or '', flags)
                                    for pattern, flags in config['patterns'].values())
    # Acknowledging the parent and persisting its children are ONE transaction.
    with connection:
        if follow:
            connection.executemany('''INSERT OR IGNORE INTO items(id,kind,root_id,parent_id)
                                    VALUES(?,'comment',?,?)''',
                                   ((child, root_id, item_id) for child in kids))
        connection.execute('''UPDATE items SET state='done', attempts=attempts+1,error=NULL,
                              payload=?,eligible=?,downloaded_at=? WHERE id=?''',
                           (json.dumps(value, ensure_ascii=False), int(eligible),
                            datetime.now(UTC).isoformat(), item_id))


def fetch_items(connection, config, api, workers, limit=0):
    with connection:
        connection.execute("UPDATE items SET state='pending' WHERE state='error'")
    processed = 0
    pool = ThreadPoolExecutor(max_workers=workers)
    try:
        while not limit or processed < limit:
            count = min(workers * 2, limit - processed) if limit else workers * 2
            jobs = connection.execute('''SELECT id,kind,root_id,parent_id FROM items
                                         WHERE state='pending' ORDER BY id DESC LIMIT ?''', (count,)).fetchall()
            if not jobs:
                break
            futures = {pool.submit(api.item, job[0]): job for job in jobs}
            failures = []
            for future in as_completed(futures):
                job = futures[future]
                try:
                    value = future.result()
                except Exception as exc:
                    with connection:
                        connection.execute("UPDATE items SET state='error',attempts=attempts+1,error=? WHERE id=?",
                                           (str(exc)[:1000], job[0]))
                    failures.append(job[0])
                else:
                    save_item(connection, config, job, value)
                processed += 1
            if processed <= workers * 2 or processed % 100 < workers * 2:
                print(f'Download: {processed} item(s) this run; queue progress saved', flush=True)
            if failures:
                raise RuntimeError(f'{len(failures)} request(s) failed; run the same command to retry unfinished IDs')
    except BaseException:
        api.stop.set()
        raise
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


def status(connection):
    config_row = connection.execute("SELECT value FROM meta WHERE key='config'").fetchone()
    config = json.loads(config_row[0]) if config_row else {}
    windows = dict(connection.execute('SELECT state,count(*) FROM windows GROUP BY state'))
    items = dict(connection.execute('SELECT state,count(*) FROM items GROUP BY state'))
    kinds = dict(connection.execute("SELECT kind,count(*) FROM items WHERE state='done' AND eligible=1 GROUP BY kind"))
    complete = not windows.get('pending', 0) and not items.get('pending', 0) and not items.get('error', 0)
    return {'start_utc': datetime.fromtimestamp(config['start'], UTC).isoformat() if config else None,
            'end_exclusive_utc': datetime.fromtimestamp(config['end'], UTC).isoformat() if config else None,
            'comments': config.get('comments'), 'windows': windows, 'items': items, 'downloaded': kinds,
            'complete': bool(config) and complete, 'coverage': config.get('coverage')}


def write_status(connection, directory):
    report = status(connection)
    temporary = Path(directory) / 'manifest.json.tmp'
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(Path(directory) / 'manifest.json')
    return report


def export_items(connection, directory):
    final = Path(directory) / 'items.jsonl.gz'
    temporary = Path(directory) / 'items.jsonl.gz.part'
    with gzip.open(temporary, 'wt', encoding='utf-8') as output:
        cursor = connection.execute("SELECT payload FROM items WHERE state='done' AND eligible=1 ORDER BY id")
        for (payload,) in cursor:
            output.write(payload + '\n')
    temporary.replace(final)
    return final


@cli_main
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--weeks', type=int, default=52, help='Number of complete UTC Monday-Sunday weeks')
    parser.add_argument('--include-current-week', action='store_true', help='Also include the current partial week')
    parser.add_argument('--comments', choices=['tech', 'all', 'none'], default='tech')
    parser.add_argument('--workers', type=int, default=6)
    parser.add_argument('--requests-per-second', type=float, default=10)
    parser.add_argument('--timeout', type=float, default=20)
    parser.add_argument('--max-windows', type=int, default=0,
                        help='Optional discovery budget per invocation; 0=unlimited')
    parser.add_argument('--max-items', type=int, default=0, help='Optional item budget per invocation; 0=unlimited')
    parser.add_argument('--status', action='store_true', help='Read progress without downloading or locking the run')
    args = parser.parse_args()
    if args.status:
        path = (args.output / 'download.sqlite3').resolve()
        if not path.is_file():
            raise ValueError('No saved download in this directory')
        with sqlite3.connect(f'{path.as_uri()}?mode=ro', uri=True) as connection:
            print(json.dumps(status(connection), indent=2))
        return 0
    if args.weeks < 1 or args.workers < 1 or args.requests_per_second <= 0 or args.timeout <= 0:
        raise ValueError('Weeks, workers, rate and timeout must be positive')
    if args.max_windows < 0 or args.max_items < 0:
        raise ValueError('Per-run budgets cannot be negative')
    args.output.mkdir(parents=True, exist_ok=True)
    with exclusive_run(args.output):
        connection = open_state(args.output)
        try:
            config = configure(connection, args.weeks, args.include_current_week, args.comments)
            print(json.dumps(status(connection), indent=2), flush=True)
            api = Api(args.requests_per_second, args.timeout)
            # Discovery uses a modest rate independently of the parallel item downloader.
            api.rate = min(2, args.requests_per_second)
            discover(connection, api, args.max_windows)
            api.rate = args.requests_per_second
            fetch_items(connection, config, api, args.workers, args.max_items)
            report = write_status(connection, args.output)
            if report['complete']:
                print(f'Export: {export_items(connection, args.output)}', flush=True)
            else:
                print('Paused by the per-run budget. Run the same command to continue.', flush=True)
            print(json.dumps(report, indent=2), flush=True)
        finally:
            write_status(connection, args.output)
            connection.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
