"""test_weather_tool.py — Tests for WeatherTool with mocked HTTP responses.

No network access required.
"""

import sys
import os
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

import httpx

from tools.weather_tool import (
    WeatherTool,
    _cache_get,
    _cache_set,
    _fetch_json,
    _WEATHER_CACHE,
    VALID_UNITS,
    GEOCODING_URL,
    FORECAST_URL,
)
from core.tools import ToolResultStatus

# ---------------------------------------------------------------------------
# Sample responses
# ---------------------------------------------------------------------------

GEOCODING_RESPONSE = {
    "results": [
        {"latitude": 9.9312, "longitude": 76.2673, "name": "Kochi", "country": "India"}
    ]
}

FORECAST_RESPONSE = {
    "timezone": "Asia/Kolkata",
    "current": {
        "time": "2024-01-01T12:00",
        "temperature_2m": 30.5,
        "relative_humidity_2m": 65,
        "apparent_temperature": 32.0,
        "weather_code": 2,
        "wind_speed_10m": 15.0,
        "wind_direction_10m": 180,
    },
    "daily": {
        "temperature_2m_max": [32.0],
        "temperature_2m_min": [24.0],
        "precipitation_probability_max": [10],
    },
}

GEOCODING_EMPTY = {"results": []}
GEOCODING_MALFORMED = {}
GEOCODING_NO_COORDS = {"results": [{"name": "Kochi"}]}

FORECAST_MINIMAL = {
    "timezone": "UTC",
    "current": {
        "temperature_2m": 20.0,
        "weather_code": 0,
    },
    "daily": {},
}

FORECAST_NO_CURRENT = {
    "timezone": "UTC",
    "current": {},
    "daily": {},
}


def _make_mock_response(json_data):
    resp = MagicMock()
    resp.json.return_value = json_data
    resp.raise_for_status = MagicMock()
    resp.iter_bytes.return_value = [b"{}"]
    return resp


