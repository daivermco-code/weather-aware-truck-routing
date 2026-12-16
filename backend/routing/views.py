import json
import logging
from urllib.parse import quote

import requests
from django.conf import settings
from django.core.cache import cache
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST

from .forms import PlanForm
from .planner import plan_trip
from .routes import RoutingError
from .weather import WeatherError

log = logging.getLogger(__name__)

PHOTON_URL = "https://photon.komoot.io/api/"
NORTH_AMERICA = "-170,14,-50,72"


def _place_label(props):
    name = props.get("name")
    if name and props.get("type") == "county" and "county" not in name.lower():
        name = f"{name} County"
    parts = [name, props.get("city"), props.get("state"), props.get("countrycode")]
    seen = []
    for part in parts:
        if part and part not in seen:
            seen.append(part)
    return ", ".join(seen)


def _parse_places(data):
    results, labels = [], set()
    for feature in data.get("features", []):
        label = _place_label(feature["properties"])
        if label in labels:
            continue
        labels.add(label)
        lon, lat = feature["geometry"]["coordinates"]
        results.append({"label": label, "lat": lat, "lon": lon})
    return results


@require_GET
def geocode(request):
    query = request.GET.get("q", "").strip()[:200]
    if len(query) < 3:
        return JsonResponse({"results": []})
    key = f"geo:{quote(query.lower())}"
    results = cache.get(key)
    if results is None:
        try:
            resp = requests.get(
                PHOTON_URL,
                params={"q": query, "limit": 6, "lang": "en", "bbox": NORTH_AMERICA},
                headers={"User-Agent": settings.HTTP_USER_AGENT},
                timeout=(5, 10),
            )
            resp.raise_for_status()
            results = _parse_places(resp.json())
        except (requests.RequestException, ValueError, KeyError, TypeError):
            log.exception("Geocoding failed")
            return JsonResponse({"error": "Address search is unavailable right now."}, status=502)
        cache.set(key, results, 24 * 3600)
    return JsonResponse({"results": results})


@require_POST
def plan(request):
    try:
        data = json.loads(request.body)
    except ValueError:  # bad JSON or bad UTF-8
        return JsonResponse({"error": "Request body must be JSON."}, status=400)
    form = PlanForm(data if isinstance(data, dict) else {})
    if not form.is_valid():
        errors = {field: [str(e) for e in errs] for field, errs in form.errors.items()}
        return JsonResponse({"error": "Invalid trip details.", "fields": errors}, status=400)

    d = form.cleaned_data
    try:
        result = plan_trip(
            origin=(d["origin_lat"], d["origin_lon"]),
            destination=(d["destination_lat"], d["destination_lon"]),
            departure=d["departure"],
            load_lb=d["load_lb"],
            interval_mi=d["interval_mi"],
        )
    except (RoutingError, WeatherError) as exc:
        log.warning("Plan failed: %s", exc)
        return JsonResponse({"error": str(exc)}, status=502)
    return JsonResponse(result)
