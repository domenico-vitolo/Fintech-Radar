"""Read/write the JSON store in data/ (TDD §6.5). All writes are atomic.

Typed helpers validate on read and on write, so a malformed file fails loudly instead of
spreading. Week files are merged by key (update ``id`` / dropped ``url``) so a re-run or a
resumed run never loses what an earlier run stored (TDD §7.4).
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from radar.config import ROOT
from radar.models import AppStoreSnapshot, DroppedItem, ReportDoc, RunLog, SeenIndex, Update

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


# --------------------------------------------------------------------------- typed helpers


def load_updates(week: str, data_dir: Path = DATA_DIR) -> list[Update]:
    return [Update.model_validate(u) for u in read_json(updates_path(week, data_dir), [])]


def save_updates(week: str, updates: list[Update], data_dir: Path = DATA_DIR) -> None:
    for u in updates:
        if u.week != week:
            raise ValueError(f"update {u.id} belongs to {u.week}, not {week}")
    ordered = sorted(updates, key=lambda u: (u.date, u.company, u.id))
    write_json_atomic(updates_path(week, data_dir), [u.model_dump(mode="json") for u in ordered])


def merge_updates_into_week(week: str, new: list[Update], data_dir: Path = DATA_DIR,
                            remove_ids: set[str] | None = None) -> list[Update]:
    """Stored updates of the week + ``new`` (same id → new wins), minus ``remove_ids``."""
    by_id = {u.id: u for u in load_updates(week, data_dir)}
    for u in new:
        by_id[u.id] = u
    for i in remove_ids or ():
        by_id.pop(i, None)
    merged = list(by_id.values())
    save_updates(week, merged, data_dir)
    return merged


def load_dropped(week: str, data_dir: Path = DATA_DIR) -> list[DroppedItem]:
    return [DroppedItem.model_validate(d) for d in read_json(dropped_path(week, data_dir), [])]


def merge_dropped_into_week(week: str, new: list[DroppedItem], data_dir: Path = DATA_DIR,
                            kept_urls: set[str] | None = None) -> list[DroppedItem]:
    """Stored dropped items + ``new`` (same url → new wins); URLs now kept are removed."""
    by_url = {d.url: d for d in load_dropped(week, data_dir)}
    for d in new:
        by_url[d.url] = d
    for url in kept_urls or ():
        by_url.pop(url, None)
    merged = sorted(by_url.values(), key=lambda d: (d.company, str(d.published), d.url))
    write_json_atomic(dropped_path(week, data_dir), [d.model_dump(mode="json") for d in merged])
    return merged


def load_seen(data_dir: Path = DATA_DIR) -> SeenIndex:
    return dict(read_json(seen_path(data_dir), {}))


def save_seen(seen: SeenIndex, data_dir: Path = DATA_DIR) -> None:
    write_json_atomic(seen_path(data_dir), dict(sorted(seen.items())))


def load_snapshot(company: str, data_dir: Path = DATA_DIR) -> AppStoreSnapshot | None:
    raw = read_json(appstore_snapshot_path(company, data_dir))
    return AppStoreSnapshot.model_validate(raw) if raw else None


def save_snapshot(snap: AppStoreSnapshot, data_dir: Path = DATA_DIR) -> None:
    write_json_atomic(appstore_snapshot_path(snap.company, data_dir), snap.model_dump(mode="json"))


def load_report(week: str, data_dir: Path = DATA_DIR) -> ReportDoc | None:
    raw = read_json(report_path(week, data_dir))
    return ReportDoc.model_validate(raw) if raw else None


def save_report(doc: ReportDoc, data_dir: Path = DATA_DIR) -> None:
    write_json_atomic(report_path(doc.week, data_dir), doc.dump())


def report_weeks(data_dir: Path = DATA_DIR) -> list[str]:
    """Weeks that have a stored report, oldest first."""
    folder = data_dir / "reports"
    return sorted(p.stem for p in folder.glob("*.json")) if folder.exists() else []


def stored_update_weeks(data_dir: Path = DATA_DIR) -> list[str]:
    """Weeks that have an updates file, oldest first."""
    folder = data_dir / "updates"
    return sorted(p.stem for p in folder.glob("*.json")) if folder.exists() else []


def load_run(week: str, data_dir: Path = DATA_DIR) -> RunLog | None:
    raw = read_json(run_path(week, data_dir))
    return RunLog.model_validate(raw) if raw else None


def save_run(log: RunLog, data_dir: Path = DATA_DIR) -> None:
    write_json_atomic(run_path(log.week, data_dir), log.model_dump(mode="json"))
