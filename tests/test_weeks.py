from datetime import UTC, date, datetime

import pytest

from radar.weeks import TZ, Week, last_week, week_id, weeks_back


def test_week_id_and_bounds():
    w = Week.parse("2026-W50")
    assert w.id == "2026-W50"
    assert w.start == date(2026, 12, 7)  # Monday
    assert w.end == date(2026, 12, 13)  # Sunday
    assert w.label == "7–13 Dec"
    assert str(w) == "2026-W50"


def test_label_across_months_and_years():
    assert Week.parse("2026-W49").label == "30 Nov–6 Dec"
    assert Week.parse("2026-W53").label == "28 Dec 2026–3 Jan 2027"


def test_iso_year_boundaries():
    # 2026 has 53 ISO weeks (1 Jan 2026 is a Thursday).
    assert week_id(date(2026, 12, 31)) == "2026-W53"
    assert week_id(date(2027, 1, 3)) == "2026-W53"
    assert week_id(date(2027, 1, 4)) == "2027-W01"
    assert Week.parse("2026-W53").next().id == "2027-W01"
    assert Week.parse("2027-W01").prev().id == "2026-W53"


def test_invalid_weeks_rejected():
    for bad in ("2026-50", "2026-W5", "W50", "2027-W53", "2026-W00"):
        with pytest.raises(ValueError):
            Week.parse(bad)


def test_utc_datetime_is_converted_to_vienna():
    # Sunday 23:30 UTC = Monday 00:30 Vienna (CET, UTC+1) -> next week.
    late_sunday_utc = datetime(2026, 12, 13, 23, 30, tzinfo=UTC)
    assert Week.of(late_sunday_utc).id == "2026-W51"
    assert Week.parse("2026-W51").contains(late_sunday_utc)
    assert not Week.parse("2026-W50").contains(late_sunday_utc)
    # Naive datetimes are treated as UTC.
    assert Week.of(datetime(2026, 12, 13, 23, 30)).id == "2026-W51"
    assert Week.of(datetime(2026, 12, 13, 22, 59)).id == "2026-W50"


def test_summer_time_offset():
    # Sunday 22:30 UTC in July = Monday 00:30 Vienna (CEST, UTC+2).
    assert Week.of(datetime(2026, 7, 12, 22, 30, tzinfo=UTC)).id == week_id(date(2026, 7, 13))
    assert Week.of(datetime(2026, 7, 12, 21, 30, tzinfo=UTC)).id == week_id(date(2026, 7, 12))


def test_week_bounds_are_vienna_midnight_across_dst():
    # Week containing the switch to summer time (29 Mar 2026).
    w = Week.of(date(2026, 3, 29))
    assert w.start_dt == datetime(2026, 3, 23, 0, 0, tzinfo=TZ)
    assert w.start_dt.utcoffset().total_seconds() == 3600
    assert w.end_dt.utcoffset().total_seconds() == 7200
    # 7 calendar days but only 167 real hours (compare in UTC: same-zone subtraction is wall-clock).
    assert (w.end_dt.astimezone(UTC) - w.start_dt.astimezone(UTC)).total_seconds() == 167 * 3600


def test_last_week_from_monday_cron():
    # Cron runs Monday 05:00 UTC (06:00 Vienna) -> report on the week just ended.
    monday_run = datetime(2026, 12, 14, 5, 0, tzinfo=UTC)
    assert last_week(monday_run).id == "2026-W50"
    assert Week.parse("current", now=monday_run).id == "2026-W51"
    # Sunday 23:30 UTC is already Monday in Vienna.
    assert last_week(datetime(2026, 12, 13, 23, 30, tzinfo=UTC)).id == "2026-W50"
    assert last_week(datetime(2026, 12, 13, 22, 30, tzinfo=UTC)).id == "2026-W49"


def test_weeks_back_oldest_first():
    now = datetime(2026, 12, 14, 5, 0, tzinfo=UTC)
    assert [w.id for w in weeks_back(4, now)] == ["2026-W47", "2026-W48", "2026-W49", "2026-W50"]
    with pytest.raises(ValueError):
        weeks_back(0, now)


def test_weeks_are_ordered_and_hashable():
    a, b = Week.parse("2026-W49"), Week.parse("2026-W50")
    assert a < b
    assert len({a, Week.parse("2026-W49")}) == 1
