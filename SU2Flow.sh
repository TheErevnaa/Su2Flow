#!/bin/sh
set -eu
base=$(dirname "$0")
if [ -x "$base/.venv/bin/python" ]; then
    exec "$base/.venv/bin/python" "$base/app/main.py" "$@"
fi
exec python3 "$base/app/main.py" "$@"
