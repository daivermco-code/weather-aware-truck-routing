"""Hourly forecasts from Open-Meteo for a set of grid cells.

One request can carry many locations, so cells are sent in chunks and the
chunks run in parallel. Results are cached per cell for a short while, which
makes repeat searches (for example switching the sample interval) cheap.
"""

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime

import requests
from django.conf import settings
from django.core.cache import cache

log = logging.getLogger(__name__)

URL = "https://api.open-meteo.com/v1/forecast"
CHUNK = 100
CACHE_SECONDS = 30 * 60
TIMEOUT = (5, 20)  # (connect, read) seconds


class WeatherError(Exception):
    pass


@dataclass
class Forecast:
    """Hourly values for one place, index 0 = the hour ending at `start`."""

    wind_mph: list
    gust_mph: list
    rain_in: list  # rain + showers in the hour, so in/hr
    snow_in: list  # snowfall in the hour, so in/hr


def _hour_param(ts):
    return datetime.fromtimestamp(ts, tz=UTC).strftime("%Y-%m-%dT%H:%M")


def _fetch_chunk(points, start, hours):
    params = {
        "latitude": ",".join(f"{lat:.3f}" for lat, _ in points),
        "longitude": ",".join(f"{lon:.3f}" for _, lon in points),
        "hourly": "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall",
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "timezone": "GMT",
        "timeformat": "unixtime",
        "start_hour": _hour_param(start),
        "end_hour": _hour_param(start + (hours - 1) * 3600),
    }
    try:
        resp = requests.get(URL, params=params, timeout=TIMEOUT, headers={"User-Agent": settings.HTTP_USER_AGENT})
    except requests.RequestException as exc:
        log.warning("Open-Meteo request failed: %r", exc)
        raise WeatherError("The weather service is not responding. Try again in a moment.") from exc
    if resp.status_code == 429:
        raise WeatherError("The free weather API is rate limiting us. Wait a minute and try again.")
    if resp.status_code != 200:
        log.warning("Open-Meteo returned %s: %.300s", resp.status_code, resp.text)
        raise WeatherError("The weather service returned an error. Try again in a moment.")

    try:
        data = resp.json()
        items = [data] if isinstance(data, dict) else data
        forecasts = [_parse_item(item, start, hours) for item in items]
    except (ValueError, KeyError, TypeError) as exc:
        log.warning("Unexpected Open-Meteo response: %r", exc)
        raise WeatherError("The weather service sent an unexpected response.") from exc
    if len(forecasts) != len(points):
        raise WeatherError("The weather service sent an unexpected response.")
    return forecasts


def _parse_item(item, start, hours):
    h = item["hourly"]
    if len(h["time"]) != hours or h["time"][0] != start:
        raise ValueError("unexpected time range")
    return Forecast(
        wind_mph=[v or 0.0 for v in h["wind_speed_10m"]],
        gust_mph=[v or 0.0 for v in h["wind_gusts_10m"]],
        rain_in=[(r or 0.0) + (s or 0.0) for r, s in zip(h["rain"], h["showers"], strict=True)],
        snow_in=[v or 0.0 for v in h["snowfall"]],
    )


def _key(point, start, hours):
    return f"wx:{point[0]:.3f}:{point[1]:.3f}:{start}:{hours}"


def get_forecasts(points, start, hours):
    """{(lat, lon): Forecast} for each point, `hours` hourly values from `start`.

    `start` is a unix timestamp on the hour.
    """
    result, missing = {}, []
    for p in points:
        cached = cache.get(_key(p, start, hours))
        if cached:
            result[p] = cached
        else:
            missing.append(p)

    chunks = [missing[i : i + CHUNK] for i in range(0, len(missing), CHUNK)]
    if chunks:
        log.info("Fetching weather for %d cells (%d cached)", len(missing), len(result))
        with ThreadPoolExecutor(max_workers=4) as pool:
            fetched = pool.map(lambda c: _fetch_chunk(c, start, hours), chunks)
            for chunk, forecasts in zip(chunks, fetched, strict=True):
                for p, f in zip(chunk, forecasts, strict=True):
                    result[p] = f
                    cache.set(_key(p, start, hours), f, CACHE_SECONDS)
    return result
