import numpy as np
import pytest
from fastapi.testclient import TestClient
from gensim.models import Word2Vec

from api.config import Settings
from api.main import create_app


@pytest.mark.parametrize('export', [False, True])
def test_live_inference_uses_model_without_precomputed_neighbors(db_url, tmp_path, export):
    model = Word2Vec([['rust', 'cpp', 'python']] * 40, min_count=1, vector_size=8, workers=1, seed=42)
    path = tmp_path / ('context.kv' if export else 'context.model')
    if export:
        model.wv.save(str(path), separately=['vectors'])
    else:
        model.save(str(path))
    with TestClient(create_app(Settings(db_url=db_url, context_model=str(path)))) as client:
        response = client.get('/api/ml/neighbors', params={'tech': 'rust', 'limit': 2})
        assert response.status_code == 200
        data = response.json()
        assert data['computed_at_request'] is True
        assert data['vocabulary'] == 3
        assert {n['key'] for n in data['neighbors']} == {'cpp', 'python'}
        for neighbor in data['neighbors']:
            assert neighbor['similarity'] == pytest.approx(model.wv.similarity('rust', neighbor['key']))
            assert neighbor['reliable'] is True
        assert client.get('/api/ml/neighbors?tech=unknown').status_code == 404
        assert client.get('/api/ml/neighbors?tech=linux').status_code == 404
        assert client.get('/api/ml/neighbors?limit=0').status_code == 422


def test_missing_model_is_explicitly_unavailable(db_url):
    with TestClient(create_app(Settings(db_url=db_url))) as client:
        assert client.get('/api/ml/neighbors').status_code == 503


def test_vectors_export_is_memory_mapped(tmp_path):
    from analytics.embeddings.inference import load_vectors
    model = Word2Vec([['rust', 'cpp']] * 5, vector_size=8, min_count=1, workers=1)
    path = tmp_path / 'context.kv'
    model.wv.save(str(path), separately=['vectors'])
    assert isinstance(load_vectors(str(path)).vectors, np.memmap)
