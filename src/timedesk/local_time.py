from __future__ import annotations

from datetime import date, datetime, timedelta, timezone


VIETNAM_TIMEZONE = timezone(timedelta(hours=7), name="UTC+07:00")


def vietnam_now() -> datetime:
    """Return an aware current time in Vietnam (UTC+7)."""
    return datetime.now(VIETNAM_TIMEZONE)


def vietnam_now_iso() -> str:
    return vietnam_now().isoformat()


def vietnam_today() -> date:
    return vietnam_now().date()


def format_vietnam_datetime(value: str | datetime | None) -> str:
    """Format stored ISO timestamps in UTC+7, including legacy UTC rows."""
    if value in (None, ""):
        return "—"
    parsed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(VIETNAM_TIMEZONE).strftime("%Y-%m-%d %H:%M:%S")
