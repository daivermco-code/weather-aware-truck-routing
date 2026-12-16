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
import { useEffect, useRef, useState } from 'react'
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

function truckElement(id: string) {
  const el = document.createElement('div')
  el.className =
    'grid size-7 place-items-center rounded-full border-2 border-white bg-slate-900 text-xs font-bold text-white shadow-md'
  el.textContent = id
  el.title = `Route ${id} truck position`
  return el
}

export default function TripMap({ plan, selectedId, heatVariable, heatHour, showHeat, onSelect }: Props) {
  const containerRef = useRef<HTMLDivElement>(null)
  const mapRef = useRef<MapLibreMap | null>(null)
  const trucksRef = useRef<Marker[]>([])
  const onSelectRef = useRef(onSelect)
  const [ready, setReady] = useState(false)
  const [webgl2] = useState(() => Boolean(document.createElement('canvas').getContext('webgl2')))

  useEffect(() => {
    onSelectRef.current = onSelect
  }, [onSelect])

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
      map.on('click', 'routes', (e: MapLayerMouseEvent) => {
        const id = e.features?.[0]?.properties.id
        if (id) onSelectRef.current(id)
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

    trucksRef.current.forEach((m) => m.remove())
    trucksRef.current = []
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
      new Marker({ element: truckElement(r.id) }).setLngLat(r.path[0]).addTo(map),
    )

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
    trucksRef.current.forEach((m, i) => {
      m.getElement().style.opacity = plan?.routes[i]?.id === selectedId ? '1' : '0.55'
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
    <div ref={containerRef} className="h-full w-full">
      {!webgl2 && (
        <p className="p-6 text-sm text-red-700">The map needs WebGL2, which this browser does not support.</p>
      )}
    </div>
  )
}
