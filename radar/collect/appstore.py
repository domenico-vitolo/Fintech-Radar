"""App Store collector: iTunes Lookup + version snapshots (TDD §7.3).

``GET https://itunes.apple.com/lookup?id={id}&country=at``. If the version differs from the
stored snapshot and ``currentVersionReleaseDate`` is inside the window, the release notes
become a candidate. Apple only returns the latest version, so history starts with the first
run. Saving the new snapshot is the store step's job (milestone 3): ``collect_appstore``
returns it and never writes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from radar.collect.base import CollectError, Http, Window, parse_datetime
from radar.models import AppStoreSnapshot, Candidate, SourceType, content_hash

LOOKUP_URL = "https://itunes.apple.com/lookup"
STORE_COUNTRY = "at"


@dataclass
class AppStoreResult:
    candidates: list[Candidate] = field(default_factory=list)
    snapshot: AppStoreSnapshot | None = None
    app_name: str = ""
    new_version: bool = False
    errors: list[str] = field(default_factory=list)


def lookup(app_id: int, http: Http, country: str = STORE_COUNTRY) -> dict:
    r = http.get(LOOKUP_URL, params={"id": str(app_id), "country": country}, robots=False)
    try:
        results = r.json().get("results", [])
    except ValueError as exc:
        raise CollectError(f"App Store lookup {app_id}: invalid JSON") from exc
    if not results:
        raise CollectError(f"App Store lookup {app_id} ({country}): app not found")
    return results[0]


def collect_appstore(company: str, app_id: int, window: Window, http: Http,
                     previous: AppStoreSnapshot | None = None) -> AppStoreResult:
    res = AppStoreResult()
    info = lookup(app_id, http)
    version = str(info.get("version", "")).strip()
    released = parse_datetime(info.get("currentVersionReleaseDate"))
    notes = (info.get("releaseNotes") or "").strip()
    res.app_name = info.get("trackName", "")
    res.snapshot = AppStoreSnapshot(
        company=company, app_store_id=app_id, version=version or "unknown",
        release_date=released, release_notes=notes, checked_at=datetime.now(UTC),
    )
    res.new_version = previous is None or previous.version != res.snapshot.version
    if res.new_version and window.contains(released) and notes:
        url = info.get("trackViewUrl") or f"https://apps.apple.com/{STORE_COUNTRY}/app/id{app_id}"
        url = url.split("?")[0]
        res.candidates.append(Candidate(
            company=company, source_type=SourceType.app_store, url=url,
            title=f"{res.app_name or company} {version} (App Store)",
            published=released, text=notes, content_hash=content_hash(notes),
        ))
    return res
