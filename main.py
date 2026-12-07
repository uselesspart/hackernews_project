"""Start Hacker News Analytics: API and built React application in one process."""
import argparse
import json
import os
import sqlite3
import threading
import webbrowser
from contextlib import closing
from pathlib import Path

from utils.cli import cli_main


def check_application(db, frontend):
    if not db.is_file():
        raise ValueError(f'Database not found: {db}')
    if not (frontend / 'index.html').is_file():
        raise ValueError('Build the frontend first: cd frontend; npm run build')
    with closing(sqlite3.connect(f'file:{db.as_posix()}?mode=ro', uri=True)) as conn:
        counts = {t: conn.execute(f'SELECT count(*) FROM {t}').fetchone()[0]
                  for t in ('story', 'comment', 'tech_metrics')}
        if not counts['story'] or not counts['tech_metrics']:
            raise ValueError('The selected database has no stories or precomputed metrics')
        counts['period'] = conn.execute('SELECT min(time), max(time) FROM story').fetchone()
        exists = conn.execute("SELECT 1 FROM sqlite_master WHERE name='tech_forecast'").fetchone()
        counts['forecasts'] = conn.execute('SELECT count(*) FROM tech_forecast').fetchone()[0] if exists else 0
    return counts


@cli_main
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, default=Path('artifacts/study/hn.db'))
    parser.add_argument('--frontend', type=Path, default=Path('frontend/dist'))
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--check', action='store_true', help='Check resources without starting the server')
    parser.add_argument('--context-model', type=Path, default=Path('artifacts/study/models/context.kv'))
    parser.add_argument('--evaluation-report', type=Path, default=Path('artifacts/human_evaluation/summary.json'))
    parser.add_argument('--open-browser', action='store_true', help='Open the app when this server is ready')
    args = parser.parse_args()
    db, frontend = args.db.resolve(), args.frontend.resolve()
    if not 1 <= args.port <= 65535:
        raise ValueError('port must be between 1 and 65535')
    counts = check_application(db, frontend)
    from analytics.embeddings.scripts.evaluate_tech import dictionary_version
    from api.routers.evaluation import HumanEvaluation
    report_path = args.evaluation_report.resolve()
    report_data = json.loads(report_path.read_text(encoding='utf-8'))
    report = HumanEvaluation.model_validate(report_data)
    if report.status != 'available' or report_data.get('dictionary_sha256') != dictionary_version():
        raise ValueError('A current human evaluation is required; run scripts.evaluate_human_snapshot first')
    if not report.sentiment or not report.dictionary or not report.production:
        raise ValueError('The human evaluation is incomplete')
    print(f'Human evaluation: {report.computed_at}; reviewers={report.reviewers}; '
          f'whole threshold={report.production.whole_threshold}', flush=True)
    model = args.context_model.resolve()
    if not model.is_file() and args.context_model == Path('artifacts/study/models/context.kv'):
        model = Path('artifacts/study/models/context.model').resolve()
    if not model.is_file():
        raise ValueError(f'Context model not found: {model}')
    print(f'Database: {db}\nDataset: {counts}', flush=True)
    if args.check:
        from analytics.embeddings.inference import load_vectors
        vectors = load_vectors(str(model))
        print(f'Model: {model.name}; vocabulary={len(vectors)}; dimensions={vectors.vector_size}', flush=True)
        return 0
    # Keep model loading in request-time inference, including when started by the debugger.
    print(f'Model: {model.name}; loaded on first inference request', flush=True)
    print(f'Application: http://127.0.0.1:{args.port}', flush=True)
    os.environ['HN_DB_URL'] = f'sqlite:///{db.as_posix()}'
    os.environ['HN_FRONTEND_DIR'] = str(frontend)
    os.environ['HN_CONTEXT_MODEL'] = str(model)
    os.environ['HN_EVALUATION_REPORT'] = str(report_path)
    import uvicorn
    server = uvicorn.Server(uvicorn.Config(
        'api.main:create_app', factory=True, host='127.0.0.1', port=args.port, log_level='info'))
    if args.open_browser:
        def open_when_ready():
            for _ in range(600):
                if server.started:
                    webbrowser.open(f'http://127.0.0.1:{args.port}')
                    return
                if server.should_exit:
                    return
                threading.Event().wait(0.1)
        threading.Thread(target=open_when_ready, daemon=True).start()
    server.run()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
