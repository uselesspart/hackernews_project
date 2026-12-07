import subprocess
import sys

import pytest


@pytest.mark.parametrize('module,forbidden', [
    ('utils.lemmatize', ['spacy', 'gensim', 'sklearn', 'numpy']),
    ('analytics.sentiment', ['spacy', 'gensim', 'sklearn', 'numpy']),
    ('scripts.backfill', ['spacy', 'gensim', 'sklearn', 'numpy']),
    ('analytics.embeddings.scripts.precompute', ['spacy', 'gensim', 'sklearn', 'pandas']),
    ('api.main', ['spacy', 'gensim', 'sklearn', 'pandas']),
])
def test_lightweight_imports_in_clean_process(module, forbidden):
    code = (f'import importlib,sys; importlib.import_module({module!r}); '
            f'assert not set({forbidden!r}) & set(sys.modules), '
            f'list(set({forbidden!r}) & set(sys.modules))')
    subprocess.run([sys.executable, '-c', code], check=True, capture_output=True, text=True)


def test_no_lemma_tokenization_never_imports_spacy():
    code = '''
import sys
from utils.lemmatize import tokenize_and_lemmatize, tokenize_and_lemmatize_many
text = "C++ and Node.js don't need Python 42!"
expected = ['cpp', 'and', 'nodejs', "don't", 'need', 'python', '<NUM>']
assert tokenize_and_lemmatize(text, lemmatize_en=False) == expected
assert tokenize_and_lemmatize_many([text], lemmatize_en=False) == [expected]
assert 'spacy' not in sys.modules
'''
    subprocess.run([sys.executable, '-c', code], check=True, capture_output=True, text=True)


def test_vader_cli_does_not_load_embedding_models(tmp_path):
    source = tmp_path / 'comments.txt'
    source.write_text('Rust is GREAT!\nThis is awful.\n', encoding='utf-8')
    code = '''
import sys
from analytics.embeddings.scripts.calculate_sentiment import main
assert main() == 0
assert not {'gensim', 'sklearn', 'spacy'} & set(sys.modules)
'''
    subprocess.run([sys.executable, '-c', code, '--input', str(source), '--mode', 'vader',
                    '--out-csv', str(tmp_path / 'summary.csv')],
                   check=True, capture_output=True, text=True)
