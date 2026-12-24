# -*- coding: utf-8 -*-
"""Small JSON config helpers shared by CLI, engine, and GUI tools."""

from __future__ import annotations

import copy
import datetime as dt
import json
from pathlib import Path
from typing import Any


def _quarantine_corrupt(path: Path) -> None:
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    broken = path.with_suffix(path.suffix + f".broken-{stamp}")
    try:
        path.replace(broken)
    except OSError:
        pass


def load_json(path: Path, default: dict[str, Any] | None = None) -> dict[str, Any]:
    if not path.exists():
        return copy.deepcopy(default) if default is not None else {}
    try:
        with path.open("r", encoding="utf-8-sig") as handle:
            data = json.load(handle)
    except json.JSONDecodeError:
        _quarantine_corrupt(path)
        return copy.deepcopy(default) if default is not None else {}
    if not isinstance(data, dict):
        _quarantine_corrupt(path)
        return copy.deepcopy(default) if default is not None else {}
    if default is None:
        return data
    merged = copy.deepcopy(default)
    merged.update(data)
    return merged


def save_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        json.dump({key: value for key, value in data.items() if not key.startswith('_runtime_')},
                  handle, ensure_ascii=False, indent=2)
    tmp.replace(path)
