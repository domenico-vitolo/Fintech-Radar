"""ISO week helpers in Europe/Vienna time (TDD §7.1).

A "week" is an ISO week: Monday 00:00 to Sunday 23:59:59 in Vienna local time.
Week IDs look like ``2026-W50``. Naive datetimes are treated as UTC.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Vienna")
WEEK_ID_RE = re.compile(r"^(\d{4})-W(\d{2})$")

_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def now_vienna() -> datetime:
    return datetime.now(TZ)


def to_vienna(dt: datetime) -> datetime:
    """Convert a datetime to Vienna time. Naive values are assumed to be UTC."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(TZ)


def _as_vienna_date(value: date | datetime) -> date:
    if isinstance(value, datetime):
        return to_vienna(value).date()
    return value


@dataclass(frozen=True, order=True)
class Week:
    year: int
    number: int

    def __post_init__(self) -> None:
        # date.fromisocalendar raises ValueError for e.g. W53 in a 52-week year.
        date.fromisocalendar(self.year, self.number, 1)

    # --- construction -------------------------------------------------------
    @classmethod
    def of(cls, value: date | datetime) -> Week:
        """The week containing a date, or a datetime (converted to Vienna time first)."""
        iso = _as_vienna_date(value).isocalendar()
        return cls(iso.year, iso.week)

    @classmethod
    def parse(cls, text: str, now: datetime | None = None) -> Week:
        """Parse ``2026-W50``, ``last`` (previous complete week) or ``current``."""
        text = text.strip()
        if text in ("last", "current"):
            this = cls.of(now if now is not None else now_vienna())
            return this.prev() if text == "last" else this
        m = WEEK_ID_RE.match(text)
        if not m:
            raise ValueError(f"Invalid week {text!r}: expected YYYY-Www, 'last' or 'current'")
        try:
            return cls(int(m.group(1)), int(m.group(2)))
        except ValueError as exc:
            raise ValueError(f"Week {text!r} does not exist") from exc

    # --- properties ---------------------------------------------------------
    @property
    def id(self) -> str:
        return f"{self.year}-W{self.number:02d}"

    @property
    def start(self) -> date:
        """Monday."""
        return date.fromisocalendar(self.year, self.number, 1)

    @property
    def end(self) -> date:
        """Sunday (inclusive)."""
        return self.start + timedelta(days=6)

    @property
    def start_dt(self) -> datetime:
        """Monday 00:00 Vienna (aware)."""
        return datetime.combine(self.start, time.min, tzinfo=TZ)

    @property
    def end_dt(self) -> datetime:
        """Next Monday 00:00 Vienna (aware, exclusive bound)."""
        return datetime.combine(self.start + timedelta(days=7), time.min, tzinfo=TZ)

    @property
    def label(self) -> str:
        """Human range like ``7–13 Dec``, ``30 Nov–6 Dec`` or ``28 Dec 2026–3 Jan 2027``."""
        s, e = self.start, self.end
        if s.year != e.year:
            return f"{s.day} {_MONTHS[s.month - 1]} {s.year}–{e.day} {_MONTHS[e.month - 1]} {e.year}"
        if s.month != e.month:
            return f"{s.day} {_MONTHS[s.month - 1]}–{e.day} {_MONTHS[e.month - 1]}"
        return f"{s.day}–{e.day} {_MONTHS[e.month - 1]}"

    # --- navigation / tests -------------------------------------------------
    def prev(self, n: int = 1) -> Week:
        return Week.of(self.start - timedelta(weeks=n))

    def next(self, n: int = 1) -> Week:
        return Week.of(self.start + timedelta(weeks=n))

    def contains(self, value: date | datetime) -> bool:
        return self.start <= _as_vienna_date(value) <= self.end

    def __str__(self) -> str:
        return self.id


def last_week(now: datetime | None = None) -> Week:
    """The most recent complete week (the one before the current Vienna week)."""
    return Week.parse("last", now=now)


def weeks_back(n: int, now: datetime | None = None) -> list[Week]:
    """The last ``n`` complete weeks, oldest first (used by the backfill)."""
    if n < 1:
        raise ValueError("n must be >= 1")
    newest = last_week(now)
    return [newest.prev(i) for i in range(n - 1, -1, -1)]


def week_id(value: date | datetime) -> str:
    return Week.of(value).id
