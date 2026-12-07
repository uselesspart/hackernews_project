import os

from alembic import context
from sqlalchemy import engine_from_config, pool

from db.models import Base

config = context.config
if url := os.environ.get('HN_MIGRATION_DB_URL'):
    config.set_main_option('sqlalchemy.url', url.replace('%', '%%'))


def migrate(connection):
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    raise ValueError('Baseline adoption inspects legacy tables; use an online connection')
elif config.attributes.get('connection') is not None:
    migrate(config.attributes['connection'])
else:
    engine = engine_from_config(config.get_section(config.config_ini_section),
                                prefix='sqlalchemy.', poolclass=pool.NullPool)
    with engine.connect() as connection:
        migrate(connection)
    engine.dispose()
