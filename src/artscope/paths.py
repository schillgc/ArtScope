from __future__ import annotations

import os
from pathlib import Path


def repo_root() -> Path:
    """Return the repository root for a src-layout checkout."""
    return Path(__file__).resolve().parents[2]


def data_dir() -> Path:
    override = os.environ.get("ARTSCOPE_DATA")
    if override:
        return Path(override).expanduser()
    candidate = repo_root() / "data"
    if candidate.is_dir():
        return candidate
    return Path(__file__).resolve().parent / "_data"
