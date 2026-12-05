import hashlib
import json
import sqlite3
from zipfile import ZipFile

import pytest

from scripts.pack_demo import pack_demo


def test_backup_has_consistent_database_checksums_and_no_annotations(tmp_path):
    db = tmp_path / 'source.db'
    with sqlite3.connect(db) as connection:
        connection.execute('create table story(id integer primary key)')
        connection.execute('insert into story values (1)')
    model = tmp_path / 'context.kv'
    model.write_bytes(b'model-fixture')
    frontend = tmp_path / 'frontend'
    frontend.mkdir()
    (frontend / 'index.html').write_text('<html>demo</html>')
    (tmp_path / 'reviews.sqlite3').write_bytes(b'private-annotation-data')
    output = tmp_path / 'backup.zip'
    pack_demo(db, model, frontend, output)
    with ZipFile(output) as archive:
        manifest = json.loads(archive.read('manifest.json'))
        assert manifest['annotation_data_included'] is False
        assert not any('review' in name for name in archive.namelist())
        for name, digest in manifest['files_sha256'].items():
            assert hashlib.sha256(archive.read(name)).hexdigest() == digest
        snapshot = tmp_path / 'snapshot.db'
        snapshot.write_bytes(archive.read('artifacts/study/hn.db'))
    with sqlite3.connect(snapshot) as connection:
        assert connection.execute('select id from story').fetchone() == (1,)
    with pytest.raises(ValueError, match='overwrite'):
        pack_demo(db, model, frontend, output)
