import re

import pytest
from sqlalchemy import select
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

from analytics.embeddings.scripts import precompute as pc
from analytics.sentiment import TechSentiment, split_comment
from analytics.sentiment_summary import compute_corpus_summary, label_from_score
from db import session_scope
from db.models import Comment, CommentAspectCache, CommentProseCache, CommentTokenCache, Story, Tech, TechMetrics


def _snapshot(session):
    return {key: (row.sentiment_n, row.sentiment_index, row.aspect_n, row.aspect_index)
            for key, row in session.execute(select(Tech.name, TechMetrics).join(TechMetrics))}


def test_streaming_totals_match_research_statistics():
    accumulator = TechSentiment(2, 0.12, aspect_threshold=0.25)
    values = [-1, -0.5, -0.12, 0, 0.12, 0.2, 0.25, 1] * 1000
    parts = split_comment('Rust is great!')
    pattern = re.compile('Rust')
    for cid, value in enumerate(values):
        accumulator.add(cid, parts, value, value, pattern)
    for scope, threshold in [('whole', 0.12), ('aspect', 0.25)]:
        expected = compute_corpus_summary(
            [(i, label_from_score(v, threshold), v, '') for i, v in enumerate(values)], 'vader', threshold)
        summary = accumulator.summary(scope)
        assert all(value == expected[key] for key, value in summary.items())
    assert not isinstance(accumulator.whole, list)
    assert len(vars(accumulator.whole)) == 5
    assert all(len(heap._heap) <= 4 for heap in accumulator._examples.values())


def test_cache_reuses_scores_tokens_and_cleaning(classified_db, monkeypatch):
    with session_scope(classified_db) as session:
        pc.precompute(session, lemmatize=False, skip_irr=True)
        expected = _snapshot(session)

        def unexpected(*args, **kwargs):
            pytest.fail('Unchanged input must use the persisted processing cache')

        from analytics import sentiment_cache
        monkeypatch.setattr(SentimentIntensityAnalyzer, 'polarity_scores', unexpected)
        monkeypatch.setattr(sentiment_cache, 'split_comment', unexpected)
        # Keep the prose fingerprint fixed while instrumenting the function.
        original_init = sentiment_cache.CommentProcessor.__init__
        prose_version = session.scalar(select(CommentProseCache.prose_version).limit(1))

        def initialize(self, *args, **kwargs):
            original_init(self, *args, **kwargs)
            self.prose_version = prose_version

        monkeypatch.setattr(sentiment_cache.CommentProcessor, '__init__', initialize)
        monkeypatch.setattr(sentiment_cache, 'tokenize_and_lemmatize_many',
                            lambda texts, **kwargs: [] if not texts else unexpected())
        pc.precompute(session, lemmatize=False, skip_irr=True)
        assert _snapshot(session) == expected


def test_edits_and_tombstones_replace_contributions(classified_db):
    with session_scope(classified_db) as session:
        pc.precompute(session, lemmatize=False, skip_irr=True)
        before = _snapshot(session)['rust']
        session.get(Comment, 15).text = 'Rust is TERRIBLE!'
        session.commit()
        pc.precompute(session, lemmatize=False, skip_irr=True)
        after = _snapshot(session)['rust']
        assert before[0] == after[0] == 1 and before[1] > 0 > after[1]
        assert session.query(CommentProseCache).filter_by(comment_id=15).count() == 1
        assert session.query(CommentTokenCache).filter_by(comment_id=15).count() == 1
        assert session.get(CommentProseCache, 15).whole_score == after[1]
        session.get(Comment, 15).deleted = True
        session.commit()
        pc.precompute(session, lemmatize=False, skip_irr=True)
        assert _snapshot(session)['rust'][0] == 0
        session.get(Story, 1).deleted = True
        session.commit()
        pc.precompute(session, lemmatize=False, skip_irr=True)
        assert _snapshot(session)['cpp'][0] == 0


def test_changed_catalog_invalidates_aspects_only(classified_db, monkeypatch):
    from analytics.sentiment_cache import COMPILED_PATTERNS
    with session_scope(classified_db) as session:
        pc.precompute(session, lemmatize=False, skip_irr=True)
        before = session.get(CommentAspectCache, (15, 'rust')).aspect_version
        whole = session.get(CommentProseCache, 15).score_version
        monkeypatch.setitem(COMPILED_PATTERNS, 'rust', re.compile('never-matches'))
        pc.precompute(session, lemmatize=False, skip_irr=True)
        session.expire_all()
        assert _snapshot(session)['rust'][2] == 0
        assert session.get(CommentAspectCache, (15, 'rust')).aspect_version != before
        assert session.get(CommentProseCache, 15).score_version == whole


def test_token_version_change_does_not_rerun_vader(classified_db, monkeypatch):
    from analytics.sentiment_cache import CommentProcessor
    with session_scope(classified_db) as session:
        pc.precompute(session, lemmatize=False, skip_irr=True)
        original_init = CommentProcessor.__init__

        def initialize(self, *args, **kwargs):
            original_init(self, *args, **kwargs)
            self.token_version = 'changed-tokenizer'

        monkeypatch.setattr(CommentProcessor, '__init__', initialize)
        monkeypatch.setattr(SentimentIntensityAnalyzer, 'polarity_scores',
                            lambda *args: pytest.fail('Token changes must not invalidate VADER'))
        pc.precompute(session, lemmatize=False, skip_irr=True)
        session.expire_all()
        assert session.get(CommentTokenCache, 15).token_version == 'changed-tokenizer'


def test_vader_lexicon_change_invalidates_scores_not_tokens(classified_db, monkeypatch):
    from analytics import sentiment_cache
    with session_scope(classified_db) as session:
        pc.precompute(session, lemmatize=False, skip_irr=True)
        before = _snapshot(session)['rust']
        original_init = SentimentIntensityAnalyzer.__init__

        def initialize(self, *args, **kwargs):
            original_init(self, *args, **kwargs)
            self.lexicon['nice'] = -4

        def tokens(texts, **kwargs):
            assert not texts, 'Changing VADER must not invalidate tokenization'
            return []

        monkeypatch.setattr(SentimentIntensityAnalyzer, '__init__', initialize)
        monkeypatch.setattr(sentiment_cache, 'tokenize_and_lemmatize_many', tokens)
        pc.precompute(session, lemmatize=False, skip_irr=True)
        after = _snapshot(session)['rust']
        assert before[0] == after[0] == 1 and before[1] > 0 > after[1]
        assert before[3] > 0 > after[3]
