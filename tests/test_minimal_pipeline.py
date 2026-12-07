"""Runs in CI with only ingestion/VADER dependencies and pytest installed."""
import subprocess
import sys


def test_minimal_environment_can_rebuild_profiles(classified_db):
    code = '''
import sys
from sqlalchemy import select
from analytics.embeddings.scripts.precompute import precompute
from db import session_scope
from db.models import Tech, TechMetrics
with session_scope(sys.argv[1]) as session:
    first = precompute(session, lemmatize=False, skip_irr=True)
    second = precompute(session, lemmatize=False, skip_irr=True)
    assert first == second
    count = session.scalar(select(TechMetrics.sentiment_n).join(Tech).where(Tech.name == 'cpp'))
    assert count == 3
assert not {'numpy', 'spacy', 'gensim', 'pandas', 'sklearn'} & set(sys.modules)
'''
    subprocess.run([sys.executable, '-c', code, classified_db],
                   check=True, capture_output=True, text=True)
