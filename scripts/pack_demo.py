"""Create a local demonstration backup with a consistent database and SHA256 manifest.

This is a data/build backup, not a bundled Python runtime. No annotation files are included.
"""
import argparse
import hashlib
import json
import shutil
import sqlite3
import tempfile
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from utils.cli import cli_main


def pack_demo(db, model, frontend, output, wheel=None, evaluation=None):
    db, model, frontend, output = map(Path, (db, model, frontend, output))
    if not db.is_file() or not model.is_file() or not (frontend / 'index.html').is_file():
        raise ValueError('Database, context model and built frontend are required')
    if output.exists():
        raise ValueError('Refusing to overwrite an existing demo archive')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='hn-demo-') as tmp:
        root = Path(tmp)
        (root / 'artifacts/study/models').mkdir(parents=True)
        with (closing(sqlite3.connect(f'file:{db.resolve().as_posix()}?mode=ro', uri=True)) as source,
              closing(sqlite3.connect(root / 'artifacts/study/hn.db')) as target):
            source.backup(target)
            if target.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ValueError('Snapshot database failed integrity_check')
        for path in model.parent.glob(model.name + '*'):
            if path.is_file():
                shutil.copy2(path, root / 'artifacts/study/models' / path.name)
        shutil.copytree(frontend, root / 'frontend/dist')
        if evaluation is not None:
            # Only the public aggregate schema is bundled; never package a raw annotation export.
            from analytics.embeddings.scripts.evaluate_tech import dictionary_version
            from api.routers.evaluation import HumanEvaluation
            data = HumanEvaluation.model_validate_json(Path(evaluation).read_text(encoding='utf-8'))
            if data.status != 'available':
                raise ValueError('An available human evaluation is required')
            report_dir = root / 'artifacts/human_evaluation'
            report_dir.mkdir()
            # Keep version identity for the API, alongside the filtered public schema.
            original = json.loads(Path(evaluation).read_text(encoding='utf-8'))
            if original.get('dictionary_sha256') != dictionary_version():
                raise ValueError('The evaluation belongs to another dictionary version')
            aggregate = data.model_dump()
            aggregate['dictionary_sha256'] = original['dictionary_sha256']
            (report_dir / 'summary.json').write_text(json.dumps(aggregate, indent=2), encoding='utf-8')
        if wheel is not None:
            wheel = Path(wheel)
            if not wheel.is_file():
                raise ValueError(f'Wheel not found: {wheel}')
            (root / 'code').mkdir()
            shutil.copy2(wheel, root / 'code' / wheel.name)
        project = Path(__file__).resolve().parents[1]
        for name in ('Run-Demo.cmd', 'start-demo.sh', 'docs/DEFENSE.md', 'docs/presentation.html'):
            source = project / name
            if source.is_file():
                destination = root / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)
        (root / 'README.txt').write_text(
            'Local Hacker News demo backup. Python 3.11+ and project dependencies are required.\n'
            'Extract into an empty directory. Activate a compatible Python environment, then run:\n'
            '  python -m pip install code/<wheel-file>.whl\n'
            '  python -m scripts.demo --check\n'
            '  python -m scripts.demo --open-browser\n'
            'The first install may need Internet for dependencies; the demo itself works offline.\n'
            'Slides: docs/presentation.html. Defense scenario: docs/DEFENSE.md.\n'
            'Only anonymous human-evaluation aggregates are included; annotations stay private.\n', encoding='utf-8')
        files = {}
        for path in root.rglob('*'):
            if path.is_file():
                with path.open('rb') as stream:
                    files[path.relative_to(root).as_posix()] = hashlib.file_digest(stream, 'sha256').hexdigest()
        (root / 'manifest.json').write_text(json.dumps({
            'created_at': datetime.now(UTC).isoformat(), 'files_sha256': files,
            'model': model.name, 'requires': 'Project checkout and Python dependencies; see docs/DEFENSE.md',
            'code_wheel': wheel.name if wheel else None,
            'human_evaluation_included': evaluation is not None,
            'annotation_data_included': False}, indent=2), encoding='utf-8')
        with ZipFile(output, 'x', compression=ZIP_DEFLATED, compresslevel=1) as archive:
            for path in root.rglob('*'):
                if path.is_file():
                    archive.write(path, path.relative_to(root).as_posix())
    return output


@cli_main
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', default='artifacts/study/hn.db')
    parser.add_argument('--model', default='artifacts/study/models/context.kv')
    parser.add_argument('--frontend', default='frontend/dist')
    parser.add_argument('--output', default='artifacts/defense/demo-backup.zip')
    parser.add_argument('--wheel', help='Optional built project wheel to include alongside data')
    parser.add_argument('--evaluation', help='Anonymous human-evaluation summary to include in the demo')
    args = parser.parse_args()
    print(pack_demo(args.db, args.model, args.frontend, args.output, args.wheel, args.evaluation))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
