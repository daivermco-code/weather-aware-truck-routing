import {
  LngLatBounds,
  Map as MapLibreMap,
  Marker,
  NavigationControl,
  Popup,
  setWorkerUrl,
  type ExpressionSpecification,
  type GeoJSONSource,
  type MapLayerMouseEvent,
} from 'maplibre-gl'
import { useEffect, useEffectEvent, useRef, useState } from 'react'
import type { Plan, RouteOption, Sample } from '../api'
import { LEVEL_COLORS, formatTime } from '../format'
import { heatColor, heatFeatures, type HeatVariable } from '../heat'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'

setWorkerUrl(workerUrl)

const STYLE_URL = 'https://tiles.openfreemap.org/styles/positron'
const EMPTY = { type: 'FeatureCollection' as const, features: [] }

interface Props {
  plan: Plan | null
  selectedId: string
  heatVariable: HeatVariable
  heatHour: number
  showHeat: boolean
  onSelect: (id: string) => void
}

/** Where the truck is `seconds` after departure, by interpolating the route timeline. */
function positionAt(route: RouteOption, seconds: number): [number, number] {
  const { path, times } = route
  if (seconds <= 0) return path[0]
  if (seconds >= times[times.length - 1]) return path[path.length - 1]
  let lo = 0
  let hi = times.length - 1
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1
    if (times[mid] <= seconds) lo = mid
    else hi = mid
  }
  const t = (seconds - times[lo]) / (times[hi] - times[lo] || 1)
  return [path[lo][0] + t * (path[hi][0] - path[lo][0]), path[lo][1] + t * (path[hi][1] - path[lo][1])]
}

function popupHtml(routeId: string, s: Sample) {
  const cause = s.cause ? ` · ${s.cause}` : ''
  return `
    <div class="space-y-0.5">
      <div class="font-semibold">Route ${routeId} · mile ${Math.round(s.mile)}</div>
      <div>ETA ${formatTime(s.eta)}</div>
      <div>Wind ${Math.round(s.wind_mph)} mph (gusts ${Math.round(s.gust_mph)})</div>
      <div>Rain ${s.rain_in_hr.toFixed(2)} in/hr · Snow ${s.snow_in_hr.toFixed(2)} in/hr</div>
      <div class="font-semibold" style="color:${LEVEL_COLORS[s.level]}">${s.level}${cause}</div>
    </div>`
}

const TRUCK_SELECTED =
  'grid size-7 place-items-center rounded-full border-2 border-white bg-slate-900 text-xs font-bold text-white shadow-md'
const TRUCK_OTHER =
  'grid size-5 place-items-center rounded-full border border-slate-400 bg-white text-[10px] font-bold text-slate-900 shadow'
const LABEL_SELECTED =
  'cursor-pointer rounded-md border border-blue-700 bg-white px-1.5 py-0.5 text-[11px] font-semibold whitespace-nowrap text-blue-800 shadow-sm'
const LABEL_OTHER =
  'cursor-pointer rounded-md border border-slate-300 bg-white px-1.5 py-0.5 text-[11px] font-semibold whitespace-nowrap text-slate-700 shadow-sm'

// MapLibre owns the marker element's classes, so the styled part is a child.
function markerElement(text: string, title: string) {
  const el = document.createElement('div')
  const inner = document.createElement('div')
  inner.textContent = text
  el.title = title
  el.append(inner)
  return el
}

function endpointElement(className: string, title: string) {
  const el = document.createElement('div')
  el.className = className
  el.title = title
  return el
}

