#!/usr/bin/env bash
set -eu

PET_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROOT=$(CDPATH= cd -- "$PET_DIR/.." && pwd)
if [ -n "${MAICA_PYTHON:-}" ]; then
    PYTHON=$MAICA_PYTHON
elif [ -x "$ROOT/.venv/bin/python" ]; then
    PYTHON=$ROOT/.venv/bin/python
elif [ -x "$HOME/.venvs/maica-cli-gui/bin/python" ]; then
    PYTHON=$HOME/.venvs/maica-cli-gui/bin/python
else
    PYTHON=python3
fi

if ! command -v "$PYTHON" >/dev/null 2>&1; then
    printf '%s\n' 'Python was not found. Set MAICA_PYTHON to your virtual environment interpreter.' >&2
    exit 127
fi
exec "$PYTHON" -B "$PET_DIR/monika_pet.py" "$@"
