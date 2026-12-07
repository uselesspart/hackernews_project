"""Request-time model inference, independent of stored neighbor tables."""
from pathlib import Path
from time import perf_counter
from typing import Annotated

import numpy as np
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from analytics.catalog import tech_info
from analytics.embeddings.inference import load_vectors
from analytics.embeddings.patterns import COMPILED_PATTERNS
from api.deps import SettingsDep
from utils.groups import normalize_token

router = APIRouter(prefix='/api/ml', tags=['ML inference'])


class LiveNeighbor(BaseModel):
    key: str
    name: str
    similarity: float
    occurrences: int | None
    reliable: bool


class LiveNeighbors(BaseModel):
    technology: str
    method: str = 'Word2Vec cosine similarity'
    computed_at_request: bool = True
    vector_size: int
    vocabulary: int
    elapsed_ms: float
    neighbors: list[LiveNeighbor]


@router.get('/neighbors', response_model=LiveNeighbors)
def neighbors(settings: SettingsDep, tech: Annotated[str, Query(min_length=1, max_length=80)] = 'rust',
              limit: Annotated[int, Query(ge=1, le=20)] = 5):
    key = tech.strip().lower()
    if key not in COMPILED_PATTERNS:
        raise HTTPException(404, 'Technology is not in the catalog')
    if not settings.context_model or not Path(settings.context_model).is_file():
        raise HTTPException(503, 'Configure HN_CONTEXT_MODEL to enable live model inference')
    started = perf_counter()
    try:
        kv = load_vectors(settings.context_model)
    except Exception as exc:
        raise HTTPException(503, 'The configured embedding model could not be loaded') from exc
    token = normalize_token(key)
    if token not in kv:
        raise HTTPException(404, 'Technology is not in the model vocabulary')
    vector = kv.get_vector(token, norm=True)
    output = []
    for candidate in COMPILED_PATTERNS:
        word = normalize_token(candidate)
        if candidate == key or word not in kv:
            continue
        count = kv.get_vecattr(word, 'count') if kv.has_index_for(word) and 'count' in kv.expandos else None
        score = float(np.dot(vector, kv.get_vector(word, norm=True)))
        if np.isfinite(score):
            output.append(LiveNeighbor(key=candidate, name=tech_info(candidate).name,
                                       similarity=float(np.clip(score, -1, 1)),
                                       occurrences=int(count) if count is not None else None,
                                       reliable=count is not None and count >= 30))
    output.sort(key=lambda item: (-item.similarity, item.key))
    return LiveNeighbors(technology=key, vector_size=kv.vector_size, vocabulary=len(kv),
                         elapsed_ms=(perf_counter() - started) * 1000, neighbors=output[:limit])
