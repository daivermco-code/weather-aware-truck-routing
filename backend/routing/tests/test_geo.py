from django.test import SimpleTestCase

from routing.geo import cell_of, corridor_cells, cumulative_miles, decode_polyline, haversine_mi, sample_route

# A straight line north along a meridian: one degree of latitude is ~69.1 miles.
LINE = [(30.0, -97.0), (31.0, -97.0), (32.0, -97.0)]
LINE_SECONDS = [0.0, 3600.0, 7200.0]


class DistanceTests(SimpleTestCase):
    def test_one_degree_of_latitude(self):
        self.assertAlmostEqual(haversine_mi(30, -97, 31, -97), 69.09, places=1)

    def test_cumulative_miles(self):
        miles = cumulative_miles(LINE)
        self.assertEqual(miles[0], 0)
        self.assertAlmostEqual(miles[-1], 2 * 69.09, places=1)


class PolylineTests(SimpleTestCase):
    def test_decodes_google_example(self):
        # Example from Google's polyline docs, at precision 5.
        coords = decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@", precision=5)
        expected = [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]
        for got, want in zip(coords, expected, strict=True):
            self.assertAlmostEqual(got[0], want[0])
            self.assertAlmostEqual(got[1], want[1])


class SampleRouteTests(SimpleTestCase):
    def test_samples_every_interval_and_at_destination(self):
        samples = sample_route(LINE, LINE_SECONDS, 25)
        self.assertEqual([round(s.mile) for s in samples], [0, 25, 50, 75, 100, 125, 138])

    def test_sample_miles_add_up_to_route_length(self):
        for interval in (10, 25, 50):
            samples = sample_route(LINE, LINE_SECONDS, interval)
            self.assertAlmostEqual(sum(s.miles for s in samples), cumulative_miles(LINE)[-1])

    def test_time_and_position_are_interpolated(self):
        samples = sample_route(LINE, LINE_SECONDS, 10)
        at_50 = samples[5]
        self.assertAlmostEqual(at_50.seconds, 3600 * 50 / 69.09, delta=5)
        self.assertAlmostEqual(at_50.lat, 30 + 50 / 69.09, places=2)
        self.assertEqual(at_50.lon, -97.0)


class CorridorTests(SimpleTestCase):
    def test_cells_cover_every_sample_point(self):
        cells = set(corridor_cells([LINE], 0.25, ring=0))
        for s in sample_route(LINE, LINE_SECONDS, 10):
            self.assertIn(cell_of(s.lat, s.lon, 0.25), cells)

    def test_ring_adds_neighbours(self):
        narrow = corridor_cells([LINE], 0.5, ring=0)
        wide = corridor_cells([LINE], 0.5, ring=1)
        self.assertGreater(len(wide), len(narrow) * 2)
