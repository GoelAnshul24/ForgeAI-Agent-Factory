"""Current date/time, timezone-aware."""

from __future__ import annotations

from datetime import datetime, tzinfo
from typing import Any, Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field

from forgeai.tools.base import Tool, ToolError, ToolInput


def _zone(name: str) -> tzinfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ToolError(f"unknown timezone {name!r}; use an IANA name like 'Europe/Paris'") from exc


class CurrentDateInput(ToolInput):
    """Arguments for `current_date`."""

    timezone: str | None = Field(
        default=None, max_length=64,
        description="IANA timezone, e.g. 'Asia/Kolkata' (default: the agent's configured zone)",
    )


class CurrentDateTool(Tool):
    """Today's date and the current time."""

    name = "current_date"
    description = "Returns the current date, time, weekday and UTC offset in a given timezone."
    when_to_use = (
        "Answers depend on today's date: deadlines, notice periods, ages, 'how many days until', "
        "whether something is expired or upcoming, day-of-week schedules."
    )
    when_not_to_use = (
        "Answers never depend on what day it is (static facts, lookups, definitions)."
    )
    input_model = CurrentDateInput
    safe_timeout = 2.0
    example_args = {"timezone": "UTC"}

    def __init__(self, default_timezone: str = "UTC",
                 clock: Callable[[tzinfo], datetime] | None = None) -> None:
        """Create the tool. `clock` (tz -> aware datetime) can be injected for testing."""
        _zone(default_timezone)  # fail fast on a bad config value
        self.default_timezone = default_timezone
        self._clock = clock or (lambda tz: datetime.now(tz))

    def context_note(self) -> str:
        """Report the default timezone."""
        return f"Default timezone: {self.default_timezone}"

    def _run(self, args: CurrentDateInput) -> dict[str, Any]:
        tz_name = args.timezone or self.default_timezone
        now = self._clock(_zone(tz_name))
        offset = now.strftime("%z")
        return {
            "iso": now.isoformat(timespec="seconds"),
            "date": now.date().isoformat(),
            "time": now.strftime("%H:%M:%S"),
            "weekday": now.strftime("%A"),
            "timezone": tz_name,
            "utc_offset": f"{offset[:3]}:{offset[3:]}" if offset else "+00:00",
        }
