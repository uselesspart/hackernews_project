import json

from gensim.models import Word2Vec

from db import session_scope
from db.models import Comment, Story
from scripts.train_study_models import main, prepare_corpora


def test_disk_corpora_exclude_evaluation_threads(classified_db, tmp_path):
    with session_scope(classified_db) as session:
        corpora = prepare_corpora(session, tmp_path, {1})
    assert set(corpora) == {'titles', 'context'}
    titles = (tmp_path / 'titles.tokens.txt').read_text(encoding='utf-8')
    comments = (tmp_path / 'comments.tokens.txt').read_text(encoding='utf-8')
    assert 'cpp' not in titles and 'rust' in titles
    assert comments.strip() == 'rust is nice'
    assert corpora['context']['documents'] == 1
    assert corpora['context']['tokens'] == 3
    assert len(corpora['context']['sha256']) == 64


def test_study_training_reads_reusable_corpora(classified_db, tmp_path, run_cli):
    with session_scope(classified_db) as session:
        session.get(Story, 2).title = 'Rust Rust Golang Golang'
        session.add(Comment(id=20, parent=2, text='Rust is nice. Rust is nice.'))
        session.commit()
    exclusions = tmp_path / 'excluded.csv'
    exclusions.write_text('story_id\n1\n', encoding='utf-8')
    output = tmp_path / 'models'
    assert run_cli(main, '--db', classified_db, '--exclude', exclusions,
                   '--output-dir', output, '--epochs', 1) == 0
    metadata = json.loads((output / 'training.json').read_text(encoding='utf-8'))
    assert metadata['excluded_articles'] == 1
    assert set(metadata['processing_sources']) == {'tokenizer', 'cleaning', 'prose', 'patterns', 'catalog'}
    assert set(metadata['measurements']) == {
        'prepare', 'titles.vocabulary', 'titles.train', 'context.vocabulary', 'context.train'}
    for name in ('titles', 'context'):
        model = Word2Vec.load(str(output / f'{name}.model'))
        assert model.wv.vector_size == 50
        assert metadata['models'][name]['documents'] > 0
