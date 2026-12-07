import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text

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
        assert connection.scalar(text('select version_num from alembic_version')) == '20261205_baseline'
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


@pytest.mark.skipif(not os.environ.get('HN_TEST_POSTGRES_URL'), reason='No isolated PostgreSQL test service')
def test_postgres_migration_and_ingestion_roundtrip(items_file):
    from sqlalchemy.orm import Session

    from db.models import Tech
    engine = create_engine(os.environ['HN_TEST_POSTGRES_URL'])
    migrate(engine)
    migrate(engine)
    from hackernews_handler import HNHandler
    handler = HNHandler(engine)
    assert handler.ingest_from_path(items_file)['stories'] == 4
    assert handler.ingest_from_path(items_file)['stories'] == 4
    with Session(engine) as session:
        row = Tech(name='migration-smoke')
        session.add(row)
        session.commit()
        assert session.get(Tech, row.id).name == 'migration-smoke'
        session.delete(row)
        session.commit()
    engine.dispose()
