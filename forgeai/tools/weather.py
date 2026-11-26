"""Weather via the keyless Open-Meteo API (geocoding + forecast)."""

from __future__ import annotations

from typing import Any

import httpx
from pydantic import Field, model_validator

from forgeai.tools.base import Tool, ToolError, ToolInput

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

# WMO weather interpretation codes (subset grouped as documented by Open-Meteo)
_WMO: dict[int, str] = {
    0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast",
    45: "fog", 48: "depositing rime fog",
    51: "light drizzle", 53: "moderate drizzle", 55: "dense drizzle",
    56: "light freezing drizzle", 57: "dense freezing drizzle",
    61: "slight rain", 63: "moderate rain", 65: "heavy rain",
    66: "light freezing rain", 67: "heavy freezing rain",
    71: "slight snow", 73: "moderate snow", 75: "heavy snow", 77: "snow grains",
    80: "slight rain showers", 81: "moderate rain showers", 82: "violent rain showers",
    85: "slight snow showers", 86: "heavy snow showers",
    95: "thunderstorm", 96: "thunderstorm with slight hail", 99: "thunderstorm with heavy hail",
}


def describe_code(code: Any) -> str:
    """Human-readable text for a WMO weather code."""
    try:
        return _WMO.get(int(code), f"weather code {code}")
    except (TypeError, ValueError):
        return "unknown"


class WeatherInput(ToolInput):
    """Arguments for `weather`: a place name, or explicit coordinates."""

    location: str | None = Field(default=None, max_length=100,
                                 description="City or place name, e.g. 'Rotterdam'")
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    days: int = Field(default=1, ge=1, le=7, description="Forecast days including today")

    @model_validator(mode="after")
    def _need_place(self) -> "WeatherInput":
        has_coords = self.latitude is not None and self.longitude is not None
        if not has_coords and not (self.location and self.location.strip()):
            raise ValueError("give 'location' or both 'latitude' and 'longitude'")
        return self


class WeatherTool(Tool):
    """Current conditions and a short daily forecast for a place."""

    name = "weather"
    description = (
        "Gets current weather (temperature, wind, humidity, conditions) and a daily forecast "
        "of up to 7 days for a named place or coordinates, from the public Open-Meteo service."
    )
    when_to_use = (
        "The assistant's job genuinely depends on live or forecast weather: outdoor operations, "
        "travel or field logistics, voyage/route planning, events, agriculture."
    )
    when_not_to_use = (
        "Questions are answered from documents alone (policies, catalogues, procedures, "
        "product or HR information). Attaching weather to such an agent is a defect."
    )
    input_model = WeatherInput
    safe_timeout = 15.0
    example_args = {"location": "Lisbon", "days": 2}

    def __init__(self, client: httpx.Client | None = None, http_timeout: float = 8.0) -> None:
        """Create the tool; inject `client` (e.g. with `httpx.MockTransport`) for testing."""
        self._client = client
        self.http_timeout = http_timeout

    def _get(self, url: str, params: dict[str, Any]) -> dict[str, Any]:
        client = self._client or httpx.Client(timeout=self.http_timeout)
        try:
            resp = client.get(url, params=params, timeout=self.http_timeout)
        except httpx.TimeoutException as exc:
            raise ToolError("weather service timed out; try again later") from exc
        except httpx.HTTPError as exc:
            raise ToolError(f"weather service unreachable (offline?): {type(exc).__name__}") from exc
        finally:
            if self._client is None:
                client.close()
        if resp.status_code != 200:
            raise ToolError(f"weather service returned HTTP {resp.status_code}")
        try:
            data = resp.json()
        except ValueError as exc:
            raise ToolError("weather service returned invalid JSON") from exc
        if not isinstance(data, dict):
            raise ToolError("weather service returned an unexpected response")
        if data.get("error"):
            raise ToolError(f"weather service error: {data.get('reason', 'unknown')}")
        return data

    def _geocode(self, name: str) -> dict[str, Any]:
        data = self._get(GEOCODE_URL, {"name": name.strip(), "count": 1, "format": "json"})
        results = data.get("results") or []
        if not results:
            raise ToolError(f"location {name!r} not found")
        r = results[0]
        return {
            "name": ", ".join(p for p in (r.get("name"), r.get("admin1"), r.get("country")) if p),
            "latitude": r["latitude"],
            "longitude": r["longitude"],
        }

    def _run(self, args: WeatherInput) -> dict[str, Any]:
        if args.latitude is not None and args.longitude is not None:
            place = {"name": args.location or f"{args.latitude},{args.longitude}",
                     "latitude": args.latitude, "longitude": args.longitude}
        else:
            place = self._geocode(args.location or "")
        data = self._get(FORECAST_URL, {
            "latitude": place["latitude"],
            "longitude": place["longitude"],
            "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,"
                     "wind_speed_10m_max,weather_code",
            "timezone": "auto",
            "forecast_days": args.days,
        })
        cur = data.get("current") or {}
        daily = data.get("daily") or {}
        days = []
        for i, date in enumerate(daily.get("time") or []):
            def at(key: str) -> Any:
                vals = daily.get(key) or []
                return vals[i] if i < len(vals) else None
            days.append({
                "date": date,
                "conditions": describe_code(at("weather_code")),
                "temp_max_c": at("temperature_2m_max"),
                "temp_min_c": at("temperature_2m_min"),
                "precipitation_mm": at("precipitation_sum"),
                "wind_max_kmh": at("wind_speed_10m_max"),
            })
        return {
            "location": place["name"],
            "latitude": place["latitude"],
            "longitude": place["longitude"],
            "timezone": data.get("timezone"),
            "current": {
                "time": cur.get("time"),
                "temperature_c": cur.get("temperature_2m"),
                "humidity_pct": cur.get("relative_humidity_2m"),
                "wind_speed_kmh": cur.get("wind_speed_10m"),
                "conditions": describe_code(cur.get("weather_code")),
            },
            "daily": days,
            "source": "open-meteo.com",
        }
