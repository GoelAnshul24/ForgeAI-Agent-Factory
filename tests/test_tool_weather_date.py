"""weather (mocked HTTP layer, no network) and current_date (injected clock)."""

from __future__ import annotations

from datetime import datetime, timezone, tzinfo

import httpx
import pytest

from forgeai.tools.current_date import CurrentDateTool
from forgeai.tools.weather import FORECAST_URL, GEOCODE_URL, WeatherTool

_GEO = {"results": [{"name": "Lisbon", "admin1": "Lisbon", "country": "Portugal",
                     "latitude": 38.72, "longitude": -9.13}]}
_FORECAST = {
    "timezone": "Europe/Lisbon",
    "current": {"time": "2026-11-27T10:00", "temperature_2m": 16.4, "relative_humidity_2m": 70,
                "wind_speed_10m": 12.0, "weather_code": 2},
    "daily": {"time": ["2026-11-27", "2026-11-28"], "weather_code": [2, 61],
              "temperature_2m_max": [18.0, 15.5], "temperature_2m_min": [11.0, 10.2],
              "precipitation_sum": [0.0, 4.2], "wind_speed_10m_max": [20.0, 31.0]},
}


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_weather_geocodes_then_forecasts() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        url = str(req.url).split("?")[0]
        return httpx.Response(200, json=_GEO if url == GEOCODE_URL else _FORECAST)

    r = WeatherTool(client=_client(handler)).run(location="Lisbon", days=2)
    assert r.ok, r.error
    out = r.output
    assert out["location"] == "Lisbon, Lisbon, Portugal"
    assert out["current"]["conditions"] == "partly cloudy"
    assert [d["conditions"] for d in out["daily"]] == ["partly cloudy", "slight rain"]
    assert out["daily"][1]["precipitation_mm"] == 4.2
    assert str(seen[1].url).startswith(FORECAST_URL)
    assert seen[1].url.params["forecast_days"] == "2"
    assert seen[1].url.params["latitude"] == "38.72"


def test_weather_with_coordinates_skips_geocoding() -> None:
    calls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(str(req.url))
        return httpx.Response(200, json=_FORECAST)

    r = WeatherTool(client=_client(handler)).run(latitude=51.9, longitude=4.5)
    assert r.ok and len(calls) == 1 and calls[0].startswith(FORECAST_URL)


@pytest.mark.parametrize("handler, msg", [
    (lambda req: (_ for _ in ()).throw(httpx.ConnectError("no network")), "unreachable"),
    (lambda req: (_ for _ in ()).throw(httpx.ReadTimeout("slow")), "timed out"),
    (lambda req: httpx.Response(503, text="down"), "HTTP 503"),
    (lambda req: httpx.Response(200, text="not json"), "invalid JSON"),
    (lambda req: httpx.Response(200, json={"results": []}), "not found"),
    (lambda req: httpx.Response(200, json={"error": True, "reason": "bad"}), "bad"),
])
def test_weather_errors_are_graceful(handler, msg: str) -> None:
    r = WeatherTool(client=_client(handler)).run(location="Nowhere")
    assert not r.ok and msg in r.error


def test_weather_input_validation() -> None:
    tool = WeatherTool(client=_client(lambda req: httpx.Response(200, json={})))
    assert "location" in tool.run().error
    assert not tool.run(location="x", days=30).ok
    assert not tool.run(latitude=200, longitude=0).ok


def _fixed_clock(tz: tzinfo) -> datetime:
    return datetime(2026, 11, 27, 6, 30, tzinfo=timezone.utc).astimezone(tz)


def test_current_date_default_and_override_timezone() -> None:
    tool = CurrentDateTool(default_timezone="UTC", clock=_fixed_clock)
    utc = tool.run().output
    assert utc == {"iso": "2026-11-27T06:30:00+00:00", "date": "2026-11-27", "time": "06:30:00",
                   "weekday": "Friday", "timezone": "UTC", "utc_offset": "+00:00"}
    ist = tool.run(timezone="Asia/Kolkata").output
    assert ist["time"] == "12:00:00" and ist["utc_offset"] == "+05:30"
    ny = tool.run(timezone="America/New_York").output
    assert ny["date"] == "2026-11-27" and ny["utc_offset"] == "-05:00"


def test_current_date_real_clock_and_bad_timezone() -> None:
    tool = CurrentDateTool()
    r = tool.run()
    assert r.ok and datetime.fromisoformat(r.output["iso"]).tzinfo is not None
    bad = tool.run(timezone="Mars/Olympus")
    assert not bad.ok and "unknown timezone" in bad.error
    with pytest.raises(Exception):
        CurrentDateTool(default_timezone="Not/AZone")
