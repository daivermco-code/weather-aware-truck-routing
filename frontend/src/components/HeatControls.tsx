import { memo, useEffect, useState } from 'react'
import { formatTime } from '../format'
import { HEAT_BANDS, type HeatVariable } from '../heat'

const VARIABLES: { id: HeatVariable; label: string }[] = [
  { id: 'risk', label: 'Risk' },
  { id: 'wind', label: 'Wind' },
  { id: 'rain', label: 'Rain' },
  { id: 'snow', label: 'Snow' },
]

interface Props {
  start: number
  maxHour: number
  hour: number
  variable: HeatVariable
  visible: boolean
  onHour: (hour: number) => void
  onVariable: (variable: HeatVariable) => void
  onVisible: (visible: boolean) => void
}

function HeatControls({ start, maxHour, hour, variable, visible, onHour, onVariable, onVisible }: Props) {
  const [playing, setPlaying] = useState(false)

  useEffect(() => {
    if (!playing) return
    const timer = setInterval(() => onHour(hour >= maxHour ? 0 : hour + 1), 400)
    return () => clearInterval(timer)
  }, [playing, hour, maxHour, onHour])

  const { title, bands } = HEAT_BANDS[variable]

  return (
    <div className="rounded-xl border border-slate-200 bg-white/95 p-3 shadow-lg backdrop-blur">
      <div className="flex flex-wrap items-center gap-2">
        <div
          className="flex rounded-md border border-slate-300 p-0.5 text-xs"
          role="group"
          aria-label="Heatmap layer"
        >
          {VARIABLES.map((v) => (
            <button
              key={v.id}
              type="button"
              aria-pressed={variable === v.id}
              onClick={() => onVariable(v.id)}
              className={`rounded px-2.5 py-1 ${
                variable === v.id
                  ? 'bg-slate-900 font-medium text-white'
                  : 'text-slate-700 hover:bg-slate-100'
              }`}
            >
              {v.label}
            </button>
          ))}
        </div>
        <label className="ml-auto flex items-center gap-1.5 text-xs text-slate-600">
          <input
            type="checkbox"
            checked={visible}
            onChange={(e) => onVisible(e.target.checked)}
            className="size-4 accent-slate-900"
          />
          Heatmap
        </label>
      </div>

      <div className="mt-3 flex items-center gap-3">
        <button
          type="button"
          onClick={() => setPlaying((p) => !p)}
          aria-label={playing ? 'Pause' : 'Play forecast'}
          className="grid size-8 shrink-0 place-items-center rounded-full bg-slate-900 text-white hover:bg-slate-700"
        >
          {playing ? (
            <svg viewBox="0 0 16 16" className="size-3.5" fill="currentColor" aria-hidden>
              <rect x="3" y="2" width="3.5" height="12" rx="1" />
              <rect x="9.5" y="2" width="3.5" height="12" rx="1" />
            </svg>
          ) : (
            <svg viewBox="0 0 16 16" className="size-3.5" fill="currentColor" aria-hidden>
              <path d="M4 2.5v11a.5.5 0 0 0 .77.42l8.5-5.5a.5.5 0 0 0 0-.84l-8.5-5.5A.5.5 0 0 0 4 2.5Z" />
            </svg>
          )}
        </button>
        <div className="flex-1">
          <input
            type="range"
            min={0}
            max={maxHour}
            value={hour}
            onChange={(e) => onHour(e.target.valueAsNumber)}
            aria-label="Hours after departure"
            aria-valuetext={`${hour} hours after departure, ${formatTime(start + hour * 3600)}`}
            className="h-2 w-full cursor-pointer accent-slate-900"
          />
          <div className="flex justify-between text-[11px] text-slate-600" aria-hidden>
            <span>0 h</span>
            <span>{maxHour} h</span>
          </div>
        </div>
        <div className="w-24 shrink-0 text-right leading-tight tabular-nums">
          <div className="text-sm font-semibold">+{hour} h</div>
          <div className="text-xs text-slate-600">{formatTime(start + hour * 3600)}</div>
        </div>
      </div>

      <div className="mt-2 text-[11px] text-slate-600">
        <div className="mb-1 flex justify-between gap-2">
          <span className="font-medium text-slate-700">{title}</span>
          <span>Letters on the map show each truck at this hour.</span>
        </div>
        <div className="flex h-2 overflow-hidden rounded-sm border border-slate-300">
          {bands.map((b) => (
            <div key={b.from} className="flex-1" style={{ background: b.color }} />
          ))}
        </div>
        <div className="mt-0.5 flex text-[10px] leading-tight sm:text-[11px]">
          {bands.map((b) => (
            <div key={b.from} className="min-w-0 flex-1">
              {b.label}
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}

export default memo(HeatControls)
