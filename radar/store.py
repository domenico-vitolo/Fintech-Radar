"""Read/write the JSON store in data/ (TDD §6.5). All writes are atomic.

Milestone 1 provides paths and atomic JSON I/O; typed read/write of updates,
reports and run logs is added in milestone 3.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from radar.config import ROOT

DATA_DIR = ROOT / "data"


def updates_path(week: str, data_dir: Path = DATA_DIR) -> Path:
    return data_dir / "updates" / f"{week}.json"


def dropped_path(week: str, data_dir: Path = DATA_DIR) -> Path:
    return data_dir / "dropped" / f"{week}.json"


def report_path(week: str, data_dir: Path = DATA_DIR) -> Path:
    return data_dir / "reports" / f"{week}.json"


def run_path(week: str, data_dir: Path = DATA_DIR) -> Path:
    return data_dir / "runs" / f"{week}.json"


def seen_path(data_dir: Path = DATA_DIR) -> Path:
    return data_dir / "seen.json"


def appstore_snapshot_path(company: str, data_dir: Path = DATA_DIR) -> Path:
    return data_dir / "snapshots" / "appstore" / f"{company}.json"


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def write_json_atomic(path: Path, data: Any) -> None:
    """Write to a temp file in the same folder, then rename over the target."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2, sort_keys=False)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
