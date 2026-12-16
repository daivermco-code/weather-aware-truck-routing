"""Route options from free public routers.

Valhalla (truck profile) is tried first. Its public server refuses routes over
1,500 km, so longer trips fall back to OSRM, which only has a car profile.
When a router returns fewer than three options, extra ones are built by
forcing the route through a point to one side of the straight line.
"""

import logging
import math
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import requests
from django.conf import settings
from django.core.cache import cache

from .geo import decode_polyline, haversine_mi, route_overlap

log = logging.getLogger(__name__)

VALHALLA_URL = "https://valhalla1.openstreetmap.de/route"
OSRM_URL = "https://router.project-osrm.org/route/v1/driving"
# (connect, read) seconds; the worst case still fits in the function time limit.
TIMEOUT = (5, 20)
WANTED = 3
ROUTE_CACHE_SECONDS = 3600
DETOUR_OFFSETS = (0.2, -0.2, 0.35, -0.35)


class RoutingError(Exception):
    """Carries a message that is safe to show the user."""


@dataclass
class Route:
    coords: list  # [(lat, lon)]
    seconds: list  # time from departure at each coordinate
    distance_mi: float
    duration_s: float
    name: str
    source: str


def _get_json(method, url, **kwargs):
    headers = {"User-Agent": settings.HTTP_USER_AGENT}
    try:
        resp = requests.request(method, url, headers=headers, timeout=TIMEOUT, **kwargs)
    except requests.RequestException as exc:
        log.warning("Routing request to %s failed: %r", url, exc)
        raise RoutingError("The routing service is not responding. Try again in a moment.") from exc
    try:
        data = resp.json()
    except ValueError:
        data = None
    if resp.status_code != 200 or not isinstance(data, dict):
        log.warning("Routing service %s returned %s: %.300s", url, resp.status_code, resp.text)
        raise RoutingError("No route found between these places.")
    return data


def _spread_time(coords, start, end, total_s, seconds):
    """Spread `total_s` over coords[start..end] in proportion to distance."""
    lengths = [haversine_mi(*coords[i], *coords[i + 1]) for i in range(start, end)]
    path = sum(lengths)
    for offset, length in enumerate(lengths):
        share = length / path if path else 1 / len(lengths)
        seconds[start + offset + 1] = seconds[start + offset] + total_s * share


def _top_names(lengths_by_name):
    names = sorted(lengths_by_name, key=lengths_by_name.get, reverse=True)
    return " / ".join(names[:2])


def _parse_valhalla_trip(trip):
    coords, seconds, names = [], [], defaultdict(float)
    for leg in trip["legs"]:
        shape = decode_polyline(leg["shape"])
        leg_seconds = [0.0] * len(shape)
        for m in leg["maneuvers"]:
            begin, end = m["begin_shape_index"], m["end_shape_index"]
            if end > begin:
                _spread_time(shape, begin, end, m["time"], leg_seconds)
            for name in m.get("street_names", [])[:1]:
                names[name] += m["length"]
        offset = seconds[-1] if seconds else 0.0
        skip = 1 if coords else 0  # legs share their joining point
        coords.extend(shape[skip:])
        seconds.extend(s + offset for s in leg_seconds[skip:])
    summary = trip["summary"]
    return Route(
        coords=coords,
        seconds=seconds,
        distance_mi=summary["length"],
        duration_s=summary["time"],
        name=_top_names(names),
        source="valhalla",
    )


def valhalla_routes(origin, destination, via=None):
    locations = [{"lat": origin[0], "lon": origin[1]}]
    if via:
        locations.append({"lat": via[0], "lon": via[1], "type": "through"})
    locations.append({"lat": destination[0], "lon": destination[1]})
    body = {
        "locations": locations,
        "costing": "truck",
        "units": "miles",
        "directions_options": {"units": "miles", "language": "en-US"},
    }
    if not via:
        body["alternates"] = WANTED - 1
    data = _get_json("POST", VALHALLA_URL, json=body)
    try:
        trips = [data["trip"]] + [alt["trip"] for alt in data.get("alternates", [])]
        return [_parse_valhalla_trip(t) for t in trips]
    except (KeyError, TypeError, IndexError) as exc:
        log.warning("Unexpected Valhalla response: %r", exc)
        raise RoutingError("The routing service sent an unexpected response.") from exc


