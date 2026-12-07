"""Freeze completed annotations, evaluate fixed splits, and publish anonymous demo metrics.

Reads an annotation snapshot only; never edits the annotation desk or fills missing labels.
"""
import argparse
import csv
import hashlib
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from sklearn.metrics import confusion_matrix, f1_score, precision_recall_fscore_support

from analytics.embeddings.scripts.evaluate_sentiment import DEFAULT_THRESHOLDS, to_labels, vader_scores
from analytics.embeddings.scripts.evaluate_tech import dictionary_version
from analytics.embeddings.scripts.evaluate_tech import evaluate as evaluate_dictionary
from scripts.evaluate_supervised_sentiment import model_for, text_for, validate_splits
from utils.cli import cli_main

LABELS = [-1, 0, 1]


def export_snapshot(snapshot, output, reviewer=None):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(f'file:{Path(snapshot).resolve().as_posix()}?mode=ro', uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        people = list(connection.execute('SELECT id,name FROM reviewers'))
        if reviewer is None:
            if len(people) != 1:
                raise ValueError('Specify --reviewer when the snapshot has multiple reviewers')
            reviewer = people[0]['id']
        person = next((p for p in people if p['id'] == reviewer), None)
        if person is None:
            raise ValueError('Unknown reviewer')
        snapshots = list(connection.execute('SELECT * FROM snapshots'))
        frozen = connection.execute('SELECT digest FROM freezes WHERE reviewer=?', (reviewer,)).fetchone()
        version = dictionary_version()
        datasets, progress = {}, {}
        for dataset in snapshots:
            if hashlib.sha256(dataset['content'].encode()).hexdigest() != dataset['digest']:
                raise ValueError('Annotation source snapshot digest mismatch')
            source = {r['id']: r for r in json.loads(dataset['content'])}
            rows = []
            annotations = connection.execute(
                "SELECT * FROM annotations WHERE reviewer=? AND dataset=? AND status='reviewed'",
                (reviewer, dataset['dataset'])).fetchall()
            for annotation in annotations:
                if annotation['item'] not in source:
                    raise ValueError('Completed annotation does not match the source snapshot')
                row = {**source[annotation['item']]}
                payload = json.loads(annotation['payload'])
                provenance = f"Human-reviewed: {person['name']}, {annotation['reviewed_at'][:10]}"
                if dataset['dataset'] in ('comments', 'long'):
                    if payload.get('label_comment') not in LABELS:
                        raise ValueError('Invalid completed whole-comment label')
                    aspect = payload.get('label_tech')
                    if aspect not in [*LABELS, 'unattributed', None]:
                        raise ValueError('Invalid completed aspect label')
                    row.update(label_comment=payload['label_comment'],
                               label_tech=aspect if aspect in LABELS else None)
                elif dataset['dataset'].startswith('titles_'):
                    row['gold_techs'] = payload['techs']
                else:
                    if payload.get('relevant') not in ('yes', 'no', 'unknown'):
                        raise ValueError('Invalid neighbor relevance')
                    row['human_relevant'] = payload['relevant']
                row.update(annotation_source=provenance, annotation_notes=payload.get('notes', ''),
                           uncertain=bool(payload.get('uncertain')))
                rows.append(row)
            key = dataset['dataset']
            if key == 'titles_holdout' and rows and (not frozen or frozen['digest'] != version):
                raise ValueError('Holdout dictionary differs from the frozen version')
            datasets[key] = rows
            progress[key] = {'completed': len(rows), 'total': len(source),
                             'uncertain': sum(r['uncertain'] for r in rows)}
            if rows:
                with (output / f'{key}.csv').open('w', encoding='utf-8-sig', newline='') as stream:
                    writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
                    writer.writeheader()
                    for row in rows:
                        writer.writerow({k: json.dumps(v) if isinstance(v, list) else v for k, v in row.items()})
    return datasets, progress, version


def score(y, predicted, groups=None):
    y, predicted = np.asarray(y), np.asarray(predicted)
    precision, recall, f1, support = precision_recall_fscore_support(
        y, predicted, labels=LABELS, zero_division=0)
    result = {'macro_f1': float(f1_score(y, predicted, labels=LABELS, average='macro', zero_division=0)),
              'accuracy': float(np.mean(y == predicted)), 'coverage': float(np.mean(predicted != 2)),
              'n': len(y), 'confusion_matrix': confusion_matrix(y, predicted, labels=[-1, 0, 1, 2]).tolist(),
              'confusion_labels': [-1, 0, 1, 2],
              'per_class': {str(label): {'precision': float(p), 'recall': float(r), 'f1': float(f), 'support': int(n)}
                            for label, p, r, f, n in zip(LABELS, precision, recall, f1, support, strict=True)}}
    if groups is not None:
        # Resample whole articles so repeated comments/technology targets stay together.
        indices = defaultdict(list)
        for i, group in enumerate(groups):
            indices[group].append(i)
        keys = sorted(indices)
        rng = np.random.default_rng(42)
        values = []
        for _ in range(1000):
            sampled = [i for key in rng.choice(keys, size=len(keys), replace=True) for i in indices[key]]
            values.append(f1_score(y[sampled], predicted[sampled], labels=LABELS, average='macro', zero_division=0))
        result['macro_f1_ci95'] = np.quantile(values, [.025, .975]).tolist()
    return result


def evaluate_sentiment(rows):
    validate_splits(rows)
    results, predictions = {}, []
    for target, vader_name in (('label_comment', 'vader'), ('label_tech', 'vader_aspect')):
        parts = {split: [r for r in rows if r.get(target) is not None and r['split'] == split]
                 for split in ('train', 'validation', 'test')}
        if not all(parts.values()):
            raise ValueError(f'{target}: all original splits must contain completed human labels')
        labels = {split: [r[target] for r in subset] for split, subset in parts.items()}
        scores = {split: vader_scores(subset)[vader_name] for split, subset in parts.items()}
        validation = {threshold: score(labels['validation'], to_labels(scores['validation'], threshold))['macro_f1']
                      for threshold in DEFAULT_THRESHOLDS}
        threshold = max(validation, key=lambda t: (validation[t], -abs(t - .12), -t))
        neutral = np.zeros(len(parts['test']), dtype=int)
        outputs = {'neutral': neutral, 'vader_original': to_labels(scores['test'], .12),
                   'vader_calibrated': to_labels(scores['test'], threshold)}
        validation_scores = {'neutral': score(labels['validation'], [0] * len(parts['validation']))['macro_f1'],
                             'vader_original': validation.get(.12), 'vader_calibrated': validation[threshold]}
        candidates = []
        if len(set(labels['train'])) >= 2:
            for c in (.1, 1., 10.):
                model = model_for(c)
                model.fit([text_for(r, target) for r in parts['train']], labels['train'])
                val = model.predict([text_for(r, target) for r in parts['validation']])
                candidates.append((score(labels['validation'], val)['macro_f1'], c, model))
            svm_validation, selected_c, model = max(candidates, key=lambda row: (row[0], -row[1]))
            outputs['tfidf_svm'] = model.predict([text_for(r, target) for r in parts['test']])
            validation_scores['tfidf_svm'] = svm_validation
        else:
            selected_c = None
        test = {}
        for method, predicted in outputs.items():
            test[method] = score(labels['test'], predicted, [r['story_id'] for r in parts['test']])
            for row, value in zip(parts['test'], predicted, strict=True):
                predictions.append({'target': target, 'method': method, 'story_id': row['story_id'],
                                    'comment_id': row['comment_id'], 'tech': row['tech'],
                                    'human': row[target], 'prediction': int(value)})
        results[target] = {'counts': {split: len(subset) for split, subset in parts.items()},
                           'classes': {split: dict(Counter(map(str, labels[split]))) for split in parts},
                           'test_articles': len({r['story_id'] for r in parts['test']}),
                           'vader_threshold': threshold, 'svm_C': selected_c,
                           'validation_macro_f1': validation_scores,
                           'validation_candidates': [{'C': c, 'macro_f1': f} for f, c, _ in candidates],
                           'test': test}
    return results, predictions


def evaluate_neighbors(rows):
    counts = Counter(r['human_relevant'] for r in rows)
    judged = counts['yes'] + counts['no']
    per_query = {}
    for key in sorted({r['tech'] for r in rows}):
        c = Counter(r['human_relevant'] for r in rows if r['tech'] == key)
        per_query[key] = dict(c)
    return {'reviewed': len(rows), 'judged': judged, 'relevant': counts['yes'],
            'irrelevant': counts['no'], 'unknown': counts['unknown'],
            'queries': len(per_query), 'relevance_on_judged': counts['yes'] / judged if judged else None,
            'coverage': judged / len(rows) if rows else None,
            'relevance_lower': counts['yes'] / len(rows) if rows else None,
            'relevance_upper': (counts['yes'] + counts['unknown']) / len(rows) if rows else None,
            'per_query': per_query, 'scope': 'Only the reviewed pairs; not the entire technology catalog'}


def run(snapshot, output, reviewer=None):
    output = Path(output)
    rows, progress, version = export_snapshot(snapshot, output / 'private', reviewer)
    sentiment, predictions = evaluate_sentiment(rows['comments'])
    dictionaries = {}
    for key in ('titles_dev', 'titles_holdout'):
        dictionary_rows = [{**r, 'gold_techs': set(r['gold_techs'])} for r in rows[key]]
        result = evaluate_dictionary(dictionary_rows)
        (output / f'{key}-details.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
        dictionaries[key] = {k: result[k] for k in ('n', 'micro', 'exact_match')}
    report = {'status': 'available', 'computed_at': datetime.now(UTC).isoformat(),
              'annotation_kind': 'human_single_reviewer_partial', 'reviewers': 1,
              'progress': progress, 'dictionary_sha256': version,
              'dictionary': dictionaries, 'sentiment': sentiment,
              'neighbors': evaluate_neighbors(rows['neighbors']),
              'production': {'method': 'vader', 'whole_threshold': sentiment['label_comment']['vader_threshold'],
                             'aspect_threshold': sentiment['label_tech']['vader_threshold'],
                             'selection': 'Keep the existing algorithm; calibrate thresholds on human validation only'},
              'protocol': {'split': 'Original article-grouped train/validation/test, unchanged',
                           'missing_labels': 'Excluded; never filled with AI labels',
                           'uncertainty': '95% percentile bootstrap over test articles, seed 42, 1000 repeats',
                           'limitations': ['One reviewer; agreement between reviewers was not evaluated',
                                           'Partial convenience sample and few polar test examples',
                                           'Thresholds and C selected on validation; '
                                           'test not used for production choice',
                                           'Dictionary evaluated as frozen; holdout errors must not tune these rules']}}
    (output / 'summary.json').write_text(json.dumps(report, indent=2, allow_nan=False), encoding='utf-8')
    with (output / 'private/test-predictions.csv').open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(predictions[0]))
        writer.writeheader()
        writer.writerows(predictions)
    print(json.dumps({'progress': progress, 'dictionary': dictionaries,
                      'sentiment': {key: {'threshold': value['vader_threshold'],
                                          'test_f1': {method: r['macro_f1'] for method, r in value['test'].items()}}
                                    for key, value in sentiment.items()}, 'neighbors': report['neighbors']}, indent=2))
    return report


@cli_main
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', required=True)
    parser.add_argument('--output-dir', default='artifacts/human_evaluation')
    parser.add_argument('--reviewer')
    args = parser.parse_args()
    run(args.snapshot, args.output_dir, args.reviewer)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
