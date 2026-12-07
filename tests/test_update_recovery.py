from unittest.mock import patch

import pytest
from sqlalchemy import func, select

from db import session_scope
from db.models import Story
from scripts.update_data import finish_batch


def test_failure_after_ingestion_keeps_pending_and_replay_is_idempotent(db_url, items_file, tmp_path):
    checkpoint = tmp_path / 'pending.json'
    checkpoint.write_text('{}')
    with session_scope(db_url) as session:
        with (patch('scripts.update_data.precompute', side_effect=RuntimeError('simulated interruption')),
              pytest.raises(RuntimeError, match='simulated')):
            finish_batch(session, items_file, None, checkpoint)
        assert checkpoint.is_file()
        assert session.scalar(select(func.count()).select_from(Story)) == 4
    with session_scope(db_url) as session:
        finish_batch(session, items_file, None, checkpoint)
        assert not checkpoint.exists()
        assert session.scalar(select(func.count()).select_from(Story)) == 4
