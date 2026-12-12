"""Build and install a standalone Windows downloader with a stable executable path."""
import argparse
import json
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--install-dir', type=Path, required=True)
    parser.add_argument('--data-dir', type=Path, required=True)
    args = parser.parse_args()
    if sys.platform != 'win32':
        parser.error('Build the Windows executable on Windows')
    root = Path(__file__).resolve().parents[1]
    install = args.install_dir.resolve()
    data = args.data_dir.resolve()
    if install.exists():
        parser.error(f'Installation directory already exists: {install}; choose a new empty directory')
    artifacts = (root / 'artifacts' / 'windows-downloader').resolve()
    environment, work, dist, cache = (artifacts / name for name in ('build-env', 'work', 'dist', 'cache'))
    # PyInstaller can clear these directories. Keep every generated path inside artifacts.
    for path in (environment, work, dist, cache):
        if not path.resolve().is_relative_to(artifacts):
            raise ValueError('Build path escaped its artifacts directory')
    artifacts.mkdir(parents=True, exist_ok=True)
    python = environment / 'Scripts' / 'python.exe'
    if not python.is_file():
        venv.EnvBuilder(with_pip=True).create(environment)
    subprocess.run([str(python), '-m', 'pip', 'install', '--disable-pip-version-check',
                    '-r', str(root / 'requirements-downloader-build.txt')], check=True)
    subprocess.run([
        str(python), '-m', 'PyInstaller', '--noconfirm', '--clean', '--onedir', '--console',
        '--name', 'hn-downloader', '--paths', str(root), '--distpath', str(dist),
        '--workpath', str(work), '--specpath', str(artifacts),
        str(root / 'scripts' / 'downloader_exe.py')], cwd=root, check=True,
        env=os.environ | {'PYINSTALLER_CONFIG_DIR': str(cache)})
    bundle = dist / 'hn-downloader'
    arguments = ['--output', str(data), '--weeks', '52', '--include-current-week',
                 '--comments', 'tech', '--workers', '6', '--requests-per-second', '10']
    (bundle / 'downloader.json').write_text(
        json.dumps({'args': arguments}, ensure_ascii=False, indent=2), encoding='utf-8')
    for file in (root / 'scripts' / 'windows_downloader').iterdir():
        if file.is_file():
            shutil.copy2(file, bundle / file.name)
    shutil.copy2(root / 'docs' / 'WINDOWS_DOWNLOADER.md', bundle / 'README.md')
    shutil.copytree(bundle, install)  # Refuse to overwrite any existing installation or dataset.
    print(f'Executable: {install / "hn-downloader.exe"}', flush=True)
    print(f'Data: {data}', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
