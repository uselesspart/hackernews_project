"""Freeze the defense schema and adopt legacy SQLite/PostgreSQL databases."""
from alembic import op
from sqlalchemy import inspect

from db.migrations.schema_20261205 import Base

revision = '20261205_baseline'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    Base.metadata.create_all(connection)
    for table in Base.metadata.sorted_tables:
        existing = {column['name'] for column in inspect(connection).get_columns(table.name)}
        for column in table.columns:
            if column.name not in existing:
                if column.primary_key or not column.nullable:
                    raise ValueError(f'Unsupported legacy schema: {table.name}.{column.name}')
                op.add_column(table.name, column._copy())
        for index in table.indexes:
            index.create(connection, checkfirst=True)


def downgrade():
    raise ValueError('The baseline contains user data; restore an explicit database backup instead')
