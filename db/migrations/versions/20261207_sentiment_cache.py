"""Versioned per-comment preprocessing and sentiment caches."""
import sqlalchemy as sa
from alembic import op

revision = '20261207_sentiment_cache'
down_revision = '20261205_baseline'
branch_labels = None
depends_on = None


def _create_table(name, *columns):
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table(name):
        existing = {column['name'] for column in inspector.get_columns(name)}
        if not {column.name for column in columns} <= existing:
            raise ValueError(f'Unsupported existing cache schema: {name}')
        return  # Adopt tables already created by the compatibility schema upgrader.
    op.create_table(name, *columns)


def upgrade():
    _create_table(
        'comment_prose_cache',
        sa.Column('comment_id', sa.Integer(), sa.ForeignKey('comment.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('raw_sha256', sa.String(64), nullable=False),
        sa.Column('prose_version', sa.String(64), nullable=False),
        sa.Column('paragraphs', sa.JSON(), nullable=False),
        sa.Column('has_quote', sa.Boolean(), nullable=False),
        sa.Column('has_code', sa.Boolean(), nullable=False),
        sa.Column('prose_sha256', sa.String(64), nullable=False),
        sa.Column('score_version', sa.String(64), nullable=False),
        sa.Column('whole_score', sa.Float(), nullable=True),
    )
    _create_table(
        'comment_token_cache',
        sa.Column('comment_id', sa.Integer(), sa.ForeignKey('comment.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('prose_sha256', sa.String(64), nullable=False),
        sa.Column('token_version', sa.String(64), nullable=False),
        sa.Column('tokens', sa.JSON(), nullable=False),
    )
    _create_table(
        'comment_aspect_cache',
        sa.Column('comment_id', sa.Integer(), sa.ForeignKey('comment.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('tech_key', sa.String(50), primary_key=True),
        sa.Column('prose_sha256', sa.String(64), nullable=False),
        sa.Column('aspect_version', sa.String(64), nullable=False),
        sa.Column('score', sa.Float(), nullable=True),
    )


def downgrade():
    for table in ('comment_aspect_cache', 'comment_token_cache', 'comment_prose_cache'):
        op.drop_table(table)