export default function TripMap({ plan, selectedId, heatVariable, heatHour, showHeat, onSelect }: Props) {
  const containerRef = useRef<HTMLDivElement>(null)
  const mapRef = useRef<MapLibreMap | null>(null)
  const trucksRef = useRef<Marker[]>([])
  const labelsRef = useRef<Marker[]>([])
  const endpointsRef = useRef<Marker[]>([])
  const selectRoute = useEffectEvent((id: string) => onSelect(id))
  const [ready, setReady] = useState(false)
  const [webgl2] = useState(() => Boolean(document.createElement('canvas').getContext('webgl2')))

  // Create the map and its empty layers once.
  useEffect(() => {
    if (!webgl2) return
    const map = new MapLibreMap({
      container: containerRef.current!,
      style: STYLE_URL,
      center: [-98.5, 39.5],
      zoom: 3.6,
    })
    mapRef.current = map
    map.addControl(new NavigationControl({ showCompass: false }), 'top-right')

    map.on('load', () => {
      const firstLabel = map.getStyle().layers.find((l) => l.type === 'symbol')?.id

      map.addSource('heat', { type: 'geojson', data: EMPTY })
      map.addLayer(
        {
          id: 'heat',
          type: 'fill',
          source: 'heat',
          paint: { 'fill-color': 'rgba(0,0,0,0)', 'fill-opacity': 0.6, 'fill-antialias': false },
        },
        firstLabel,
      )

      map.addSource('routes', { type: 'geojson', data: EMPTY })
      map.addLayer({
        id: 'routes-casing',
        type: 'line',
        source: 'routes',
        layout: { 'line-join': 'round', 'line-cap': 'round' },
        paint: { 'line-color': '#ffffff', 'line-width': 8 },
      })
      map.addLayer({
        id: 'routes',
        type: 'line',
        source: 'routes',
        layout: { 'line-join': 'round', 'line-cap': 'round' },
        paint: { 'line-color': '#64748b', 'line-width': 4 },
      })

      map.addSource('samples', { type: 'geojson', data: EMPTY })
      map.addLayer({
        id: 'samples',
        type: 'circle',
        source: 'samples',
        paint: {
          'circle-color': ['get', 'color'],
          'circle-radius': 5,
          'circle-stroke-color': '#ffffff',
          'circle-stroke-width': 1.5,
        },
      })

      const popup = new Popup({ closeButton: false, closeOnClick: false, offset: 10 })
      map.on('mouseenter', 'samples', (e: MapLayerMouseEvent) => {
        const feature = e.features?.[0]
        if (!feature || feature.geometry.type !== 'Point') return
        map.getCanvas().style.cursor = 'pointer'
        const sample = feature.properties.sample as Sample
        popup
          .setLngLat(feature.geometry.coordinates as [number, number])
          .setHTML(popupHtml(feature.properties.route, sample))
          .addTo(map)
      })
      map.on('mouseleave', 'samples', () => {
        map.getCanvas().style.cursor = ''
        popup.remove()
      })
      // A click (or a tap on a phone) keeps the details open.
      map.on('click', 'samples', (e: MapLayerMouseEvent) => {
        const feature = e.features?.[0]
        if (!feature || feature.geometry.type !== 'Point') return
        popup.remove()
        new Popup({ offset: 10 })
          .setLngLat(feature.geometry.coordinates as [number, number])
          .setHTML(popupHtml(feature.properties.route, feature.properties.sample as Sample))
          .addTo(map)
      })
      map.on('click', 'routes', (e: MapLayerMouseEvent) => {
        const id = e.features?.[0]?.properties.id
        if (id) selectRoute(id)
      })
      map.on('mouseenter', 'routes', () => (map.getCanvas().style.cursor = 'pointer'))
      map.on('mouseleave', 'routes', () => (map.getCanvas().style.cursor = ''))

      setReady(true)
    })

    return () => {
      map.remove()
      mapRef.current = null
    }
  }, [webgl2])

  // New plan: replace the data and frame the routes.
  useEffect(() => {
    const map = mapRef.current
    if (!ready || !map) return

    for (const ref of [trucksRef, labelsRef, endpointsRef]) {
      ref.current.forEach((m) => m.remove())
      ref.current = []
    }
    if (!plan) {
      for (const id of ['heat', 'routes', 'samples']) (map.getSource(id) as GeoJSONSource).setData(EMPTY)
      return
    }

    ;(map.getSource('heat') as GeoJSONSource).setData(heatFeatures(plan.heatmap))
    ;(map.getSource('routes') as GeoJSONSource).setData({
      type: 'FeatureCollection',
      features: plan.routes.map((r) => ({
        type: 'Feature',
        properties: { id: r.id },
        geometry: { type: 'LineString', coordinates: r.path },
      })),
    })
    ;(map.getSource('samples') as GeoJSONSource).setData({
      type: 'FeatureCollection',
      features: plan.routes.flatMap((r) =>
        r.samples.map((s) => ({
          type: 'Feature' as const,
          properties: { route: r.id, color: LEVEL_COLORS[s.level], sample: s },
          geometry: { type: 'Point' as const, coordinates: [s.lon, s.lat] },
        })),
      ),
    })

    trucksRef.current = plan.routes.map((r) =>
      new Marker({ element: markerElement(r.id, `Route ${r.id} truck at this hour`) })
        .setLngLat(r.path[0])
        .addTo(map),
    )
    // A label part-way along each route, where the routes have usually split apart.
    labelsRef.current = plan.routes.map((r) => {
      const hours = Math.floor(r.duration_s / 3600)
      const minutes = Math.round((r.duration_s % 3600) / 60)
      const el = markerElement(`${r.id} · ${hours} h ${minutes} m`, `Select route ${r.id}`)
      el.addEventListener('click', () => selectRoute(r.id))
      return new Marker({ element: el }).setLngLat(positionAt(r, r.duration_s * 0.45)).addTo(map)
    })
    const first = plan.routes[0].path
    endpointsRef.current = [
      new Marker({
        element: endpointElement('size-3.5 rounded-full border-[3px] border-slate-900 bg-white', 'Origin'),
      }).setLngLat(first[0]),
      new Marker({
        element: endpointElement('size-3.5 rounded-full border-2 border-white bg-slate-900', 'Destination'),
      }).setLngLat(first[first.length - 1]),
    ].map((m) => m.addTo(map))

    const bounds = new LngLatBounds()
    plan.routes.forEach((r) => r.path.forEach((p) => bounds.extend(p)))
    map.fitBounds(bounds, { padding: { top: 60, bottom: 160, left: 60, right: 60 }, duration: 600 })
  }, [ready, plan])

  // Selected route on top and in colour, the others muted.
  useEffect(() => {
    const map = mapRef.current
    if (!ready || !map) return
    const isSelected: ExpressionSpecification = ['==', ['get', 'id'], selectedId]
    const onSelected: ExpressionSpecification = ['==', ['get', 'route'], selectedId]
    map.setPaintProperty('routes', 'line-color', ['case', isSelected, '#1d4ed8', '#94a3b8'])
    map.setPaintProperty('routes', 'line-width', ['case', isSelected, 5, 3])
    map.setLayoutProperty('routes', 'line-sort-key', ['case', isSelected, 1, 0])
    map.setLayoutProperty('routes-casing', 'line-sort-key', ['case', isSelected, 1, 0])
    map.setPaintProperty('samples', 'circle-opacity', ['case', onSelected, 1, 0.35])
    map.setPaintProperty('samples', 'circle-stroke-opacity', ['case', onSelected, 1, 0.35])
    map.setPaintProperty('samples', 'circle-radius', ['case', onSelected, 5.5, 3.5])
    map.setLayoutProperty('samples', 'circle-sort-key', ['case', onSelected, 1, 0])
    plan?.routes.forEach((r, i) => {
      const selected = r.id === selectedId
      const truck = trucksRef.current[i]?.getElement()
      const label = labelsRef.current[i]?.getElement()
      if (truck?.firstElementChild) {
        truck.firstElementChild.className = selected ? TRUCK_SELECTED : TRUCK_OTHER
        truck.style.zIndex = selected ? '3' : '2'
      }
      if (label?.firstElementChild) {
        label.firstElementChild.className = selected ? LABEL_SELECTED : LABEL_OTHER
        label.style.zIndex = selected ? '1' : '0'
      }
    })
  }, [ready, selectedId, plan])

  // Slider and variable only swap one paint expression; the data stays put.
  useEffect(() => {
    const map = mapRef.current
    if (!ready || !map) return
    map.setPaintProperty('heat', 'fill-color', heatColor(heatVariable, heatHour))
    map.setLayoutProperty('heat', 'visibility', showHeat ? 'visible' : 'none')
  }, [ready, heatVariable, heatHour, showHeat])

  // Move each truck to where it would be at the slider's hour.
  useEffect(() => {
    if (!plan) return
    const seconds = plan.heatmap.start + heatHour * 3600 - plan.departure
    plan.routes.forEach((r, i) => trucksRef.current[i]?.setLngLat(positionAt(r, seconds)))
  }, [plan, heatHour, ready])

  return (
    <div
      ref={containerRef}
      role="region"
      aria-label="Map of the routes, checkpoints and weather. The same data is in the checkpoint table."
      className="relative h-full w-full"
    >
      {!webgl2 && (
        <p className="p-6 text-sm text-red-700">The map needs WebGL2, which this browser does not support.</p>
      )}
      {webgl2 && !plan && (
        <p className="pointer-events-none absolute inset-x-0 top-6 z-10 text-center text-sm text-slate-600">
          Choose an origin and destination to see routes and weather.
        </p>
      )}
    </div>
  )
}
