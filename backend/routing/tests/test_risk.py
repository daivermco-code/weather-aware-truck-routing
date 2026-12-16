from django.test import SimpleTestCase

from routing.risk import (
    Level,
    loaded_wind_level,
    point_risk,
    rain_level,
    recommend,
    score_route,
    snow_level,
    wind_level,
)

L, M, H, S, NT = Level.LOW, Level.MODERATE, Level.HIGH, Level.SEVERE, Level.NO_TRAVEL


class WindTableTests(SimpleTestCase):
    def test_band_edges(self):
        cases = [
            (0, L),
            (24.9, L),
            (25, M),
            (34.9, M),
            (35, H),
            (44.9, H),
            (45, S),
            (54.9, S),
            (55, NT),
            (80, NT),
        ]
        for mph, expected in cases:
            with self.subTest(mph=mph):
                self.assertEqual(wind_level(mph), expected)


class RainTableTests(SimpleTestCase):
    def test_band_edges(self):
        cases = [
            (0, L),
            (0.09, L),
            (0.10, M),
            (0.24, M),
            (0.25, H),
            (0.49, H),
            (0.50, S),
            (1.00, S),
            (1.01, NT),
        ]
        for rate, expected in cases:
            with self.subTest(rate=rate):
                self.assertEqual(rain_level(rate), expected)


class SnowTableTests(SimpleTestCase):
    def test_band_edges(self):
        cases = [
            (0, L),
            (0.49, L),
            (0.5, M),
            (0.99, M),
            (1.0, H),
            (1.99, H),
            (2.0, S),
            (3.0, S),
            (3.01, NT),
        ]
        for rate, expected in cases:
            with self.subTest(rate=rate):
                self.assertEqual(snow_level(rate), expected)


class LoadRuleTests(SimpleTestCase):
    def test_55_mph_is_no_travel_for_any_load(self):
        for load in (0, 10_000, 30_000, 80_000):
            with self.subTest(load=load):
                self.assertEqual(loaded_wind_level(55, load), NT)

    def test_45_to_54_mph_over_30k_lb_is_no_travel(self):
        self.assertEqual(loaded_wind_level(45, 30_001), NT)
        self.assertEqual(loaded_wind_level(54.9, 45_000), NT)

    def test_45_to_54_mph_at_or_under_30k_lb_stays_severe(self):
        self.assertEqual(loaded_wind_level(45, 30_000), S)
        self.assertEqual(loaded_wind_level(50, 5_000), S)

    def test_35_to_44_mph_over_40k_lb_is_severe(self):
        self.assertEqual(loaded_wind_level(35, 40_001), S)
        self.assertEqual(loaded_wind_level(44.9, 45_000), S)

    def test_35_to_44_mph_at_or_under_40k_lb_stays_high(self):
        self.assertEqual(loaded_wind_level(35, 40_000), H)
        self.assertEqual(loaded_wind_level(40, 35_000), H)

    def test_load_does_not_change_lighter_wind(self):
        self.assertEqual(loaded_wind_level(34.9, 80_000), M)
        self.assertEqual(loaded_wind_level(10, 80_000), L)


class PointRiskTests(SimpleTestCase):
    def test_worst_factor_wins(self):
        risk = point_risk(wind_mph=20, rain_in_hr=0.3, snow_in_hr=0.6, load_lb=20_000)
        self.assertEqual(risk.level, H)
        self.assertEqual(risk.cause, "rain")
        self.assertEqual((risk.wind, risk.rain, risk.snow), (L, H, M))

    def test_heavy_load_turns_wind_into_the_cause(self):
        risk = point_risk(wind_mph=38, rain_in_hr=0.3, snow_in_hr=0, load_lb=42_000)
        self.assertEqual(risk.level, S)
        self.assertEqual(risk.cause, "wind")

    def test_calm_point_has_no_cause(self):
        risk = point_risk(wind_mph=5, rain_in_hr=0, snow_in_hr=0, load_lb=42_000)
        self.assertEqual(risk.level, L)
        self.assertEqual(risk.cause, "")


class ScoreTests(SimpleTestCase):
    def test_miles_and_average_are_weighted_by_distance(self):
        score = score_route([(10, L), (10, H), (5, S), (5, L)], duration_s=3600)
        self.assertEqual(score.high_miles, 10)
        self.assertEqual(score.severe_miles, 5)
        self.assertEqual(score.no_travel_miles, 0)
        self.assertAlmostEqual(score.average_risk, (10 * 2 + 5 * 3) / 30)


class RecommendationTests(SimpleTestCase):
    def test_fewest_severe_miles_wins_first(self):
        a = score_route([(10, S), (90, L)], duration_s=1000)
        b = score_route([(5, S), (60, H), (35, L)], duration_s=9000)
        self.assertEqual(recommend([a, b]), 1)

    def test_then_fewest_high_miles(self):
        a = score_route([(5, S), (30, H), (65, L)], duration_s=1000)
        b = score_route([(5, S), (20, H), (75, M)], duration_s=9000)
        self.assertEqual(recommend([a, b]), 1)

    def test_then_lowest_average_risk(self):
        a = score_route([(20, H), (80, M)], duration_s=1000)
        b = score_route([(20, H), (80, L)], duration_s=9000)
        self.assertEqual(recommend([a, b]), 1)

    def test_then_shortest_travel_time(self):
        a = score_route([(100, L)], duration_s=5000)
        b = score_route([(100, L)], duration_s=4000)
        self.assertEqual(recommend([a, b]), 1)

    def test_no_travel_miles_rule_out_a_route(self):
        # Fewer Severe miles, but part of it is closed to this truck.
        a = score_route([(1, NT), (99, L)], duration_s=1000)
        b = score_route([(30, S), (70, L)], duration_s=9000)
        self.assertEqual(recommend([a, b]), 1)
