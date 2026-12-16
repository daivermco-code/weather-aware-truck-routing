export type Level = 'Low' | 'Moderate' | 'High' | 'Severe' | 'No Travel'

export interface Place {
  label: string
  lat: number
  lon: number
}

export interface Sample {
  mile: number
  lat: number
  lon: number
  eta: number
  wind_mph: number
  gust_mph: number
  rain_in_hr: number
  snow_in_hr: number
  level: Level
  cause: '' | 'wind' | 'rain' | 'snow'
}

export interface RouteOption {
  id: string
  name: string
  source: 'valhalla' | 'osrm'
  recommended: boolean
  distance_mi: number
  duration_s: number
  path: [number, number][]
  times: number[]
  samples: Sample[]
  summary: {
    miles_by_level: Record<Level, number>
    no_travel_miles: number
    severe_miles: number
    high_miles: number
    average_risk: number
  }
}

export interface Heatmap {
  cell_size: number
  start: number
  hours: number
  cells: [number, number][]
  risk: number[][]
  wind: number[][]
  rain: number[][]
  snow: number[][]
}

export interface Plan {
  departure: number
  load_lb: number
  interval_mi: number
  recommended: string
  why: string
  routes: RouteOption[]
  heatmap: Heatmap
}

export interface TripRequest {
  origin: Place
  destination: Place
  departure: Date
  loadLb: number
  intervalMi: number
}

async function readError(resp: Response) {
  try {
    const body = await resp.json()
    const fields = body.fields ? Object.values(body.fields as Record<string, string[]>).flat() : []
    return [body.error, ...fields].filter(Boolean).join(' ')
  } catch {
    return `Request failed (${resp.status})`
  }
}

export async function searchPlaces(query: string, signal?: AbortSignal): Promise<Place[]> {
  const resp = await fetch(`/api/geocode?q=${encodeURIComponent(query)}`, { signal })
  if (!resp.ok) throw new Error(await readError(resp))
  const body = (await resp.json()) as { results: Place[] }
  return body.results
}

export async function planTrip(trip: TripRequest, signal?: AbortSignal): Promise<Plan> {
  const resp = await fetch('/api/plan', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    signal,
    body: JSON.stringify({
      origin_lat: trip.origin.lat,
      origin_lon: trip.origin.lon,
      destination_lat: trip.destination.lat,
      destination_lon: trip.destination.lon,
      departure: trip.departure.toISOString(),
      load_lb: trip.loadLb,
      interval_mi: trip.intervalMi,
    }),
  })
  if (!resp.ok) throw new Error(await readError(resp))
  return (await resp.json()) as Plan
}