def _parse_osrm_route(r):
    coords = [(lat, lon) for lon, lat in r["geometry"]["coordinates"]]
    durations = [d for leg in r["legs"] for d in leg["annotation"]["duration"]]
    if len(durations) == len(coords) - 1:
        seconds = [0.0]
        for d in durations:
            seconds.append(seconds[-1] + d)
    else:
        seconds = [0.0] * len(coords)
        _spread_time(coords, 0, len(coords) - 1, r["duration"], seconds)
    names = [name for leg in r["legs"] for name in leg["summary"].split(", ") if name]
    return Route(
        coords=coords,
        seconds=seconds,
        distance_mi=r["distance"] / 1609.344,
        duration_s=r["duration"],
        name=" / ".join(names[:2]),
        source="osrm",
    )


def osrm_routes(origin, destination, via=None):
    points = [origin] + ([via] if via else []) + [destination]
    path = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in points)
    params = {
        "overview": "full",
        "geometries": "geojson",
        "annotations": "duration",
        "steps": "true",  # without steps the leg summaries (road names) come back empty
        "alternatives": "false" if via else str(WANTED),
    }
    data = _get_json("GET", f"{OSRM_URL}/{path}", params=params)
    if data.get("code") != "Ok":
        log.warning("OSRM returned %s: %s", data.get("code"), data.get("message"))
        raise RoutingError("No route found between these places.")
    try:
        return [_parse_osrm_route(r) for r in data["routes"]]
    except (KeyError, TypeError, IndexError) as exc:
        log.warning("Unexpected OSRM response: %r", exc)
        raise RoutingError("The routing service sent an unexpected response.") from exc


def _detour_point(origin, destination, offset):
    """A point beside the midpoint, `offset` times the trip length to the left."""
    mid_lat = (origin[0] + destination[0]) / 2
    mid_lon = (origin[1] + destination[1]) / 2
    k = math.cos(math.radians(mid_lat))
    dx = (destination[1] - origin[1]) * k
    dy = destination[0] - origin[0]
    return (mid_lat + dx * offset, mid_lon - dy * offset / k)


def _is_new(route, routes):
    return all(route_overlap(route.coords, r.coords) < 0.85 for r in routes)


def _detours(provider, origin, destination, routes):
    """Extra routes forced through points beside the straight line."""

    def attempt(offset):
        via = _detour_point(origin, destination, offset)
        try:
            return provider(origin, destination, via=via)[0]
        except RoutingError as exc:
            log.info("Detour through %s failed: %s", via, exc)
            return None

    with ThreadPoolExecutor(max_workers=len(DETOUR_OFFSETS)) as pool:
        candidates = list(pool.map(attempt, DETOUR_OFFSETS))

    fastest = min(r.duration_s for r in routes)
    found = []
    for route in candidates:
        if len(routes) + len(found) >= WANTED:
            break
        if route and route.duration_s < fastest * 1.6 and _is_new(route, routes + found):
            found.append(route)
    return found


def find_routes(origin, destination):
    """Up to three different routes, fastest first. Cached for an hour."""
    key = "routes:{:.4f},{:.4f}:{:.4f},{:.4f}".format(*origin, *destination)
    routes = cache.get(key)
    if routes is None:
        routes = _find_routes(origin, destination)
        cache.set(key, routes, ROUTE_CACHE_SECONDS)
    return routes


def _find_routes(origin, destination):
    try:
        provider = valhalla_routes
        routes = provider(origin, destination)
    except RoutingError as exc:
        log.info("Valhalla failed (%s), falling back to OSRM", exc)
        provider = osrm_routes
        routes = provider(origin, destination)

    if len(routes) < WANTED:
        routes += _detours(provider, origin, destination, routes)

    routes.sort(key=lambda r: r.duration_s)
    for r in routes:
        # Scale the timeline so it ends exactly at the router's own total.
        if r.seconds[-1]:
            r.seconds = [s * r.duration_s / r.seconds[-1] for s in r.seconds]
    return routes[:WANTED]
