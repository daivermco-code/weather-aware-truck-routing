"""Behaviour when the third-party APIs fail or answer something unexpected."""

import json
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock, patch

import requests
from django.core.cache import cache
from django.test import SimpleTestCase

from routing.routes import RoutingError, find_routes, valhalla_routes
from routing.weather import WeatherError, get_forecasts


def response(status=200, body=None, text=None):
    resp = Mock(status_code=status, text=text if text is not None else json.dumps(body))
    if body is None:
        resp.json.side_effect = ValueError("not JSON")
    else:
        resp.json.return_value = body
    resp.raise_for_status.side_effect = requests.HTTPError() if status >= 400 else None
    return resp


PHOTON_BODY = {
    "features": [
        {
            "properties": {"name": "Dallas", "state": "Texas", "countrycode": "US", "type": "city"},
            "geometry": {"coordinates": [-96.8, 32.78]},
        },
        {
            "properties": {"name": "Dallas", "state": "Texas", "countrycode": "US", "type": "county"},
            "geometry": {"coordinates": [-96.78, 32.76]},
        },
        {
            "properties": {"name": "Dallas", "state": "Texas", "countrycode": "US", "type": "city"},
            "geometry": {"coordinates": [-96.9, 32.7]},
        },
    ]
}


class GeocodeViewTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    @patch("routing.views.requests.get")
    def test_labels_counties_and_drops_duplicates(self, get):
        get.return_value = response(body=PHOTON_BODY)
        results = self.client.get("/api/geocode", {"q": "dallas"}).json()["results"]
        self.assertEqual([r["label"] for r in results], ["Dallas, Texas, US", "Dallas County, Texas, US"])

    @patch("routing.views.requests.get")
    def test_short_query_does_not_call_the_api(self, get):
        self.assertEqual(self.client.get("/api/geocode", {"q": "da"}).json(), {"results": []})
        get.assert_not_called()

    @patch("routing.views.requests.get")
    def test_service_down_returns_502(self, get):
        get.side_effect = requests.ConnectionError()
        resp = self.client.get("/api/geocode", {"q": "dallas"})
        self.assertEqual(resp.status_code, 502)
        self.assertIn("error", resp.json())

    @patch("routing.views.requests.get")
    def test_non_json_answer_returns_502(self, get):
        get.return_value = response(body=None, text="<html>")
        self.assertEqual(self.client.get("/api/geocode", {"q": "dallas"}).status_code, 502)


class PlanViewErrorTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    @patch("routing.views.PLANS_PER_MINUTE", 2)
    def test_too_many_plans_from_one_ip_get_a_429(self):
        codes = [self.client.post("/api/plan", "{}", content_type="application/json").status_code for _ in range(3)]
        self.assertEqual(codes, [400, 400, 429])

    def test_invalid_utf8_body_is_a_400(self):
        resp = self.client.post("/api/plan", b"\xff\xfe", content_type="application/json")
        self.assertEqual(resp.status_code, 400)

    def test_json_that_is_not_an_object_is_a_400(self):
        resp = self.client.post("/api/plan", "[1, 2]", content_type="application/json")
        self.assertEqual(resp.status_code, 400)

    @patch("routing.planner.find_routes", side_effect=RoutingError("No route found between these places."))
    def test_routing_error_is_a_502_with_its_message(self, _):
        body = {
            "origin_lat": 30,
            "origin_lon": -97,
            "destination_lat": 32,
            "destination_lon": -97,
            "departure": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
            "load_lb": 1000,
            "interval_mi": 10,
        }
        resp = self.client.post("/api/plan", json.dumps(body), content_type="application/json")
        self.assertEqual(resp.status_code, 502)
        self.assertEqual(resp.json()["error"], "No route found between these places.")


def osrm_body():
    return {
        "code": "Ok",
        "routes": [
            {
                "geometry": {"coordinates": [[-97.0, 30.0], [-97.0, 31.0]]},
                "legs": [{"annotation": {"duration": [3600]}, "summary": "I 35"}],
                "distance": 111_000,
                "duration": 3600,
            }
        ],
    }


class RoutesTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    @patch("routing.routes.requests.request")
    def test_non_json_answer_raises_routing_error(self, request):
        request.return_value = response(body=None, text="<html>")
        with self.assertRaises(RoutingError):
            valhalla_routes((30, -97), (31, -97))

    @patch("routing.routes.requests.request")
    def test_valhalla_error_falls_back_to_osrm(self, request):
        too_long = response(status=400, body={"error": "Path distance exceeds the max distance limit"})
        request.side_effect = lambda method, url, **kw: too_long if "valhalla" in url else response(body=osrm_body())
        routes = find_routes((30, -97), (31, -97))
        self.assertTrue(routes)
        self.assertTrue(all(r.source == "osrm" for r in routes))
        self.assertEqual(routes[0].name, "I 35")


class WeatherTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    @patch("routing.weather.requests.get")
    def test_rate_limit_has_a_clear_message(self, get):
        get.return_value = response(status=429, body={"reason": "Too many requests"})
        with self.assertRaisesMessage(WeatherError, "rate limiting"):
            get_forecasts([(30.0, -97.0)], 1_800_000_000, 49)

    @patch("routing.weather.requests.get")
    def test_non_json_answer_raises_weather_error(self, get):
        get.return_value = response(body=None, text="oops")
        with self.assertRaises(WeatherError):
            get_forecasts([(30.0, -97.0)], 1_800_000_000, 49)

    @patch("routing.weather.requests.get")
    def test_wrong_time_range_raises_weather_error(self, get):
        hourly = {k: [0.0] for k in ("wind_speed_10m", "wind_gusts_10m", "rain", "showers", "snowfall")}
        get.return_value = response(body={"hourly": {"time": [123], **hourly}})
        with self.assertRaises(WeatherError):
            get_forecasts([(30.0, -97.0)], 1_800_000_000, 49)

    @patch("routing.weather.requests.get")
    def test_rain_adds_showers_and_results_are_cached(self, get):
        start, hours = 1_800_000_000, 2
        body = {
            "hourly": {
                "time": [start, start + 3600],
                "wind_speed_10m": [10.0, None],
                "wind_gusts_10m": [15.0, 20.0],
                "rain": [0.1, 0.0],
                "showers": [0.05, None],
                "snowfall": [0.0, 0.2],
            }
        }
        get.return_value = response(body=body)
        first = get_forecasts([(30.0, -97.0)], start, hours)[(30.0, -97.0)]
        self.assertAlmostEqual(first.rain_in[0], 0.15)
        self.assertEqual(first.wind_mph, [10.0, 0.0])
        get_forecasts([(30.0, -97.0)], start, hours)
        get.assert_called_once()
