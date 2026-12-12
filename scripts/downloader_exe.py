"""Frozen downloader entry point; all HTTP requests run inside hn-downloader.exe."""
import json
import sys
from pathlib import Path

from scripts.backfill import main as backfill_main
from utils.cli import cli_main


def application_directory() -> Path:
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def default_arguments(directory: Path) -> list[str]:
    settings = directory / 'downloader.json'
    if settings.is_file():
        value = json.loads(settings.read_text(encoding='utf-8-sig'))
        arguments = value.get('args') if isinstance(value, dict) else None
        if not isinstance(arguments, list) or not all(isinstance(arg, str) for arg in arguments):
            raise ValueError('downloader.json must contain an args array of strings')
        return arguments
    return ['--output', str(directory / 'data'), '--weeks', '52', '--include-current-week',
            '--comments', 'tech', '--workers', '6', '--requests-per-second', '10']


@cli_main
def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace', line_buffering=True)
    # Explicit command-line options override the defaults in downloader.json.
    sys.argv = [sys.argv[0], *default_arguments(application_directory()), *sys.argv[1:]]
    return backfill_main()


if __name__ == '__main__':
    raise SystemExit(main())
