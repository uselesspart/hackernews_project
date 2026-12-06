#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
if [ -x venv/bin/python ]; then
  exec venv/bin/python -m scripts.demo --open-browser "$@"
fi
exec python3 -m scripts.demo --open-browser "$@"
