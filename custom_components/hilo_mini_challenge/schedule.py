"""Pure scheduling helpers (no Home Assistant state) for mini challenges."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, tzinfo
from typing import Any, Iterable

from .const import (
    CONF_AM_ENABLED,
    CONF_AM_END,
    CONF_AM_START,
    CONF_PM_ENABLED,
    CONF_PM_END,
    CONF_PM_START,
    CONF_PREHEAT_MINUTES,
    CONF_RECOVERY_MINUTES,
    CONF_SEASON_ENABLED,
    CONF_SEASON_END,
    CONF_SEASON_START,
    CONF_WEEKDAYS,
    PHASE_OFF,
    PHASE_PRE_HEAT,
    PHASE_RECOVERY,
    PHASE_REDUCTION,
    PHASE_SCHEDULED,
    WEEKDAYS,
)

# Phase keys published by Hilo in sensor.defi_hilo -> next_events[*].phases
_REAL_START_KEYS = ("pre_cold_start", "appreciation_start", "preheat_start", "reduction_start")
_REAL_END_KEYS = ("recovery_end", "reduction_end")
# pyhilo fills missing phases with this placeholder date
_PLACEHOLDER_YEAR = 2099


@dataclass(frozen=True)
class Window:
    """One mini challenge, with absolute (aware) datetimes."""

    period: str  # "am", "pm" or "manual"
    preheat_start: datetime
    reduction_start: datetime
    reduction_end: datetime
    recovery_end: datetime

    @property
    def key(self) -> str:
        """Stable identifier of this window."""
        return f"{self.period}@{self.reduction_start.isoformat()}"

    def phase_at(self, now: datetime) -> str:
        """Phase of this window at a given time."""
        if now < self.preheat_start:
            return PHASE_SCHEDULED
        if now < self.reduction_start:
            return PHASE_PRE_HEAT
        if now < self.reduction_end:
            return PHASE_REDUCTION
        if now < self.recovery_end:
            return PHASE_RECOVERY
        return PHASE_OFF

    def as_dict(self) -> dict[str, str]:
        """Serialize for storage."""
        return {
            "period": self.period,
            "preheat_start": self.preheat_start.isoformat(),
            "reduction_start": self.reduction_start.isoformat(),
            "reduction_end": self.reduction_end.isoformat(),
            "recovery_end": self.recovery_end.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, str]) -> Window:
        """Deserialize from storage."""
        return cls(
            period=data["period"],
            preheat_start=datetime.fromisoformat(data["preheat_start"]),
            reduction_start=datetime.fromisoformat(data["reduction_start"]),
            reduction_end=datetime.fromisoformat(data["reduction_end"]),
            recovery_end=datetime.fromisoformat(data["recovery_end"]),
        )


def parse_time(value: str | time) -> time:
    """Parse 'HH:MM' or 'HH:MM:SS'."""
    if isinstance(value, time):
        return value
    parts = [int(p) for p in str(value).split(":")]
    while len(parts) < 3:
        parts.append(0)
    return time(parts[0], parts[1], parts[2])


def _month_day(value: str | date) -> tuple[int, int]:
    """'YYYY-MM-DD' (year ignored) or 'MM-DD' -> (month, day)."""
    if isinstance(value, date):
        return value.month, value.day
    parts = [int(p) for p in str(value).split("-")]
    return parts[-2], parts[-1]


def in_season(day: date, config: dict[str, Any]) -> bool:
    """True if `day` is inside the yearly season (wraps over New Year)."""
    if not config.get(CONF_SEASON_ENABLED):
        return True
    start = _month_day(config[CONF_SEASON_START])
    end = _month_day(config[CONF_SEASON_END])
    current = (day.month, day.day)
    if start <= end:
        return start <= current <= end
    return current >= start or current <= end


def make_window(
    period: str,
    reduction_start: datetime,
    reduction_end: datetime,
    preheat_minutes: float,
    recovery_minutes: float,
) -> Window:
    """Build a window from the reduction period."""
    if reduction_end <= reduction_start:
        reduction_end += timedelta(days=1)
    return Window(
        period=period,
        preheat_start=reduction_start - timedelta(minutes=preheat_minutes),
        reduction_start=reduction_start,
        reduction_end=reduction_end,
        recovery_end=reduction_end + timedelta(minutes=recovery_minutes),
    )


def windows_for_day(day: date, config: dict[str, Any], tz: tzinfo) -> list[Window]:
    """All configured windows whose reduction starts on `day`."""
    if WEEKDAYS[day.weekday()] not in config[CONF_WEEKDAYS]:
        return []
    if not in_season(day, config):
        return []
    result = []
    for period, enabled, start, end in (
        ("am", CONF_AM_ENABLED, CONF_AM_START, CONF_AM_END),
        ("pm", CONF_PM_ENABLED, CONF_PM_START, CONF_PM_END),
    ):
        if not config[enabled]:
            continue
        r_start = datetime.combine(day, parse_time(config[start]), tzinfo=tz)
        r_end = datetime.combine(day, parse_time(config[end]), tzinfo=tz)
        result.append(
            make_window(
                period,
                r_start,
                r_end,
                config[CONF_PREHEAT_MINUTES],
                config[CONF_RECOVERY_MINUTES],
            )
        )
    return result


def candidate_windows(now: datetime, config: dict[str, Any], tz: tzinfo) -> list[Window]:
    """Windows from yesterday up to a week ahead, sorted by start."""
    local_day = now.astimezone(tz).date()
    windows: list[Window] = []
    for offset in range(-1, 8):
        windows.extend(windows_for_day(local_day + timedelta(days=offset), config, tz))
    return sorted(windows, key=lambda w: w.preheat_start)


def current_or_next_window(
    now: datetime, windows: Iterable[Window]
) -> tuple[Window | None, Window | None]:
    """Return (window running now, next upcoming window)."""
    current = None
    upcoming = None
    for window in windows:
        if window.preheat_start <= now < window.recovery_end and current is None:
            current = window
        elif window.preheat_start > now and upcoming is None:
            upcoming = window
    return current, upcoming


def _to_dt(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str):
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if dt.year >= _PLACEHOLDER_YEAR or dt.tzinfo is None:
        return None
    return dt


def real_event_ranges(next_events: Any) -> list[tuple[datetime, datetime]]:
    """Extract (start, end) of each real Hilo challenge from next_events."""
    ranges: list[tuple[datetime, datetime]] = []
    if not isinstance(next_events, list):
        return ranges
    for event in next_events:
        if not isinstance(event, dict):
            continue
        phases = event.get("phases") or {}
        starts = [d for k in _REAL_START_KEYS if (d := _to_dt(phases.get(k)))]
        ends = [d for k in _REAL_END_KEYS if (d := _to_dt(phases.get(k)))]
        if starts and ends:
            ranges.append((min(starts), max(ends)))
    return ranges


def overlaps_real_event(
    window: Window, ranges: Iterable[tuple[datetime, datetime]]
) -> bool:
    """True if a real Hilo challenge overlaps the window."""
    return any(
        start < window.recovery_end and end > window.preheat_start
        for start, end in ranges
    )
