"""Risk rules from the assessment.

Bands are read as "at least the lower bound, below the next band", e.g. wind
25-34 mph means 25 <= wind < 35. The one exception is the top band for rain and
snow, which the spec writes as "> 1.00" and "> 3.0", so exactly 1.00 in/hr of
rain is still Severe.
"""

from dataclasses import dataclass
from enum import IntEnum


class Level(IntEnum):
    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4

    @property
    def label(self):
        return LEVEL_LABELS[self]


LEVEL_LABELS = {
    Level.LOW: "Low",
    Level.MODERATE: "Moderate",
    Level.HIGH: "High",
    Level.SEVERE: "Severe",
    Level.NO_TRAVEL: "No Travel",
}


def wind_level(mph):
    if mph >= 55:
        return Level.NO_TRAVEL
    if mph >= 45:
        return Level.SEVERE
    if mph >= 35:
        return Level.HIGH
    if mph >= 25:
        return Level.MODERATE
    return Level.LOW


def rain_level(in_per_hr):
    if in_per_hr > 1.0:
        return Level.NO_TRAVEL
    if in_per_hr >= 0.5:
        return Level.SEVERE
    if in_per_hr >= 0.25:
        return Level.HIGH
    if in_per_hr >= 0.10:
        return Level.MODERATE
    return Level.LOW


def snow_level(in_per_hr):
    if in_per_hr > 3.0:
        return Level.NO_TRAVEL
    if in_per_hr >= 2.0:
        return Level.SEVERE
    if in_per_hr >= 1.0:
        return Level.HIGH
    if in_per_hr >= 0.5:
        return Level.MODERATE
    return Level.LOW


def loaded_wind_level(mph, load_lb):
    """Wind level after the load-weight rules."""
    level = wind_level(mph)
    if 45 <= mph < 55 and load_lb > 30_000:
        return Level.NO_TRAVEL
    if 35 <= mph < 45 and load_lb > 40_000:
        return max(level, Level.SEVERE)
    return level


@dataclass
class PointRisk:
    level: Level
    wind: Level
    rain: Level
    snow: Level
    cause: str  # "wind", "rain", "snow" or "" when everything is Low


def point_risk(wind_mph, rain_in_hr, snow_in_hr, load_lb):
    wind = loaded_wind_level(wind_mph, load_lb)
    rain = rain_level(rain_in_hr)
    snow = snow_level(snow_in_hr)
    level = max(wind, rain, snow)
    cause = ""
    if level > Level.LOW:
        # Report the first factor that reaches the overall level.
        cause = next(name for name, lv in (("wind", wind), ("rain", rain), ("snow", snow)) if lv == level)
    return PointRisk(level=level, wind=wind, rain=rain, snow=snow, cause=cause)


@dataclass
class RouteScore:
    miles_by_level: dict
    average_risk: float
    duration_s: float

    @property
    def no_travel_miles(self):
        return self.miles_by_level[Level.NO_TRAVEL]

    @property
    def severe_miles(self):
        return self.miles_by_level[Level.SEVERE]

    @property
    def high_miles(self):
        return self.miles_by_level[Level.HIGH]

    def sort_key(self):
        # No Travel miles come first: a route the truck is not allowed to drive
        # should never win because it has fewer Severe miles. After that the
        # order is the one in the spec. Values are rounded as they are shown,
        # so two routes that look tied on screen are decided by time.
        return (
            round(self.no_travel_miles, 1),
            round(self.severe_miles, 1),
            round(self.high_miles, 1),
            round(self.average_risk, 2),
            self.duration_s,
        )


def score_route(segments, duration_s):
    """segments: (miles, Level) pairs, one per sample point."""
    miles_by_level = {level: 0.0 for level in Level}
    for miles, level in segments:
        miles_by_level[level] += miles
    total = sum(miles_by_level.values())
    weighted = sum(level * miles for level, miles in miles_by_level.items())
    average = weighted / total if total else 0.0
    return RouteScore(miles_by_level=miles_by_level, average_risk=average, duration_s=duration_s)


def recommend(scores):
    """Index of the best route."""
    return min(range(len(scores)), key=lambda i: scores[i].sort_key())
