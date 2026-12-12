import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, select, text

pytest.importorskip('alembic')
from alembic import command
from alembic.config import Config


def migrate(engine):
    config = Config()
    config.set_main_option('script_location', str(Path(__file__).parents[1] / 'db/migrations'))
    with engine.begin() as connection:
        config.attributes['connection'] = connection
        command.upgrade(config, 'head')


def test_fresh_migration_and_repeat(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "migration.db"}')
    migrate(engine)
    migrate(engine)
    assert 'tech_forecast' in inspect(engine).get_table_names()
    with engine.connect() as connection:
        assert connection.scalar(text('select version_num from alembic_version')) == '20261207_sentiment_cache'
    engine.dispose()


def test_legacy_migration_preserves_data(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "legacy.db"}')
    from db.migrations.schema_20261205 import Base
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(text("insert into tech(name) values ('rust')"))
        connection.exec_driver_sql('ALTER TABLE tech_metrics DROP COLUMN irr_qval')
    migrate(engine)
    assert 'irr_qval' in {column['name'] for column in inspect(engine).get_columns('tech_metrics')}
    with engine.connect() as connection:
        assert connection.scalar(text('select name from tech')) == 'rust'
    engine.dispose()


def test_adopt_compatibility_schema_with_cache_data(tmp_path):
    from sqlalchemy.orm import Session

    from db.models import Comment, CommentTokenCache
    from db.session import upgrade_schema

    engine = create_engine(f'sqlite:///{tmp_path / "compatibility.db"}')
    upgrade_schema(engine)
    with Session(engine) as session:
        session.add(Comment(id=1, parent=99, text='Rust is nice'))
        session.flush()
        session.add(CommentTokenCache(comment_id=1, prose_sha256='a' * 64,
                                      token_version='b' * 64, tokens=['rust', 'nice']))
        session.commit()
    migrate(engine)
    migrate(engine)
    with Session(engine) as session:
        assert session.get(CommentTokenCache, 1).tokens == ['rust', 'nice']
    engine.dispose()


@pytest.mark.skipif(not os.environ.get('HN_TEST_POSTGRES_URL'), reason='No isolated PostgreSQL test service')
def test_postgres_migration_and_ingestion_roundtrip(items_file, monkeypatch, tmp_path):
    from sqlalchemy.orm import Session

    from db.models import Tech
    engine = create_engine(os.environ['HN_TEST_POSTGRES_URL'])
    migrate(engine)
    migrate(engine)
    from hackernews_handler import HNHandler
    handler = HNHandler(engine)
    assert handler.ingest_from_path(items_file)['stories'] == 4
    assert handler.ingest_from_path(items_file)['stories'] == 4
    from analytics.embeddings.scripts import precompute as pc
    from analytics.embeddings.scripts.classify_tech import classify_stories
    from db.models import Comment, Story, TechMetrics
    from tests.conftest import write_jsonl

    handler.ingest_from_path(write_jsonl(tmp_path / 'patches.jsonl', [
        {'id': 1, 'type': 'story', 'deleted': True},
        {'id': 10, 'type': 'comment', 'deleted': True}]))
    with Session(engine) as session:
        assert session.get(Story, 1).title == 'Why C++ is great'
        assert session.get(Story, 1).deleted
        assert session.get(Comment, 10).parent == 1
    handler.ingest_from_path(items_file)
    monkeypatch.setattr(pc, 'CHUNK_SIZE', 2)
    with Session(engine) as session:
        classify_stories(session)
        first = pc.precompute(session, lemmatize=False, skip_irr=True)
        second = pc.precompute(session, lemmatize=False, skip_irr=True)
        assert first == second
        assert session.scalar(select(TechMetrics.sentiment_n).join(Tech).where(Tech.name == 'cpp')) == 3
    with Session(engine) as session:
        row = Tech(name='migration-smoke')
        session.add(row)
        session.commit()
        assert session.get(Tech, row.id).name == 'migration-smoke'
        session.delete(row)
        session.commit()
    engine.dispose()
