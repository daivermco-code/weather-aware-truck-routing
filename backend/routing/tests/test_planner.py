import json
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase

from routing.planner import hour_indices, plan_trip
from routing.routes import Route
from routing.weather import Forecast

DEPARTURE = datetime(2026, 12, 18, 14, 20, tzinfo=UTC)


def straight_route(lon, hours, name):
    """A route due north from lat 30 to 32 that takes `hours`."""
    coords = [(30.0, lon), (31.0, lon), (32.0, lon)]
    seconds = [0, hours * 1800, hours * 3600]
    return Route(coords, seconds, 138.2, hours * 3600, name, "test")


def fake_forecasts(windy_lon=None, windy_from_hour=0, rain_at_hour=None):
    def get(points, start, hours):
        result = {}
        for lat, lon in points:
            wind = [10.0] * hours
            rain = [0.0] * hours
            if windy_lon is not None and abs(lon - windy_lon) < 0.3:
                wind = [10.0] * windy_from_hour + [40.0] * (hours - windy_from_hour)
            if rain_at_hour is not None:
                rain[rain_at_hour] = 0.3
            result[(lat, lon)] = Forecast(wind, [w + 5 for w in wind], rain, [0.0] * hours)
        return result

    return get


class PlannerTests(SimpleTestCase):
    def plan(self, routes, forecasts, load_lb=20_000, departure=DEPARTURE, interval_mi=25):
        with (
            patch("routing.planner.find_routes", return_value=routes),
            patch("routing.planner.get_forecasts", side_effect=forecasts),
        ):
            return plan_trip((30, -97), (32, -97), departure, load_lb, interval_mi)

    def test_calm_weather_picks_the_fastest_route(self):
        routes = [straight_route(-97.0, 3, "fast"), straight_route(-99.0, 4, "slow")]
        result = self.plan(routes, fake_forecasts())
        self.assertEqual(result["recommended"], "A")
        self.assertEqual(result["why"], "Same risk as B but 60 min faster")

    def test_wind_on_the_fast_route_moves_the_recommendation(self):
        routes = [straight_route(-97.0, 3, "fast"), straight_route(-99.0, 4, "slow")]
        result = self.plan(routes, fake_forecasts(windy_lon=-97.0), load_lb=42_000)
        self.assertEqual(result["recommended"], "B")
        self.assertEqual(result["why"], "Fewer Severe miles than A (0 vs 138)")
        fast = result["routes"][0]
        self.assertTrue(all(s["level"] == "Severe" for s in fast["samples"]))
        self.assertEqual(fast["samples"][0]["cause"], "wind")

    def test_weather_is_read_at_the_trucks_eta(self):
        # Wind arrives at 16:00. The truck leaves at 14:20 and needs 3 h, so
        # points it reaches from 15:30 on read the 16:00 value or later.
        routes = [straight_route(-97.0, 3, "fast")]
        result = self.plan(routes, fake_forecasts(windy_lon=-97.0, windy_from_hour=2), load_lb=0)
        samples = result["routes"][0]["samples"]
        levels = set()
        for s in samples:
            hours_after_start = (s["eta"] - DEPARTURE.replace(minute=0).timestamp()) / 3600
            expected = "High" if hours_after_start >= 1.5 else "Low"
            self.assertEqual(s["level"], expected, s)
            levels.add(s["level"])
        self.assertEqual(levels, {"Low", "High"})

    def test_departure_on_the_hour_reads_the_rain_of_the_coming_hour(self):
        # Index 1 holds the rain that falls from 14:00 to 15:00.
        routes = [straight_route(-97.0, 3, "fast")]
        departure = DEPARTURE.replace(minute=0)
        result = self.plan(routes, fake_forecasts(rain_at_hour=1), load_lb=0, departure=departure, interval_mi=10)
        first = result["routes"][0]["samples"][0]
        self.assertEqual(first["eta"], departure.timestamp())
        self.assertEqual((first["level"], first["cause"]), ("High", "rain"))
        self.assertEqual(result["heatmap"]["rain"][0][0], 0.3)

    def test_reason_is_given_against_each_other_route(self):
        # B is calm but slow, C is calm and slower still, A is fast but windy.
        routes = [straight_route(-97.0, 3, "fast"), straight_route(-99.0, 4, "slow"), straight_route(-101.0, 5, "")]
        result = self.plan(routes, fake_forecasts(windy_lon=-97.0), load_lb=0)
        self.assertEqual(result["recommended"], "B")
        self.assertEqual(result["why"], "Fewer High miles than A (0 vs 138); same risk as C but 60 min faster")

    def test_heatmap_has_49_hours_per_cell(self):
        result = self.plan([straight_route(-97.0, 3, "fast")], fake_forecasts())
        heat = result["heatmap"]
        self.assertEqual(heat["hours"], 49)
        self.assertEqual(len(heat["cells"]), len(heat["risk"]))
        self.assertTrue(all(len(row) == 49 for row in heat["risk"]))
        json.dumps(result)

    def test_weather_calls_stay_under_the_cap_on_a_long_trip(self):
        # Three 1,500 mile routes side by side.
        routes = [
            Route([(25.0, lon), (47.0, lon)], [0, 30 * 3600], 1520, 30 * 3600, "long", "test")
            for lon in (-100.0, -98.0, -96.0)
        ]
        calls = []

        def counting(points, start, hours):
            calls.append(len(points))
            return fake_forecasts()(points, start, hours)

        result = self.plan(routes, counting, interval_mi=10)
        self.assertEqual(len(calls), 1)
        self.assertLessEqual(calls[0], 400)
        self.assertLessEqual(len(result["heatmap"]["cells"]), 180)


class HourIndexTests(SimpleTestCase):
    def test_wind_uses_the_nearest_hour_and_precipitation_the_hour_in_progress(self):
        cases = {0: (0, 1), 1200: (0, 1), 1800: (1, 1), 3000: (1, 1), 3600: (1, 2), 5400: (2, 2)}
        for seconds, expected in cases.items():
            self.assertEqual(hour_indices(1_000_000 + seconds, 1_000_000), expected, seconds)


class PlanViewTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def post(self, **overrides):
        body = {
            "origin_lat": 30,
            "origin_lon": -97,
            "destination_lat": 32,
            "destination_lon": -97,
            "departure": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
            "load_lb": 30_000,
            "interval_mi": 25,
        }
        body.update(overrides)
        return self.client.post("/api/plan", json.dumps(body), content_type="application/json")

    def test_rejects_an_interval_outside_the_choices(self):
        resp = self.post(interval_mi=15)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("interval_mi", resp.json()["fields"])

    def test_rejects_departure_in_the_past(self):
        resp = self.post(departure="2020-01-01T00:00:00Z")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("departure", resp.json()["fields"])

    def test_valid_request_returns_routes(self):
        routes = [straight_route(-97.0, 3, "fast")]
        with (
            patch("routing.planner.find_routes", return_value=routes),
            patch("routing.planner.get_forecasts", side_effect=fake_forecasts()),
        ):
            resp = self.post()
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["routes"][0]["id"], "A")
