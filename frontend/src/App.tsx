import { lazy, Suspense, useCallback, useRef, useState } from 'react'
import { planTrip, type Plan, type TripRequest } from './api'
import HeatControls from './components/HeatControls'
import MapErrorBoundary from './components/MapErrorBoundary'
import RouteList, { LevelLegend, SampleTable } from './components/RouteList'
import TripForm from './components/TripForm'
import type { HeatVariable } from './heat'

// MapLibre is most of the bundle; loading it separately lets the form show first.
const TripMap = lazy(() => import('./components/TripMap'))

export default function App() {
  const [plan, setPlan] = useState<Plan | null>(null)
  const [selectedId, setSelectedId] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [heatVariable, setHeatVariable] = useState<HeatVariable>('risk')
  const [heatHour, setHeatHour] = useState(0)
  const [showHeat, setShowHeat] = useState(true)
  const lastTrip = useRef<TripRequest | null>(null)
  const pending = useRef<AbortController | null>(null)

  const run = useCallback(async (trip: TripRequest) => {
    pending.current?.abort()
    const controller = new AbortController()
    pending.current = controller
    lastTrip.current = trip
    setLoading(true)
    setError('')
    try {
      const result = await planTrip(trip, controller.signal)
      setPlan(result)
      setSelectedId(result.recommended)
      setHeatHour(0)
    } catch (e) {
      if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'Something went wrong.')
    } finally {
      if (pending.current === controller) setLoading(false)
    }
  }, [])

  const changeInterval = useCallback(
    (intervalMi: number) => {
      if (lastTrip.current) run({ ...lastTrip.current, intervalMi })
    },
    [run],
  )

  const selected = plan?.routes.find((r) => r.id === selectedId)
  const recommended = plan?.routes.find((r) => r.recommended)

  return (
    <div className="flex h-full flex-col md:flex-row">
      <aside className="flex w-full shrink-0 flex-col border-slate-200 bg-slate-50 md:h-full md:w-[400px] md:overflow-y-auto md:border-r">
        <header className="px-5 pt-5">
          <h1 className="text-lg font-semibold tracking-tight">Weather-Aware Truck Routing</h1>
          <p className="mt-0.5 text-xs text-slate-600">
            Three routes, checked against the forecast for the hour the truck reaches each point.
          </p>
        </header>

        <section className="px-5 py-4">
          <TripForm loading={loading} onSubmit={run} onIntervalChange={changeInterval} />
          <p role="status" className="sr-only">
            {loading
              ? 'Checking routes and weather'
              : recommended
                ? `Routes ready. Take route ${recommended.id}.`
                : ''}
          </p>
          {error && (
            <p role="alert" className="mt-3 rounded-md bg-red-50 px-3 py-2 text-sm text-red-800">
              {error}
            </p>
          )}
        </section>

        {plan && recommended && (
          <section className={`space-y-3 px-5 pb-6 transition-opacity ${loading ? 'opacity-50' : ''}`}>
            <div className="rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-900">
              <span className="font-semibold">Take route {recommended.id}.</span> {plan.why}.
            </div>
            <LevelLegend />
            <RouteList plan={plan} selectedId={selectedId} onSelect={setSelectedId} />
            {selected && (
              <div>
                <h2 className="mb-1.5 text-xs font-medium text-slate-600">
                  Route {selected.id} checkpoints, every {plan.interval_mi} mi
                </h2>
                <p className="mb-1.5 text-xs text-slate-600">
                  Hover or tap a dot on the map for the same details.
                </p>
                <SampleTable route={selected} />
              </div>
            )}
            {plan.routes.some((r) => r.source === 'osrm') && (
              <p className="text-xs text-slate-600">
                This trip is longer than the truck router allows, so routes come from OSRM&apos;s car profile.
              </p>
            )}
          </section>
        )}
      </aside>

      <main className="flex flex-1 flex-col md:relative md:h-full">
        <div className="relative h-[65vh] min-h-[380px] md:h-full">
          <MapErrorBoundary>
            <Suspense fallback={<div className="h-full w-full bg-slate-200" />}>
              <TripMap
                plan={plan}
                selectedId={selectedId}
                heatVariable={heatVariable}
                heatHour={heatHour}
                showHeat={showHeat}
                onSelect={setSelectedId}
              />
            </Suspense>
          </MapErrorBoundary>
          {loading && !plan && (
            <div className="absolute inset-0 grid place-items-center bg-white/40 text-sm font-medium text-slate-700">
              Checking routes and weather…
            </div>
          )}
        </div>
        {/* Below the map on phones, floating over it on wider screens. */}
        {plan && (
          <div className="p-3 md:absolute md:bottom-3 md:left-3 md:w-[480px] md:p-0">
            <HeatControls
              start={plan.heatmap.start}
              maxHour={plan.heatmap.hours - 1}
              hour={heatHour}
              variable={heatVariable}
              visible={showHeat}
              onHour={setHeatHour}
              onVariable={setHeatVariable}
              onVisible={setShowHeat}
            />
          </div>
        )}
      </main>
    </div>
  )
}
