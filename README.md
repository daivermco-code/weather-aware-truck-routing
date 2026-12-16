# Weather-Aware Truck Routing

Enter an origin, a destination, a departure time and the cargo weight. The app finds three
routes, works out when the truck reaches each checkpoint along them, checks the forecast for
that place at that hour, and recommends the safest route.

**Live demo:** https://truck-weather-risk.vercel.app

![Three routes from Dallas to Denver with checkpoints, travel times and the risk heatmap](docs/screenshot.png)

Built with React + TypeScript (Vite, MapLibre GL, Tailwind) and Django. Every outside service it
uses is free and needs no API key.

## How it works

1. **Routes.** Valhalla's public server returns up to three routes with its truck profile.
   That server refuses trips over 1,500 km, so longer trips fall back to OSRM (car profile).
   If a router gives fewer than three routes, the app asks for more by forcing the route
   through a point to one side of the straight line, and keeps only the ones that are
   actually different.
2. **Checkpoints and ETAs.** Each route is sampled every 10, 25 or 50 miles (you choose),
   plus the destination. The router reports time per maneuver; that time is spread over the
   road geometry by distance, so every checkpoint gets its own ETA.
3. **Weather.** Open-Meteo hourly forecasts (wind speed, rain + showers, snowfall) are
   fetched in one call for two grids. Checkpoints read a fine grid built from the
   checkpoints themselves, at the hour the truck gets there. The heatmap uses a coarser
   grid around the whole corridor, since it covers far more ground.
4. **Risk.** Each checkpoint gets a level for wind, rain and snow from the tables below,
   after the load rules. Its overall level is the worst of the three.
5. **Recommendation.** Each checkpoint stands for the road halfway to its neighbours, so
   miles add up to the route length. Routes are ranked by No Travel miles, then Severe
   miles, then High miles, then the mile-weighted average risk (0 = Low … 4 = No Travel),
   then travel time. The app says why the winner beat each of the other routes.

### Risk tables

| Level     | Wind (mph) | Rain (in/hr) | Snow (in/hr) |
|-----------|------------|--------------|--------------|
| Low       | < 25       | < 0.10       | < 0.5        |
| Moderate  | 25–34      | 0.10–0.25    | 0.5–1.0      |
| High      | 35–44      | 0.25–0.50    | 1.0–2.0      |
| Severe    | 45–54      | 0.50–1.00    | 2.0–3.0      |
| No Travel | ≥ 55       | > 1.00       | > 3.0        |

Load rules: wind ≥ 55 mph is No Travel for any load; 45–54 mph with more than 30,000 lb is
No Travel; 35–44 mph with more than 40,000 lb is Severe.

## Decisions and assumptions

- **Band edges.** A value on an edge goes to the higher band (25 mph is Moderate, 0.25 in/hr
  of rain is High). The top rain and snow bands say "> 1.00" and "> 3.0", so exactly 1.00
  in/hr of rain is still Severe. The tests cover every edge.
- **No Travel comes first in the ranking.** The spec's order starts at Severe miles, but a
  route with a stretch the truck may not drive should never win because it has fewer
  Severe miles. If no route has No Travel miles, the order is exactly the spec's.
- **Wind is the sustained 10 m wind speed.** Gusts are shown next to it but not scored,
  to keep the reading of the table literal. Scoring gusts instead is a one-line change in
  `planner.py`.
- **Which forecast hour.** Open-Meteo gives wind at each full hour, and rain and snow as
  the total for the hour that ends at each timestamp. A truck passing at 14:20 reads the
  14:00 wind (nearest hour) and the 14:00–15:00 rain and snow (the hour it is driving in).
  Heatmap frame *h* shows the hour that starts *h* hours after the departure hour, read the
  same way.
- **Grid size.** Each location counts as one call against Open-Meteo's free limit of 600
  per minute, so a search asks for at most 400. Checkpoint cells start at 0.1° (~7 miles)
  and heatmap cells at 0.25°; both grow until they fit their cap (220 and 180 cells). On a
  Dallas–Denver search that works out to about 10-mile cells for the checkpoints and
  40-mile cells for the heatmap. The checkpoint grid covers the 10, 25 and 50 mile
  intervals at once, so switching the interval needs no new weather.
- **Continuous driving.** ETAs assume the truck drives without stopping, at the router's
  speeds. Hours-of-service breaks are not modelled, so on long trips real arrival times
  are later than shown.
- **Time zone.** Departure and ETAs use the browser's time zone, shown next to the field.
- **Heatmap slider.** Hour 0 is the departure hour. The truck markers move along each route
  as you slide, so you can see where the truck will be when the weather changes.
- **Caching.** Routes are cached for an hour and forecasts for 30 minutes, so changing the
  checkpoint interval re-scores the trip without calling any outside service (about 0.2 s
  on the server, under a second and a half end to end on the live demo).
- **Abuse limits.** The API allows 10 searches per minute per IP, and the page is served
  with a strict Content-Security-Policy. There are no accounts, cookies or database.

## Running locally

Requires Python 3.12+ and Node 22+.

```bash
# Backend (http://127.0.0.1:8000)
python -m venv .venv
.venv/Scripts/activate        # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cd backend
python manage.py runserver

# Frontend (http://localhost:5173), in another terminal
cd frontend
npm install
npm run dev
```

Vite forwards `/api` to Django, so open http://localhost:5173.

`manage.py` runs in debug mode by default. In production these environment variables are
used (none of them is an API key):

| Variable               | Purpose                                         |
|------------------------|-------------------------------------------------|
| `DJANGO_SECRET_KEY`    | Required when debug is off                       |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hosts, e.g. `.vercel.app`        |
| `DJANGO_DEBUG`         | `1` for debug mode (default off outside manage.py) |

## Tests and checks

```bash
cd backend && python manage.py test     # risk tables, load rules, ranking, sampling, ETAs, API errors
ruff check . && ruff format --check .   # from the repo root
cd frontend && npm run lint && npx tsc -b
```

## Deployment

One Vercel project: `vercel.json` builds the frontend into static files and sends `/api/*`
to `api/index.py`, which serves the Django app as a Python function.

## Project layout

```
backend/routing/
  risk.py      risk tables, load rules, route score and ranking
  geo.py       distances, checkpoint sampling, corridor grid
  routes.py    Valhalla / OSRM clients and extra routes
  weather.py   Open-Meteo client with caching
  planner.py   puts it together for one request
  views.py     /api/plan and /api/geocode
frontend/src/
  App.tsx, components/  form, route cards, map, heatmap controls
  heat.ts      heatmap colours and GeoJSON
api/index.py   Vercel entry point
```

## APIs used

- [Valhalla](https://valhalla1.openstreetmap.de) (FOSSGIS public server): truck routes
- [OSRM](https://project-osrm.org) public demo server: fallback for long trips
- [Open-Meteo](https://open-meteo.com): hourly forecasts
- [Photon](https://photon.komoot.io) by Komoot: address search
- [OpenFreeMap](https://openfreemap.org): map tiles

These are free public services with fair-use limits, fine for a demo but not for production
traffic.

## Limitations

- Routes over 1,500 km come from OSRM's car profile, so they ignore truck restrictions and
  use car travel times, which makes ETAs on those trips optimistic.
- No rest stops or hours-of-service rules (see above).
- The weather grids get coarser on long trips, so a mountain pass can be smoothed out,
  and the heatmap is always coarser than the checkpoints.
- Forecasts beyond about 2 days come from coarser global models.