class TestWeatherTool(unittest.TestCase):
    def setUp(self):
        self.tool = WeatherTool()
        _WEATHER_CACHE.clear()

    # -- basic metadata ------------------------------------------------------

    def test_tool_name(self):
        self.assertEqual(self.tool.name, "get_weather")

    def test_tool_parameters(self):
        params = {p.name: p for p in self.tool.parameters}
        self.assertIn("city", params)
        self.assertFalse(params["city"].required)
        self.assertIn("units", params)
        self.assertFalse(params["units"].required)

    def test_safety_level(self):
        from core.tools import SafetyLevel
        self.assertEqual(self.tool.safety_level, SafetyLevel.READ_ONLY)

    # -- validation ----------------------------------------------------------

    def test_no_city_no_default(self):
        result = self.tool.execute()
        self.assertEqual(result.status, ToolResultStatus.INVALID_ARGUMENT)
        self.assertIn("No city specified", result.error)

    def test_empty_city_no_default(self):
        result = self.tool.execute(city="   ")
        self.assertEqual(result.status, ToolResultStatus.INVALID_ARGUMENT)

    def test_unsupported_units_defaults_to_celsius(self):
        with patch.object(self.tool, "_get_default_location", return_value="Kochi"):
            with patch("tools.weather_tool.create_http_client") as mock_factory:
                with patch("tools.weather_tool.fetch_bounded") as mock_fetch:
                    with patch("tools.weather_tool.validate_url", side_effect=lambda u: u):
                        geo_resp = _make_mock_response(GEOCODING_RESPONSE)
                        fc_resp = _make_mock_response(FORECAST_RESPONSE)
                        mock_fetch.side_effect = [geo_resp, fc_resp]
                        mock_client = MagicMock()
                        mock_factory.return_value = mock_client

                        result = self.tool.execute(units="kelvin")
                        self.assertEqual(result.status, ToolResultStatus.SUCCESS)
    # -- geocoding -----------------------------------------------------------

    @patch("tools.weather_tool.create_http_client")
    @patch("tools.weather_tool.fetch_bounded")
    @patch("tools.weather_tool.validate_url", side_effect=lambda u: u)
    def test_valid_city_lookup(self, mock_validate, mock_fetch, mock_factory):
        geo_resp = _make_mock_response(GEOCODING_RESPONSE)
        fc_resp = _make_mock_response(FORECAST_RESPONSE)
        mock_fetch.side_effect = [geo_resp, fc_resp]
        mock_client = MagicMock()
        mock_factory.return_value = mock_client

        result = self.tool.execute(city="Kochi")
        self.assertEqual(result.status, ToolResultStatus.SUCCESS)
        self.assertIn("Kochi", result.message)
        self.assertIn("India", result.message)

    @patch("tools.weather_tool.create_http_client")
    @patch("tools.weather_tool.fetch_bounded")
    @patch("tools.weather_tool.validate_url", side_effect=lambda u: u)
    def test_no_geocoding_results(self, mock_validate, mock_fetch, mock_factory):
        geo_resp = _make_mock_response(GEOCODING_EMPTY)
        mock_fetch.return_value = geo_resp
        mock_client = MagicMock()
        mock_factory.return_value = mock_client

        result = self.tool.execute(city="NonexistentCity12345")
        self.assertEqual(result.status, ToolResultStatus.NOT_FOUND)
        self.assertIn("Could not find location", result.error)

    @patch("tools.weather_tool.create_http_client")
    @patch("tools.weather_tool.fetch_bounded")
    @patch("tools.weather_tool.validate_url", side_effect=lambda u: u)
    def test_malformed_geocoding_response(self, mock_validate, mock_fetch, mock_factory):
        geo_resp = _make_mock_response(GEOCODING_MALFORMED)
        mock_fetch.return_value = geo_resp
        mock_client = MagicMock()
        mock_factory.return_value = mock_client

        result = self.tool.execute(city="Kochi")
        self.assertEqual(result.status, ToolResultStatus.NOT_FOUND)

    @patch("tools.weather_tool.create_http_client")
    @patch("tools.weather_tool.fetch_bounded")
    @patch("tools.weather_tool.validate_url", side_effect=lambda u: u)
    def test_geocoding_no_coords(self, mock_validate, mock_fetch, mock_factory):
        geo_resp = _make_mock_response(GEOCODING_NO_COORDS)
        mock_fetch.return_value = geo_resp
        mock_client = MagicMock()
        mock_factory.return_value = mock_client

        result = self.tool.execute(city="Kochi")
        self.assertEqual(result.status, ToolResultStatus.NOT_FOUND)

    @patch("tools.weather_tool.create_http_client")
    @patch("tools.weather_tool.fetch_bounded")
    @patch("tools.weather_tool.validate_url", side_effect=lambda u: u)
    def test_geocoding_timeout(self, mock_validate, mock_fetch, mock_factory):
        mock_fetch.side_effect = httpx.TimeoutException("timed out")
        mock_client = MagicMock()
        mock_factory.return_value = mock_client

        result = self.tool.execute(city="Kochi")
        self.assertEqual(result.status, ToolResultStatus.TIMEOUT)

    @patch("tools.weather_tool.create_http_client")
    @patch("tools.weather_tool.fetch_bounded")
    @patch("tools.weather_tool.validate_url", side_effect=lambda u: u)
    def test_geocoding_connection_error(self, mock_validate, mock_fetch, mock_factory):
        mock_fetch.side_effect = httpx.ConnectError("connection refused")
        mock_client = MagicMock()
        mock_factory.return_value = mock_client

        result = self.tool.execute(city="Kochi")
        self.assertEqual(result.status, ToolResultStatus.UNAVAILABLE)

    @patch("tools.weather_tool.create_http_client")
    @patch("tools.weather_tool.fetch_bounded")
    @patch("tools.weather_tool.validate_url", side_effect=lambda u: u)
    def test_geocoding_http_error(self, mock_validate, mock_fetch, mock_factory):
        mock_resp = MagicMock()
        mock_resp.raise_for_status.side_effect = httpx.HTTPStatusError(
            "404", request=MagicMock(), response=MagicMock(status_code=404)
        )
        mock_fetch.side_effect = mock_resp.raise_for_status.side_effect
        mock_client = MagicMock()
        mock_factory.return_value = mock_client

        result = self.tool.execute(city="Kochi")
        self.assertEqual(result.status, ToolResultStatus.UNAVAILABLE)

    # -- forecast parsing ----------------------------------------------------

    @patch("tools.weather_tool.create_http_client")
    @patch("tools.weather_tool.fetch_bounded")
    @patch("tools.weather_tool.validate_url", side_effect=lambda u: u)
    def test_successful_forecast(self, mock_validate, mock_fetch, mock_factory):
        geo_resp = _make_mock_response(GEOCODING_RESPONSE)
        fc_resp = _make_mock_response(FORECAST_RESPONSE)
        mock_fetch.side_effect = [geo_resp, fc_resp]
        mock_client = MagicMock()
        mock_factory.return_value = mock_client

        result = self.tool.execute(city="Kochi")
        self.assertEqual(result.status, ToolResultStatus.SUCCESS)
        self.assertIn("30.5", result.message)
        self.assertIn("Kochi", result.message)
        self.assertEqual(result.data["current_temperature"], 30.5)
        self.assertEqual(result.data["feels_like"], 32.0)
        self.assertEqual(result.data["condition"], "Partly cloudy")
        self.assertEqual(result.data["today_high"], 32.0)
        self.assertEqual(result.data["today_low"], 24.0)
        self.assertEqual(result.data["precipitation_probability"], 10)
        self.assertEqual(result.data["wind_speed"], 15.0)
        self.assertEqual(result.data["wind_direction"], 180)
        self.assertEqual(result.data["humidity"], 65)
        self.assertEqual(result.data["timezone"], "Asia/Kolkata")
        self.assertEqual(result.data["units"], "celsius")

    @patch("tools.weather_tool.create_http_client")
    @patch("tools.weather_tool.fetch_bounded")
    @patch("tools.weather_tool.validate_url", side_effect=lambda u: u)
    def test_forecast_minimal(self, mock_validate, mock_fetch, mock_factory):
        geo_resp = _make_mock_response(GEOCODING_RESPONSE)
        fc_resp = _make_mock_response(FORECAST_MINIMAL)
        mock_fetch.side_effect = [geo_resp, fc_resp]
        mock_client = MagicMock()
        mock_factory.return_value = mock_client

        result = self.tool.execute(city="Kochi")
        self.assertEqual(result.status, ToolResultStatus.SUCCESS)
        self.assertIn("20.0", result.message)
        self.assertEqual(result.data["current_temperature"], 20.0)
        self.assertEqual(result.data["condition"], "Clear sky")

    @patch("tools.weather_tool.create_http_client")
    @patch("tools.weather_tool.fetch_bounded")
    @patch("tools.weather_tool.validate_url", side_effect=lambda u: u)
    def test_forecast_no_current(self, mock_validate, mock_fetch, mock_factory):
        geo_resp = _make_mock_response(GEOCODING_RESPONSE)
        fc_resp = _make_mock_response(FORECAST_NO_CURRENT)
        mock_fetch.side_effect = [geo_resp, fc_resp]
        mock_client = MagicMock()
        mock_factory.return_value = mock_client

        result = self.tool.execute(city="Kochi")
        self.assertEqual(result.status, ToolResultStatus.SUCCESS)
        self.assertIn("Current conditions unavailable", result.message)

    @patch("tools.weather_tool.create_http_client")
    @patch("tools.weather_tool.fetch_bounded")
    @patch("tools.weather_tool.validate_url", side_effect=lambda u: u)
    def test_forecast_empty_daily(self, mock_validate, mock_fetch, mock_factory):
        geo_resp = _make_mock_response(GEOCODING_RESPONSE)
        fc_resp = _make_mock_response(FORECAST_MINIMAL)
        mock_fetch.side_effect = [geo_resp, fc_resp]
        mock_client = MagicMock()
        mock_factory.return_value = mock_client

        result = self.tool.execute(city="Kochi")
        self.assertEqual(result.status, ToolResultStatus.SUCCESS)
        self.assertNotIn("Today's high", result.message)

    # -- units ---------------------------------------------------------------

    @patch("tools.weather_tool.create_http_client")
    @patch("tools.weather_tool.fetch_bounded")
    @patch("tools.weather_tool.validate_url", side_effect=lambda u: u)
    def test_fahrenheit_units(self, mock_validate, mock_fetch, mock_factory):
        geo_resp = _make_mock_response(GEOCODING_RESPONSE)
        fc_resp = _make_mock_response(FORECAST_RESPONSE)
        mock_fetch.side_effect = [geo_resp, fc_resp]
        mock_client = MagicMock()
        mock_factory.return_value = mock_client

        result = self.tool.execute(city="Kochi", units="fahrenheit")
        self.assertEqual(result.status, ToolResultStatus.SUCCESS)
        self.assertEqual(result.data["units"], "fahrenheit")
        self.assertIn("°F", result.message)

    # -- error handling on forecast ------------------------------------------

    @patch("tools.weather_tool.create_http_client")
    @patch("tools.weather_tool.fetch_bounded")
    @patch("tools.weather_tool.validate_url", side_effect=lambda u: u)
    def test_forecast_timeout(self, mock_validate, mock_fetch, mock_factory):
        geo_resp = _make_mock_response(GEOCODING_RESPONSE)
        mock_fetch.side_effect = [geo_resp, httpx.TimeoutException("timed out")]
        mock_client = MagicMock()
        mock_factory.return_value = mock_client

        result = self.tool.execute(city="Kochi")
        self.assertEqual(result.status, ToolResultStatus.TIMEOUT)

    @patch("tools.weather_tool.create_http_client")
    @patch("tools.weather_tool.fetch_bounded")
    @patch("tools.weather_tool.validate_url", side_effect=lambda u: u)
    def test_forecast_connection_error(self, mock_validate, mock_fetch, mock_factory):
        geo_resp = _make_mock_response(GEOCODING_RESPONSE)
        mock_fetch.side_effect = [geo_resp, httpx.ConnectError("connection refused")]
        mock_client = MagicMock()
        mock_factory.return_value = mock_client

        result = self.tool.execute(city="Kochi")
        self.assertEqual(result.status, ToolResultStatus.UNAVAILABLE)

    @patch("tools.weather_tool.create_http_client")
    @patch("tools.weather_tool.fetch_bounded")
    @patch("tools.weather_tool.validate_url", side_effect=lambda u: u)
    def test_forecast_http_error(self, mock_validate, mock_fetch, mock_factory):
        geo_resp = _make_mock_response(GEOCODING_RESPONSE)
        http_error = httpx.HTTPStatusError(
            "500", request=MagicMock(), response=MagicMock(status_code=500)
        )
        mock_fetch.side_effect = [geo_resp, http_error]
        mock_client = MagicMock()
        mock_factory.return_value = mock_client

        result = self.tool.execute(city="Kochi")
        self.assertEqual(result.status, ToolResultStatus.UNAVAILABLE)

    # -- cache ---------------------------------------------------------------

    @patch("tools.weather_tool.create_http_client")
    @patch("tools.weather_tool.fetch_bounded")
    @patch("tools.weather_tool.validate_url", side_effect=lambda u: u)
    def test_cache_hit(self, mock_validate, mock_fetch, mock_factory):
        geo_resp = _make_mock_response(GEOCODING_RESPONSE)
        fc_resp = _make_mock_response(FORECAST_RESPONSE)

        call_count = {"n": 0}

        def fetch_side_effect(client, url):
            call_count["n"] += 1
            if call_count["n"] == 1:
                return geo_resp
            if call_count["n"] == 2:
                return fc_resp
            return geo_resp

        mock_fetch.side_effect = fetch_side_effect
        mock_client = MagicMock()
        mock_factory.return_value = mock_client

        result1 = self.tool.execute(city="Kochi")
        self.assertEqual(result1.status, ToolResultStatus.SUCCESS)
        self.assertFalse(result1.data.get("cached", False))

        call_count_before = mock_fetch.call_count
        result2 = self.tool.execute(city="Kochi")
        self.assertEqual(result2.status, ToolResultStatus.SUCCESS)
        self.assertTrue(result2.data.get("cached", False))

    # -- weather code mapping ------------------------------------------------

    def test_weather_code_description_known(self):
        self.assertEqual(self.tool._weather_code_description(0), "Clear sky")
        self.assertEqual(self.tool._weather_code_description(2), "Partly cloudy")
        self.assertEqual(self.tool._weather_code_description(95), "Thunderstorm")

    def test_weather_code_description_none(self):
        self.assertEqual(self.tool._weather_code_description(None), "unknown")

    def test_weather_code_description_unknown(self):
        self.assertEqual(self.tool._weather_code_description(999), "weather code 999")

    # -- default location ----------------------------------------------------

    def test_get_default_location_empty(self):
        with patch("core.config.config") as mock_config:
            mock_config.get.return_value = ""
            loc = self.tool._get_default_location()
            self.assertEqual(loc, "")

    # -- _fetch_json directly ------------------------------------------------

    @patch("tools.weather_tool.fetch_bounded")
    @patch("tools.weather_tool.validate_url", side_effect=lambda u: u)
    def test_fetch_json_calls_validate_and_fetch(self, mock_validate, mock_fetch):
        resp = _make_mock_response({"key": "value"})
        mock_fetch.return_value = resp
        client = MagicMock()
        result = _fetch_json(client, GEOCODING_URL, {"name": "test"})
        self.assertEqual(result, {"key": "value"})
        mock_validate.assert_called_once()
        mock_fetch.assert_called_once()

    # -- _geocode directly ---------------------------------------------------

    @patch("tools.weather_tool._fetch_json")
    def test_geocode_valid(self, mock_fetch_json):
        mock_fetch_json.return_value = GEOCODING_RESPONSE
        client = MagicMock()
        lat, lon, name, country = self.tool._geocode(client, "Kochi")
        self.assertAlmostEqual(lat, 9.9312)
        self.assertAlmostEqual(lon, 76.2673)
        self.assertEqual(name, "Kochi")
        self.assertEqual(country, "India")

    @patch("tools.weather_tool._fetch_json")
    def test_geocode_empty_results(self, mock_fetch_json):
        mock_fetch_json.return_value = GEOCODING_EMPTY
        client = MagicMock()
        lat, lon, name, country = self.tool._geocode(client, "Kochi")
        self.assertIsNone(lat)

    @patch("tools.weather_tool._fetch_json")
    def test_geocode_malformed(self, mock_fetch_json):
        mock_fetch_json.return_value = GEOCODING_MALFORMED
        client = MagicMock()
        lat, lon, name, country = self.tool._geocode(client, "Kochi")
        self.assertIsNone(lat)

    @patch("tools.weather_tool._fetch_json")
    def test_geocode_no_coords(self, mock_fetch_json):
        mock_fetch_json.return_value = GEOCODING_NO_COORDS
        client = MagicMock()
        lat, lon, name, country = self.tool._geocode(client, "Kochi")
        self.assertIsNone(lat)

    @patch("tools.weather_tool._fetch_json")
    def test_geocode_exception_returns_none(self, mock_fetch_json):
        mock_fetch_json.side_effect = ValueError("bad data")
        client = MagicMock()
        lat, lon, name, country = self.tool._geocode(client, "Kochi")
        self.assertIsNone(lat)

    @patch("tools.weather_tool._fetch_json")
    def test_geocode_timeout_propagates(self, mock_fetch_json):
        mock_fetch_json.side_effect = httpx.TimeoutException("timed out")
        client = MagicMock()
        with self.assertRaises(httpx.TimeoutException):
            self.tool._geocode(client, "Kochi")

    # -- _build_weather_result directly --------------------------------------

    def test_build_weather_result_success(self):
        result = self.tool._build_weather_result(FORECAST_RESPONSE, "Kochi", "India", "celsius")
        self.assertEqual(result.status, ToolResultStatus.SUCCESS)
        self.assertIn("Kochi, India", result.message)
        self.assertEqual(result.data["current_temperature"], 30.5)

    def test_build_weather_result_minimal(self):
        result = self.tool._build_weather_result(FORECAST_MINIMAL, "TestCity", "", "fahrenheit")
        self.assertEqual(result.status, ToolResultStatus.SUCCESS)
        self.assertIn("TestCity", result.message)
        self.assertIn("°F", result.message)

    # -- connection error at client creation ----------------------------------

    @patch("tools.weather_tool.create_http_client")
    def test_client_creation_connection_error(self, mock_factory):
        mock_factory.side_effect = httpx.ConnectError("refused")
        result = self.tool.execute(city="Kochi")
        self.assertEqual(result.status, ToolResultStatus.UNAVAILABLE)

if __name__ == "__main__":
    unittest.main()
