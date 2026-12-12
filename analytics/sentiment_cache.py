"""Bounded-batch, replace-on-edit caches for prose, tokens and VADER scores.

Only per-comment work is reused. Serving totals/examples are rebuilt from the
current live population, so removals, changed links and edits never double count.
"""
import hashlib
import inspect
import json
from importlib.metadata import version
from pathlib import Path

from sqlalchemy import select

from analytics import sentiment
from analytics.embeddings.patterns import COMPILED_PATTERNS
from analytics.sentiment import CommentParts, mention_text, split_comment
from db.models import CommentAspectCache, CommentProseCache, CommentTokenCache
from utils import clean_text, lemmatize, words
from utils.lemmatize import tokenize_and_lemmatize_many


def fingerprint(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


def source(module):
    # Normalize line endings for identical artifacts on Windows and Linux.
    return Path(module.__file__).read_text(encoding='utf-8')


def _upsert(session, model, rows):
    if not rows:
        return
    if session.bind.dialect.name == 'sqlite':
        from sqlalchemy.dialects.sqlite import insert
    elif session.bind.dialect.name == 'postgresql':
        from sqlalchemy.dialects.postgresql import insert
    else:
        raise ValueError('Sentiment caching supports SQLite and PostgreSQL')
    stmt = insert(model.__table__)
    primary = [column.name for column in model.__table__.primary_key]
    session.execute(stmt.on_conflict_do_update(
        index_elements=primary, set_={key: stmt.excluded[key] for key in rows[0] if key not in primary}), rows)


class CommentProcessor:
    def __init__(self, session, vader, *, lemmatize_en: bool):
        self.session, self.vader, self.lemmatize = session, vader, lemmatize_en
        self.prose_version = fingerprint([
            source(clean_text), inspect.getsource(split_comment),
            sentiment._PRE.pattern, sentiment._PRE.flags,
            sentiment._PARAGRAPH.pattern, sentiment._PARAGRAPH.flags])
        self.score_version = fingerprint([
            source(inspect.getmodule(type(vader))), getattr(vader, 'lexicon', {}),
            version('vaderSentiment')])
        self.token_version = fingerprint([
            source(lemmatize), source(words), lemmatize_en,
            (version('spacy'), version('en-core-web-sm')) if lemmatize_en else None])
        self.aspect_version = fingerprint([
            self.score_version, inspect.getsource(mention_text), inspect.getsource(sentiment.sentences),
            sentiment._SENTENCE_END.pattern, sentiment._SENTENCE_END.flags,
            [(key, p.pattern, p.flags) for key, p in sorted(COMPILED_PATTERNS.items())]])

    def process(self, chunk):
        """Yield (id, parts, tokens, whole score, aspect scores, tech keys)."""
        if not chunk:
            return
        ids = [cid for cid, _, _ in chunk]
        prose_cache = {r['comment_id']: r for r in self.session.execute(
            select(CommentProseCache.__table__).where(CommentProseCache.comment_id.in_(ids))).mappings()}
        token_cache = {r['comment_id']: r for r in self.session.execute(
            select(CommentTokenCache.__table__).where(CommentTokenCache.comment_id.in_(ids))).mappings()}
        aspect_cache = {(r['comment_id'], r['tech_key']): r for r in self.session.execute(
            select(CommentAspectCache.__table__).where(CommentAspectCache.comment_id.in_(ids))).mappings()}
        prose_rows, token_rows, aspect_rows, prepared, missing = [], [], [], [], []
        for cid, raw, keys in chunk:
            raw_hash = fingerprint(raw)
            old = prose_cache.get(cid)
            if old and old['raw_sha256'] == raw_hash and old['prose_version'] == self.prose_version:
                parts = CommentParts(tuple(old['paragraphs']), old['has_quote'], old['has_code'])
            else:
                parts = split_comment(raw)
            prose_hash = fingerprint(parts.prose)
            if old and old['prose_sha256'] == prose_hash and old['score_version'] == self.score_version:
                whole = old['whole_score']
            else:
                whole = self.vader.polarity_scores(parts.prose)['compound'] if parts.prose else None
            row = dict(comment_id=cid, raw_sha256=raw_hash, prose_version=self.prose_version,
                       paragraphs=list(parts.paragraphs), has_quote=parts.has_quote, has_code=parts.has_code,
                       prose_sha256=prose_hash, score_version=self.score_version, whole_score=whole)
            if row != old:
                prose_rows.append(row)
            if not parts.prose:
                continue
            cached_tokens = token_cache.get(cid)
            tokens = (cached_tokens['tokens'] if cached_tokens
                      and cached_tokens['prose_sha256'] == prose_hash
                      and cached_tokens['token_version'] == self.token_version else None)
            if tokens is None:
                missing.append((cid, parts.prose, prose_hash))
            aspects = {}
            for key in keys:
                old_aspect = aspect_cache.get((cid, key))
                if (old_aspect and old_aspect['prose_sha256'] == prose_hash
                        and old_aspect['aspect_version'] == self.aspect_version):
                    aspects[key] = old_aspect['score']
                    continue
                pattern = COMPILED_PATTERNS.get(key)
                mention = mention_text(parts, pattern) if pattern else None
                aspects[key] = self.vader.polarity_scores(mention)['compound'] if mention else None
                aspect_rows.append(dict(comment_id=cid, tech_key=key, prose_sha256=prose_hash,
                                        aspect_version=self.aspect_version, score=aspects[key]))
            prepared.append((cid, parts, tokens, whole, aspects, keys))
        new_tokens = tokenize_and_lemmatize_many([text for _, text, _ in missing], lemmatize_en=self.lemmatize)
        by_id = {}
        for (cid, _, prose_hash), tokens in zip(missing, new_tokens, strict=True):
            by_id[cid] = tokens
            token_rows.append(dict(comment_id=cid, prose_sha256=prose_hash,
                                   token_version=self.token_version, tokens=tokens))
        for model, rows in ((CommentProseCache, prose_rows), (CommentTokenCache, token_rows),
                            (CommentAspectCache, aspect_rows)):
            _upsert(self.session, model, rows)
        # The caller commits cache and serving results together. Do not commit
        # while reading a PostgreSQL server-side cursor in the same session.
        for cid, parts, tokens, whole, aspects, keys in prepared:
            yield cid, parts, by_id[cid] if tokens is None else tokens, whole, aspects, keys
