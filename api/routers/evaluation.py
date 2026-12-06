"""Anonymous, frozen human evaluation for the local demo; raw annotations stay private."""
import json
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, ValidationError

from analytics.embeddings.scripts.evaluate_tech import dictionary_version
from api.deps import SettingsDep

router = APIRouter(prefix='/api', tags=['evaluation'])


class ReviewProgress(BaseModel):
    completed: int
    total: int
    uncertain: int = 0


class ClassificationMetrics(BaseModel):
    macro_f1: float
    accuracy: float
    coverage: float
    n: int
    macro_f1_ci95: list[float] = Field(default_factory=list)


class SentimentEvaluation(BaseModel):
    counts: dict[str, int]
    classes: dict[str, dict[str, int]]
    test_articles: int
    vader_threshold: float
    validation_macro_f1: dict[str, float]
    test: dict[str, ClassificationMetrics]


class DetectionMetrics(BaseModel):
    tp: int
    fp: int
    fn: int
    support: int
    precision: float
    recall: float
    f1: float


class DictionaryEvaluation(BaseModel):
    n: int
    micro: DetectionMetrics
    exact_match: float


class NeighborEvaluation(BaseModel):
    reviewed: int
    judged: int
    relevant: int
    irrelevant: int
    unknown: int
    queries: int
    relevance_on_judged: float | None
    coverage: float | None


class ProductionCalibration(BaseModel):
    method: str
    whole_threshold: float
    aspect_threshold: float


class HumanEvaluation(BaseModel):
    status: Literal['available', 'not_computed']
    computed_at: str | None = None
    annotation_kind: str | None = None
    reviewers: int = 0
    progress: dict[str, ReviewProgress] = Field(default_factory=dict)
    dictionary: dict[str, DictionaryEvaluation] = Field(default_factory=dict)
    sentiment: dict[str, SentimentEvaluation] = Field(default_factory=dict)
    neighbors: NeighborEvaluation | None = None
    production: ProductionCalibration | None = None


@router.get('/evaluation', response_model=HumanEvaluation)
def human_evaluation(settings: SettingsDep):
    path = Path(settings.evaluation_report)
    if not path.is_file():
        return HumanEvaluation(status='not_computed')
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if data.get('dictionary_sha256') != dictionary_version():
            raise HTTPException(503, 'Evaluation belongs to another dictionary version; recompute before publishing')
        # Explicit response fields prevent annotation text, author names and paths leaking through JSON.
        return HumanEvaluation.model_validate(data)
    except (OSError, ValueError, ValidationError) as exc:
        raise HTTPException(503, 'Human evaluation report is unavailable or invalid') from exc
