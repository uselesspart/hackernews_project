"""Read-only embeddings used by online inference and offline precomputation."""
from functools import lru_cache

from gensim.models import KeyedVectors, Word2Vec


@lru_cache(maxsize=2)
def load_vectors(path: str):
    # .kv exports store vectors separately, allowing read-only memory mapping.
    if path.endswith('.kv'):
        return KeyedVectors.load(path, mmap='r')
    return Word2Vec.load(path).wv
