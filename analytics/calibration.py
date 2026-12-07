"""Reuse human-validation thresholds in subsequent local refreshes."""
import json
from pathlib import Path


def sentiment_thresholds(report='artifacts/human_evaluation/summary.json'):
    path = Path(report)
    if not path.is_file():
        return .12, .12
    values = json.loads(path.read_text(encoding='utf-8'))['production']
    whole, aspect = float(values['whole_threshold']), float(values['aspect_threshold'])
    if not 0 <= whole <= 1 or not 0 <= aspect <= 1 or values['method'] != 'vader':
        raise ValueError('Invalid sentiment calibration')
    return whole, aspect
