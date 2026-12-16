import itertools
import math
from dataclasses import dataclass

EARTH_RADIUS_MI = 3958.8


def haversine_mi(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_MI * math.asin(math.sqrt(a))


def cumulative_miles(coords):
    total = [0.0]
    for (lat1, lon1), (lat2, lon2) in itertools.pairwise(coords):
        total.append(total[-1] + haversine_mi(lat1, lon1, lat2, lon2))
    return total


def decode_polyline(encoded, precision=6):
    """Google encoded polyline -> [(lat, lon)]. Valhalla uses precision 6."""
    coords, index, lat, lon = [], 0, 0, 0
    factor = 10**precision
    while index < len(encoded):
        for is_lon in (False, True):
            shift = result = 0
            while True:
                byte = ord(encoded[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            delta = ~(result >> 1) if result & 1 else result >> 1
            if is_lon:
                lon += delta
            else:
                lat += delta
        coords.append((lat / factor, lon / factor))
    return coords


@dataclass
class Sample:
    mile: float
    lat: float
    lon: float
    seconds: float  # time from departure
    miles: float  # length of road this sample stands for


def sample_route(coords, seconds, interval_mi):
    """Points every `interval_mi` along the route, plus the destination.

    Each sample stands for the road halfway to its neighbours, so the sample
    miles add up to the route length and can be used to total miles by risk.
    """
    miles = cumulative_miles(coords)
    length = miles[-1]
    positions = [i * interval_mi for i in range(int(length // interval_mi) + 1)]
    if length - positions[-1] > 0.01:
        positions.append(length)

    samples = []
    seg = 0
    for i, pos in enumerate(positions):
        while seg < len(miles) - 2 and miles[seg + 1] < pos:
            seg += 1
        span = miles[seg + 1] - miles[seg]
        t = (pos - miles[seg]) / span if span else 0.0
        lat = coords[seg][0] + t * (coords[seg + 1][0] - coords[seg][0])
        lon = coords[seg][1] + t * (coords[seg + 1][1] - coords[seg][1])
        sec = seconds[seg] + t * (seconds[seg + 1] - seconds[seg])
        before = (pos - positions[i - 1]) / 2 if i > 0 else 0.0
        after = (positions[i + 1] - pos) / 2 if i < len(positions) - 1 else 0.0
        samples.append(Sample(mile=pos, lat=lat, lon=lon, seconds=sec, miles=before + after))
    return samples


def thin(coords, seconds, min_mi=0.5):
    """Drop points closer than `min_mi` to the last kept one, for drawing."""
    kept_c, kept_s = [coords[0]], [seconds[0]]
    for c, s in zip(coords[1:-1], seconds[1:-1], strict=True):
        if haversine_mi(*kept_c[-1], *c) >= min_mi:
            kept_c.append(c)
            kept_s.append(s)
    kept_c.append(coords[-1])
    kept_s.append(seconds[-1])
    return kept_c, kept_s


def cell_of(lat, lon, size):
    return (math.floor(lat / size), math.floor(lon / size))


def cell_center(cell, size):
    return ((cell[0] + 0.5) * size, (cell[1] + 0.5) * size)


def corridor_cells(routes_coords, size, ring=1):
    """Grid cells the routes pass through, plus `ring` cells around them."""
    touched = set()
    step = size / 3
    for coords in routes_coords:
        for (lat1, lon1), (lat2, lon2) in itertools.pairwise(coords):
            n = max(1, math.ceil(max(abs(lat2 - lat1), abs(lon2 - lon1)) / step))
            for k in range(n + 1):
                t = k / n
                touched.add(cell_of(lat1 + t * (lat2 - lat1), lon1 + t * (lon2 - lon1), size))
    cells = set()
    for i, j in touched:
        for di in range(-ring, ring + 1):
            for dj in range(-ring, ring + 1):
                cells.add((i + di, j + dj))
    return sorted(cells)


def route_overlap(a, b, size=0.05):
    """Share of route `a` that runs through the same small cells as route `b`."""
    cells_a = {cell_of(lat, lon, size) for lat, lon in a}
    cells_b = {cell_of(lat, lon, size) for lat, lon in b}
    return len(cells_a & cells_b) / len(cells_a) if cells_a else 1.0
