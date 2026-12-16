"""Puts routes, weather and risk together for one trip request.

Weather is fetched once for a grid of cells around the routes. Route sample
points read the cell they fall in at the hour the truck gets there, and the
same grid feeds the heatmap, so the map and the route numbers always agree.
"""

import math

from .geo import cell_center, cell_of, corridor_cells, sample_route, thin
from .risk import Level, point_risk, recommend, score_route
from .routes import find_routes
from .weather import get_forecasts

# Cell sizes in degrees. Longer trips use bigger cells so one search stays
# within the free weather API's limits.
CELL_SIZES = (0.2, 0.25, 0.3, 0.4, 0.5, 0.6, 0.75, 1.0)
MAX_CELLS = 350
HEATMAP_HOURS = 48
ROUTE_IDS = "ABC"


def _grid(routes):
    paths = [r.coords for r in routes]
    for size in CELL_SIZES:
        cells = corridor_cells(paths, size)
        if len(cells) <= MAX_CELLS:
            break
    return size, cells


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
    if round(best.average_risk, 3) != round(other.average_risk, 3):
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

    size, cells = _grid(routes)
    centers = [cell_center(c, size) for c in cells]
    departure_ts = departure.timestamp()
    start = int(departure_ts // 3600 * 3600)
    longest = max(r.duration_s for r in routes)
    hours = max(HEATMAP_HOURS, math.ceil((departure_ts + longest - start) / 3600)) + 1
    forecasts = get_forecasts(centers, start, hours)
    weather_by_cell = {cell: forecasts[center] for cell, center in zip(cells, centers, strict=True)}

    payloads, scores = [], []
    for route_id, route in zip(ROUTE_IDS, routes, strict=False):
        samples, segments = [], []
        for s in sample_route(route.coords, route.seconds, interval_mi):
            eta = departure_ts + s.seconds
            # Open-Meteo values describe the hour ending at each timestamp,
            # so a truck passing at 14:20 reads the 15:00 value.
            hour = min(hours - 1, math.ceil((eta - start) / 3600))
            wx = weather_by_cell[cell_of(s.lat, s.lon, size)]
            risk = point_risk(wx.wind_mph[hour], wx.rain_in[hour], wx.snow_in[hour], load_lb)
            segments.append((s.miles, risk.level))
            samples.append(
                {
                    "mile": round(s.mile, 1),
                    "lat": round(s.lat, 5),
                    "lon": round(s.lon, 5),
                    "eta": round(eta),
                    "wind_mph": wx.wind_mph[hour],
                    "gust_mph": wx.gust_mph[hour],
                    "rain_in_hr": round(wx.rain_in[hour], 3),
                    "snow_in_hr": round(wx.snow_in[hour], 3),
                    "level": risk.level.label,
                    "cause": risk.cause,
                }
            )
        score = score_route(segments, route.duration_s)
        scores.append(score)
        payloads.append(_route_payload(route_id, route, samples, score))

    best = recommend(scores)
    payloads[best]["recommended"] = True
    heat_hours = range(HEATMAP_HOURS + 1)
    heatmap = {
        "cell_size": size,
        "start": start,
        "hours": HEATMAP_HOURS + 1,
        "cells": [[round(lat, 4), round(lon, 4)] for lat, lon in centers],
        "risk": [],
        "wind": [],
        "rain": [],
        "snow": [],
    }
    for cell in cells:
        wx = weather_by_cell[cell]
        heatmap["risk"].append(
            [int(point_risk(wx.wind_mph[h], wx.rain_in[h], wx.snow_in[h], load_lb).level) for h in heat_hours]
        )
        heatmap["wind"].append([round(wx.wind_mph[h]) for h in heat_hours])
        heatmap["rain"].append([round(wx.rain_in[h], 2) for h in heat_hours])
        heatmap["snow"].append([round(wx.snow_in[h], 2) for h in heat_hours])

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
