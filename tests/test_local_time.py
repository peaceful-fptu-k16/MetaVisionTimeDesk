from datetime import datetime

from timedesk.local_time import (
    VIETNAM_TIMEZONE,
    format_vietnam_datetime,
    vietnam_now,
    vietnam_now_iso,
)


def test_legacy_utc_timestamp_is_displayed_in_vietnam_time():
    assert format_vietnam_datetime("2026-12-01T05:48:52+00:00") == "2026-12-01 12:48:52"


def test_naive_legacy_timestamp_is_treated_as_utc():
    assert format_vietnam_datetime("2026-12-01 05:48:52") == "2026-12-01 12:48:52"


def test_new_timestamps_include_explicit_utc_plus_seven_offset():
    current = vietnam_now()
    stored = datetime.fromisoformat(vietnam_now_iso())
    assert current.tzinfo == VIETNAM_TIMEZONE
    assert stored.utcoffset().total_seconds() == 7 * 60 * 60
