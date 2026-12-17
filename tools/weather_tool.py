"""
tools/weather_tool.py — Live weather tool for ZERO.

Uses Open-Meteo (https://open-meteo.com) — a free, no-API-key weather service
with a documented API.  Geocoding resolves city names to coordinates; the
forecast endpoint returns current conditions and daily forecasts.

All data comes from the provider.  ZERO never invents weather conditions,
temperatures, or forecasts.
"""

from __future__ import annotations

from datetime import datetime, timezone, timedelta
from typing import Any
from urllib.parse import quote

import httpx

from core.tools import Tool, ToolParameter, ToolResult, ToolResultStatus, SafetyLevel
from logger import logger
from tools.web_utils import (
    DEFAULT_TIMEOUT,
    create_http_client,
    fetch_bounded,
    validate_url,
)

# Open-Meteo endpoints (no API key required).
GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

# Simple in-memory cache: {cache_key: (expiry_time, data)}
# Cache key is "{normalized_city}:{temp_unit}" (see execute()). Trade-offs:
#   - Avoids geocoding on cache hits.
#   - Identical bare city names in different regions/countries are not
#     distinguished unless the query includes a qualifier (e.g. "Kochi, Japan"),
#     matching the geocoder's own first-result resolution.
#   - Units are part of the key because they change the rendered result.
#   - Geocoding still runs on cache expiry and on unit changes; a separate
#     geocode cache could reduce this further but is not implemented to keep
#     the design minimal.
_WEATHER_CACHE = {}
CACHE_TTL_SECONDS = 600  # 10 minutes

# Unit groups supported by Open-Meteo.
VALID_UNITS = {"celsius", "fahrenheit"}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _cache_get(key: str):
    entry = _WEATHER_CACHE.get(key)
    if not entry:
        return None
    expiry, data = entry
    if datetime.now(timezone.utc) > expiry:
        _WEATHER_CACHE.pop(key, None)
        return None
    return data


def _cache_set(key: str, data: Any, ttl: int = CACHE_TTL_SECONDS):
    _WEATHER_CACHE[key] = (datetime.now(timezone.utc) + timedelta(seconds=ttl), data)


def _fetch_json(client, url: str, params: dict) -> Any:
    """Fetch JSON from *url* with query params, validating the URL first."""
    from urllib.parse import urlencode

    full = f"{url}?{urlencode(params)}"
    safe = validate_url(full)
    response = fetch_bounded(client, safe)
    return response.json()


# ---------------------------------------------------------------------------
# Tool
# ---------------------------------------------------------------------------


