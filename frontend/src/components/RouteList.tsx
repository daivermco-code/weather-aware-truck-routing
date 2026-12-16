import { memo } from 'react'
import type { Plan, RouteOption } from '../api'
import { LEVEL_COLORS, LEVELS, formatDuration, formatMiles, formatTime } from '../format'

function RiskBar({ route }: { route: RouteOption }) {
  const total = route.samples[route.samples.length - 1]?.mile || 1
  return (
    <div className="flex h-2 overflow-hidden rounded-full bg-slate-200" aria-hidden>
      {route.samples.map((s, i) => {
        const next = route.samples[i + 1]
        const prev = route.samples[i - 1]
        const from = prev ? (prev.mile + s.mile) / 2 : 0
        const to = next ? (s.mile + next.mile) / 2 : s.mile
        return (
          <div
            key={s.mile}
            style={{ width: `${((to - from) / total) * 100}%`, background: LEVEL_COLORS[s.level] }}
          />
        )
      })}
    </div>
  )
}

function Stat({ label, value, warn }: { label: string; value: string; warn?: boolean }) {
  return (
    <div>
      <dt className="text-[11px] text-slate-600">{label}</dt>
      <dd className={`font-semibold tabular-nums ${warn ? 'text-red-700' : 'text-slate-900'}`}>{value}</dd>
    </div>
  )
}

interface Props {
  plan: Plan
  selectedId: string
  onSelect: (id: string) => void
}

function RouteList({ plan, selectedId, onSelect }: Props) {
  return (
    <div className="space-y-2">
      {plan.routes.map((route) => {
        const s = route.summary
        const selected = route.id === selectedId
        return (
          <div
            key={route.id}
            className={`relative rounded-lg border bg-white p-3 transition has-focus-visible:ring-2 has-focus-visible:ring-blue-500 ${
              selected ? 'border-slate-900 ring-1 ring-slate-900' : 'border-slate-200 hover:border-slate-400'
            }`}
          >
            <div className="flex items-center gap-2">
              {/* The button's ::after covers the card, so the whole card is clickable. */}
              <button
                type="button"
                onClick={() => onSelect(route.id)}
                aria-pressed={selected}
                className="flex min-w-0 flex-1 items-center gap-2 text-left outline-none after:absolute after:inset-0 after:rounded-lg"
              >
                <span className="grid size-6 shrink-0 place-items-center rounded-full bg-slate-900 text-xs font-bold text-white">
                  <span className="sr-only">Route </span>
                  {route.id}
                </span>
                <span className="truncate text-sm font-medium">
                  {route.name ? `via ${route.name}` : `Route ${route.id}`}
                </span>
              </button>
              {route.recommended && (
                <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">
                  Recommended
                </span>
              )}
            </div>

            <p className="mt-1 text-xs text-slate-600">
              {formatMiles(route.distance_mi)} · {formatDuration(route.duration_s)} · arrives{' '}
              {formatTime(plan.departure + route.duration_s)}
            </p>

            <div className="mt-2">
              <RiskBar route={route} />
            </div>

            <dl className="mt-2 flex gap-5 text-xs">
              {s.no_travel_miles > 0 && (
                <Stat label="No Travel" value={formatMiles(s.no_travel_miles)} warn />
              )}
              <Stat label="Severe" value={formatMiles(s.severe_miles)} warn={s.severe_miles > 0} />
              <Stat label="High" value={formatMiles(s.high_miles)} />
              <Stat label="Moderate" value={formatMiles(s.miles_by_level.Moderate)} />
              <Stat label="Avg risk (0–4)" value={s.average_risk.toFixed(2)} />
            </dl>
          </div>
        )
      })}
    </div>
  )
}

export default memo(RouteList)

export const SampleTable = memo(function SampleTable({ route }: { route: RouteOption }) {
  return (
    <div className="overflow-hidden rounded-lg border border-slate-200 bg-white">
      <div className="max-h-72 overflow-auto">
        <table className="w-full text-xs tabular-nums">
          <caption className="sr-only">Checkpoints on route {route.id}</caption>
          <thead className="sticky top-0 bg-slate-50 text-left text-slate-500">
            <tr>
              <th scope="col" className="px-2 py-1.5 font-medium">
                Mile
              </th>
              <th scope="col" className="px-2 py-1.5 font-medium">
                ETA
              </th>
              <th scope="col" className="px-2 py-1.5 font-medium">
                Wind
              </th>
              <th scope="col" className="px-2 py-1.5 font-medium">
                Rain
              </th>
              <th scope="col" className="px-2 py-1.5 font-medium">
                Snow
              </th>
              <th scope="col" className="px-2 py-1.5 font-medium">
                Risk
              </th>
            </tr>
          </thead>
          <tbody>
            {route.samples.map((s) => (
              <tr key={s.mile} className="border-t border-slate-100">
                <td className="px-2 py-1">{Math.round(s.mile)}</td>
                <td className="px-2 py-1 whitespace-nowrap">{formatTime(s.eta)}</td>
                <td className="px-2 py-1 whitespace-nowrap">{Math.round(s.wind_mph)} mph</td>
                <td className="px-2 py-1">{s.rain_in_hr.toFixed(2)}"</td>
                <td className="px-2 py-1">{s.snow_in_hr.toFixed(2)}"</td>
                <td className="px-2 py-1">
                  <span className="inline-flex items-center gap-1 whitespace-nowrap">
                    <span className="size-2 rounded-full" style={{ background: LEVEL_COLORS[s.level] }} />
                    {s.level}
                    {s.cause && <span className="text-slate-500">· {s.cause}</span>}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
})

export function LevelLegend() {
  return (
    <ul className="flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-slate-600">
      {LEVELS.map((level) => (
        <li key={level} className="flex items-center gap-1">
          <span className="size-2.5 rounded-full" style={{ background: LEVEL_COLORS[level] }} />
          {level}
        </li>
      ))}
    </ul>
  )
}
