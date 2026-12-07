"""Train reproducible title/context models excluding every evaluation article."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

from gensim.models import Word2Vec
from gensim.models.word2vec import LineSentence
from sqlalchemy import select

from analytics.embeddings.patterns import COMPILED_PATTERNS
from analytics.embeddings.w2v_quality import quality_report
from analytics.evaluation import stable_hash
from analytics.sentiment import split_comment
from db import session_scope
from db.models import Story
from db.queries import is_alive, iter_tech_thread_comments
from utils.cli import cli_main
from utils.lemmatize import tokenize_and_lemmatize
from utils.training_resources import measure_stage


def prepare_corpora(session, output: Path, excluded: set[int]) -> dict:
    """Write each eligible document once; hold only the current document in Python."""
    def titles():
        rows = session.execute(select(Story.id, Story.title).where(is_alive(Story))
                               .order_by(Story.id).execution_options(yield_per=1000))
        for sid, text in rows:
            if sid not in excluded and text:
                yield text

    def comments():
        for _, raw, sid in iter_tech_thread_comments(session):
            if sid not in excluded and (parts := split_comment(raw)).prose:
                yield parts.prose

    result = {}
    for name, filename, documents in (('titles', 'titles.tokens.txt', titles()),
                                       ('context', 'comments.tokens.txt', comments())):
        target = output / filename
        temporary = target.with_suffix('.txt.part')
        digest, n_documents, n_tokens = hashlib.sha256(), 0, 0
        with temporary.open('wb') as handle:
            for text in documents:
                tokens = tokenize_and_lemmatize(text, lemmatize_en=False)
                if not tokens:
                    continue
                line = (' '.join(tokens) + '\n').encode('utf-8')
                handle.write(line)
                digest.update(line)
                n_documents += 1
                n_tokens += len(tokens)
        temporary.replace(target)
        result[name] = dict(file=filename, sha256=digest.hexdigest(),
                            documents=n_documents, tokens=n_tokens)
    return result


def processing_sources() -> dict:
    """Content fingerprints also invalidate artifacts after unversioned local edits."""
    root = Path(__file__).resolve().parents[1]
    files = {'tokenizer': 'utils/lemmatize.py', 'cleaning': 'utils/clean_text.py',
             'prose': 'analytics/sentiment.py', 'patterns': 'analytics/embeddings/patterns.py',
             'catalog': 'analytics/catalog.py'}
    return {name: hashlib.sha256((root / filename).read_bytes()).hexdigest()
            for name, filename in files.items()}


@cli_main
def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db', required=True)
    p.add_argument('--exclude', action='append', required=True)
    p.add_argument('--output-dir', required=True)
    p.add_argument('--epochs', type=int, default=20)
    p.add_argument('--seed', type=int, default=42)
    args = p.parse_args()
    if args.epochs < 1:
        p.error('--epochs must be positive')
    excluded, sources = set(), {}
    for path in args.exclude:
        sources[Path(path).name] = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        with open(path, encoding='utf-8-sig', newline='') as f:
            excluded.update(int(r['story_id']) for r in csv.DictReader(f))
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    metadata = dict(seed=args.seed, workers=1, vector_size=50, epochs=args.epochs,
                    window=5, min_count=2, sg=1, lemmatization=False,
                    negative=5, sample=.001, hs=0, shrink_windows=True,
                    exclusions=sources, excluded_articles=len(excluded), models={},
                    processing_sources=processing_sources(), measurements={},
                    memory_measurement='RSS at stage boundaries; Python traced allocation peak growth; '
                                       'native allocation peaks are not measured',
                    excluded_story_ids_sha256=hashlib.sha256(
                        json.dumps(sorted(excluded)).encode()).hexdigest())
    with measure_stage(metadata['measurements'], 'prepare'), session_scope(args.db) as session:
        metadata['corpora'] = prepare_corpora(session, output, excluded)
    for name, corpus in metadata['corpora'].items():
        sentences = LineSentence(str(output / corpus['file']))
        print(f"Training {name}: {corpus['documents']} documents", flush=True)
        model = Word2Vec(vector_size=50, min_count=2, window=5, sg=1,
                         epochs=args.epochs, workers=1, seed=args.seed, hashfxn=stable_hash)
        with measure_stage(metadata['measurements'], f'{name}.vocabulary'):
            model.build_vocab(sentences)
        if not len(model.wv):
            raise ValueError(f'{name}: no words meet min_count=2 in the eligible corpus')
        with measure_stage(metadata['measurements'], f'{name}.train'):
            model.train(sentences, total_examples=model.corpus_count, epochs=args.epochs)
        model.save(str(output / f'{name}.model'))
        metadata['models'][name] = dict(documents=corpus['documents'], vocabulary=len(model.wv),
                                        quality=quality_report(model.wv, list(COMPILED_PATTERNS)))
        (output / 'training.json').write_text(json.dumps(metadata, indent=2), encoding='utf-8')
        print(json.dumps(metadata['models'][name]), flush=True)
        del model  # release title weights before constructing the context model
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
