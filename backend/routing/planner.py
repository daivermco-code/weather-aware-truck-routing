"""Puts routes, weather and risk together for one trip request.

Weather comes from two grids fetched in one call. Route samples read a fine
grid (0.1 degree, about 7 miles, a bit wider on long trips) built from the
sample points of every interval, so switching between 10, 25 and 50 miles
needs no new weather. The heatmap uses a coarser grid around the whole
corridor, because it covers far more ground and only has to show the big
picture.

Open-Meteo gives wind at each full hour and rain and snow as the total of the
hour that ends at that timestamp. A truck passing at 14:20 reads the 14:00
wind and the 14:00-15:00 rain and snow.
"""

import math

from .geo import cell_center, cell_of, corridor_cells, sample_route, thin
from .risk import Level, point_risk, recommend, score_route
from .routes import find_routes
from .weather import get_forecasts

# Each location counts as one call against Open-Meteo's free limit of 600 per
# minute, so the grids get coarser until they fit these caps.
POINT_CELL_SIZE = 0.1
POINT_MAX_CELLS = 220
HEAT_CELL_SIZE = 0.25
HEAT_MAX_CELLS = 180
INTERVALS = (10, 25, 50)
HEATMAP_HOURS = 48
ROUTE_IDS = "ABC"


def _fit(cells_for, size, limit):
    """The first cell size, growing from `size`, whose grid has at most `limit` cells."""
    while len(cells := cells_for(size)) > limit:
        size = round(size * 1.1, 4)
    return size, cells


def _point_cells(routes, size):
    cells = set()
    for route in routes:
        for interval in INTERVALS:
            cells.update(cell_of(s.lat, s.lon, size) for s in sample_route(route.coords, route.seconds, interval))
    return sorted(cells)


def hour_indices(eta, start):
    """Forecast indices for a moment: nearest hour for wind, the hour it falls in for rain and snow."""
    hours = (eta - start) / 3600
    return math.floor(hours + 0.5), math.floor(hours) + 1


def _beats(best, other, other_id):
    """How the best route beats another one, by the first criterion where they differ."""
    checks = (
        ("No Travel miles", best.no_travel_miles, other.no_travel_miles),
        ("Severe miles", best.severe_miles, other.severe_miles),
        ("High miles", best.high_miles, other.high_miles),
    )
    for name, mine, theirs in checks:
        if round(mine, 1) != round(theirs, 1):
            return f"fewer {name} than {other_id} ({mine:.0f} vs {theirs:.0f})"
    if round(best.average_risk, 2) != round(other.average_risk, 2):
        return f"lower average risk than {other_id} ({best.average_risk:.2f} vs {other.average_risk:.2f})"
    minutes = round((other.duration_s - best.duration_s) / 60)
    if minutes > 0:
        return f"same risk as {other_id} but {minutes} min faster"
    return f"tied with {other_id}"


def _why(scores, best, ids):
    """Plain-English reason the best route beats each of the others."""
    reasons = [_beats(scores[best], score, ids[i]) for i, score in enumerate(scores) if i != best]
    if not reasons:
        return "Only route found"
    text = "; ".join(reasons)
    return text[0].upper() + text[1:]


def _route_payload(route_id, route, samples, score):
    path, times = thin(route.coords, route.seconds)
    return {
        "id": route_id,
        "name": route.name,
        "source": route.source,
        "recommended": False,
        "distance_mi": round(route.distance_mi, 1),
        "duration_s": round(route.duration_s),
        "path": [[round(lon, 5), round(lat, 5)] for lat, lon in path],
        "times": [round(t) for t in times],
        "samples": samples,
        "summary": {
            "miles_by_level": {lv.label: round(m, 1) for lv, m in score.miles_by_level.items()},
            "no_travel_miles": round(score.no_travel_miles, 1),
            "severe_miles": round(score.severe_miles, 1),
            "high_miles": round(score.high_miles, 1),
            "average_risk": round(score.average_risk, 2),
        },
    }


def plan_trip(origin, destination, departure, load_lb, interval_mi):
    routes = find_routes(origin, destination)

    point_size, point_cells = _fit(lambda size: _point_cells(routes, size), POINT_CELL_SIZE, POINT_MAX_CELLS)
    paths = [r.coords for r in routes]
    heat_size, heat_cells = _fit(lambda size: corridor_cells(paths, size), HEAT_CELL_SIZE, HEAT_MAX_CELLS)
    point_centers = {cell: cell_center(cell, point_size) for cell in point_cells}
    heat_centers = [cell_center(cell, heat_size) for cell in heat_cells]

    departure_ts = departure.timestamp()
    start = int(departure_ts // 3600 * 3600)
    longest = max(r.duration_s for r in routes)
    # The last rain index needed is the hour after the latest arrival, or the
    # one after the last heatmap frame.
    hours = max(HEATMAP_HOURS, math.floor((departure_ts + longest - start) / 3600)) + 2
    forecasts = get_forecasts(list(dict.fromkeys([*point_centers.values(), *heat_centers])), start, hours)

    payloads, scores = [], []
    for route_id, route in zip(ROUTE_IDS, routes, strict=False):
        samples, segments = [], []
        for s in sample_route(route.coords, route.seconds, interval_mi):
            eta = departure_ts + s.seconds
            wind_i, precip_i = hour_indices(eta, start)
            wx = forecasts[point_centers[cell_of(s.lat, s.lon, point_size)]]
            risk = point_risk(wx.wind_mph[wind_i], wx.rain_in[precip_i], wx.snow_in[precip_i], load_lb)
            segments.append((s.miles, risk.level))
            samples.append(
                {
                    "mile": round(s.mile, 1),
                    "lat": round(s.lat, 5),
                    "lon": round(s.lon, 5),
                    "eta": round(eta),
                    "wind_mph": wx.wind_mph[wind_i],
                    "gust_mph": wx.gust_mph[wind_i],
                    "rain_in_hr": round(wx.rain_in[precip_i], 3),
                    "snow_in_hr": round(wx.snow_in[precip_i], 3),
                    "level": risk.level.label,
                    "cause": risk.cause,
                }
            )
        score = score_route(segments, route.duration_s)
        scores.append(score)
        payloads.append(_route_payload(route_id, route, samples, score))

    best = recommend(scores)
    payloads[best]["recommended"] = True

    # Frame h is the hour that starts h hours after the departure hour.
    frames = range(HEATMAP_HOURS + 1)
    heatmap = {
        "cell_size": heat_size,
        "start": start,
        "hours": HEATMAP_HOURS + 1,
        "cells": [[round(lat, 4), round(lon, 4)] for lat, lon in heat_centers],
        "risk": [],
        "wind": [],
        "rain": [],
        "snow": [],
    }
    for center in heat_centers:
        wx = forecasts[center]
        heatmap["risk"].append(
            [int(point_risk(wx.wind_mph[h], wx.rain_in[h + 1], wx.snow_in[h + 1], load_lb).level) for h in frames]
        )
        heatmap["wind"].append([round(wx.wind_mph[h]) for h in frames])
        heatmap["rain"].append([round(wx.rain_in[h + 1], 2) for h in frames])
        heatmap["snow"].append([round(wx.snow_in[h + 1], 2) for h in frames])

    return {
        "departure": round(departure_ts),
        "load_lb": load_lb,
        "interval_mi": interval_mi,
        "recommended": payloads[best]["id"],
        "why": _why(scores, best, [p["id"] for p in payloads]),
        "levels": [lv.label for lv in Level],
        "routes": payloads,
        "heatmap": heatmap,
    }