class WeatherTool(Tool):
    """Retrieve live weather conditions and forecasts from Open-Meteo."""

    @property
    def name(self) -> str:
        return "get_weather"

    @property
    def description(self) -> str:
        return (
            "Get live weather conditions and forecast for a city. "
            "Returns current temperature, conditions, high/low, precipitation, "
            "and wind.  If no city is given, uses the configured default "
            "location or asks the user.  Data comes from Open-Meteo."
        )

    @property
    def parameters(self) -> list:
        return [
            ToolParameter(
                "city",
                "City name (e.g. 'Kochi', 'Thiruvananthapuram'). Optional if a "
                "default location is configured.",
                required=False,
            ),
            ToolParameter(
                "units",
                "Temperature unit: 'celsius' or 'fahrenheit'.",
                type="string",
                required=False,
                default="celsius",
            ),
        ]

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.READ_ONLY

    def execute(self, **params) -> ToolResult:
        import httpx

        city = params.get("city", "").strip()
        units = params.get("units", "celsius").strip().lower()
        if units not in VALID_UNITS:
            units = "celsius"

        temp_unit = "celsius" if units == "celsius" else "fahrenheit"

        # Determine the location.
        if not city:
            city = self._get_default_location()
        if not city:
            return ToolResult(
                status=ToolResultStatus.INVALID_ARGUMENT,
                error=(
                    "No city specified and no default weather location is "
                    "configured. Please tell me which city you want the "
                    "weather for (e.g. 'weather in Kochi')."
                ),
            )

        # City-based cache check (before geocoding) so cache hits avoid
        # redundant geocoding. Keyed by normalized city name + temp unit.
        normalized_city = " ".join(city.split()).casefold()
        cache_key = f"{normalized_city}:{temp_unit}"
        cached = _cache_get(cache_key)
        if cached is not None:
            return ToolResult(
                status=ToolResultStatus.SUCCESS,
                message=cached["message"],
                data={**cached["data"], "cached": True},
            )

        try:
            client = create_http_client(timeout=DEFAULT_TIMEOUT)
            try:
                # Step 1: Geocode the city.
                lat, lon, resolved_name, country = self._geocode(client, city)
                if lat is None:
                    return ToolResult(
                        status=ToolResultStatus.NOT_FOUND,
                        error=f"Could not find location '{city}'. Please try a different city name.",
                    )

                # Step 2: Fetch forecast.
                wind_unit = "kmh"
                precip_unit = "mm"

                params_dict = {
                    "latitude": lat,
                    "longitude": lon,
                    "current": "temperature_2m,relative_humidity_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m,wind_direction_10m",
                    "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                    "timezone": "auto",
                    "temperature_unit": temp_unit,
                    "wind_speed_unit": wind_unit,
                    "precipitation_unit": precip_unit,
                }

                data = _fetch_json(client, FORECAST_URL, params_dict)

                result = self._build_weather_result(data, resolved_name, country, units)
                _cache_set(cache_key, {"message": result.message, "data": result.data})
                return result
            finally:
                client.close()
        except httpx.TimeoutException:
            logger.warning("Weather request timed out.")
            return ToolResult(
                status=ToolResultStatus.TIMEOUT,
                error="Weather request timed out. Please try again later.",
            )
        except httpx.ConnectError as exc:
            logger.warning(f"Weather connection error: {exc}")
            return ToolResult(
                status=ToolResultStatus.UNAVAILABLE,
                error="Cannot reach the weather service. Check your internet connection.",
            )
        except httpx.HTTPStatusError as exc:
            logger.warning(f"Weather HTTP error: {exc.response.status_code}")
            return ToolResult(
                status=ToolResultStatus.UNAVAILABLE,
                error=f"Weather service returned HTTP {exc.response.status_code}.",
            )
        except ValueError as exc:
            logger.warning(f"Weather validation error: {exc}")
            return ToolResult(
                status=ToolResultStatus.INVALID_ARGUMENT,
                error=str(exc),
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("Weather lookup failed unexpectedly.")
            return ToolResult(
                status=ToolResultStatus.EXECUTION_ERROR,
                error=f"Weather lookup failed: {type(exc).__name__}: {exc}",
            )

    # ------------------------------------------------------------------
    # Geocoding
    # ------------------------------------------------------------------

    def _geocode(self, client, city: str):
        """Return (lat, lon, display_name, country) or (None, None, None, None)."""
        try:
            params_dict = {"name": city, "count": 1, "language": "en", "format": "json"}
            data = _fetch_json(client, GEOCODING_URL, params_dict)
        except (httpx.TimeoutException, httpx.ConnectError, httpx.HTTPStatusError):
            raise
        except Exception as exc:
            logger.warning(f"Geocoding failed for '{city}': {exc}")
            return None, None, None, None

        results = data.get("results", [])
        if not results:
            return None, None, None, None

        r = results[0]
        lat = r.get("latitude")
        lon = r.get("longitude")
        name = r.get("name", city)
        country = r.get("country", "")

        if lat is None or lon is None:
            return None, None, None, None

        return float(lat), float(lon), name, country

    # ------------------------------------------------------------------
    # Result building
    # ------------------------------------------------------------------

    def _build_weather_result(self, data: dict, name: str, country: str, units: str) -> ToolResult:
        current = data.get("current", {})
        daily = data.get("daily", {})

        current_temp = current.get("temperature_2m")
        feels_like = current.get("apparent_temperature")
        weather_code = current.get("weather_code")
        wind_speed = current.get("wind_speed_10m")
        wind_dir = current.get("wind_direction_10m")
        humidity = current.get("relative_humidity_2m")

        # Today's forecast.
        daily_max = None
        daily_min = None
        precip_prob = None
        if daily:
            temp_max_list = daily.get("temperature_2m_max", [])
            temp_min_list = daily.get("temperature_2m_min", [])
            precip_list = daily.get("precipitation_probability_max", [])
            if temp_max_list:
                daily_max = temp_max_list[0]
            if temp_min_list:
                daily_min = temp_min_list[0]
            if precip_list:
                precip_prob = precip_list[0]

        tz_name = data.get("timezone", "UTC")
        current_time = data.get("current", {}).get("time", "")

        unit_symbol = "°C" if units == "celsius" else "°F"
        wind_unit_label = "km/h"

        condition = self._weather_code_description(weather_code)

        lines = []
        location_str = f"{name}"
        if country:
            location_str += f", {country}"
        lines.append(f"Weather for {location_str} (provider: Open-Meteo):")
        lines.append("")

        if current_temp is not None:
            lines.append(f"Current: {condition}, {current_temp}{unit_symbol}")
            if feels_like is not None:
                lines.append(f"Feels like: {feels_like}{unit_symbol}")
        else:
            lines.append("Current conditions unavailable.")

        if daily_max is not None and daily_min is not None:
            lines.append(f"Today's high: {daily_max}{unit_symbol}, low: {daily_min}{unit_symbol}")
        elif daily_max is not None:
            lines.append(f"Today's high: {daily_max}{unit_symbol}")
        elif daily_min is not None:
            lines.append(f"Today's low: {daily_min}{unit_symbol}")

        if precip_prob is not None:
            lines.append(f"Precipitation chance today: {precip_prob}%")

        if wind_speed is not None:
            lines.append(f"Wind: {wind_speed} {wind_unit_label}")
            if wind_dir is not None:
                lines.append(f"Wind direction: {wind_dir}°")

        if humidity is not None:
            lines.append(f"Humidity: {humidity}%")

        if current_time:
            lines.append(f"Observation time: {current_time} ({tz_name})")

        lines.append("")
        lines.append("Source: Open-Meteo (https://open-meteo.com)")

        message = "\n".join(lines)

        return ToolResult(
            status=ToolResultStatus.SUCCESS,
            message=message,
            data={
                "location": location_str,
                "current_temperature": current_temp,
                "current_temperature_unit": units,
                "feels_like": feels_like,
                "condition": condition,
                "today_high": daily_max,
                "today_low": daily_min,
                "precipitation_probability": precip_prob,
                "wind_speed": wind_speed,
                "wind_direction": wind_dir,
                "humidity": humidity,
                "timezone": tz_name,
                "observation_time": current_time,
                "units": units,
                "source": "Open-Meteo",
                "source_url": "https://open-meteo.com",
                "cached": False,
            },
        )

    # ------------------------------------------------------------------
    # Weather code mapping (WMO codes)
    # ------------------------------------------------------------------

    @staticmethod
    def _weather_code_description(code) -> str:
        """Convert a WMO weather code to a human-readable description."""
        if code is None:
            return "unknown"

        codes = {
            0: "Clear sky",
            1: "Mainly clear",
            2: "Partly cloudy",
            3: "Overcast",
            45: "Fog",
            48: "Depositing rime fog",
            51: "Light drizzle",
            53: "Moderate drizzle",
            55: "Dense drizzle",
            56: "Light freezing drizzle",
            57: "Dense freezing drizzle",
            61: "Slight rain",
            63: "Moderate rain",
            65: "Heavy rain",
            66: "Light freezing rain",
            67: "Heavy freezing rain",
            71: "Slight snow fall",
            73: "Moderate snow fall",
            75: "Heavy snow fall",
            77: "Snow grains",
            80: "Slight rain showers",
            81: "Moderate rain showers",
            82: "Violent rain showers",
            85: "Slight snow showers",
            86: "Heavy snow showers",
            95: "Thunderstorm",
            96: "Thunderstorm with slight hail",
            99: "Thunderstorm with heavy hail",
        }
        return codes.get(int(code), f"weather code {code}")

    # ------------------------------------------------------------------
    # Default location
    # ------------------------------------------------------------------

    def _get_default_location(self) -> str:
        """Read the configured default weather location from config."""
        from core.config import config
        return str(config.get("weather.default_location", "") or "").strip()