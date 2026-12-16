import { useState, type FormEvent } from 'react'
import { searchPlaces, type Place, type TripRequest } from '../api'
import { timeZoneName } from '../format'
import PlaceInput from './PlaceInput'

const INTERVALS = [10, 25, 50]

function toInputValue(date: Date) {
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
  return local.toISOString().slice(0, 16)
}

function nextQuarterHour() {
  const d = new Date()
  d.setMinutes(Math.ceil((d.getMinutes() + 1) / 15) * 15, 0, 0)
  return d
}

async function resolve(place: Place | null, text: string) {
  if (place) return place
  const [first] = await searchPlaces(text)
  return first ?? null
}

interface Props {
  loading: boolean
  onSubmit: (trip: TripRequest) => void
  onIntervalChange: (intervalMi: number) => void
}

export default function TripForm({ loading, onSubmit, onIntervalChange }: Props) {
  const [origin, setOrigin] = useState<Place | null>(null)
  const [destination, setDestination] = useState<Place | null>(null)
  const [departure, setDeparture] = useState(() => toInputValue(nextQuarterHour()))
  const [loadLb, setLoadLb] = useState(42_000)
  const [intervalMi, setIntervalMi] = useState(25)
  const [error, setError] = useState('')
  const [resolving, setResolving] = useState(false)

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setError('')
    const form = new FormData(e.currentTarget)
    setResolving(true)
    let from: Place | null
    let to: Place | null
    try {
      ;[from, to] = await Promise.all([
        resolve(origin, String(form.get('origin') ?? '')),
        resolve(destination, String(form.get('destination') ?? '')),
      ])
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Address search failed.')
      return
    } finally {
      setResolving(false)
    }
    if (!from || !to) {
      setError('Pick the origin and destination from the suggestions.')
      return
    }
    setOrigin(from)
    setDestination(to)
    onSubmit({ origin: from, destination: to, departure: new Date(departure), loadLb, intervalMi })
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-3">
      <PlaceInput label="Origin" name="origin" placeholder="Dallas, TX" value={origin} onChange={setOrigin} />
      <PlaceInput
        label="Destination"
        name="destination"
        placeholder="Denver, CO"
        value={destination}
        onChange={setDestination}
      />

      <div className="grid grid-cols-[minmax(0,1fr)_8rem] gap-3">
        <label className="block">
          <span className="mb-1 block text-xs font-medium text-slate-600">Departure ({timeZoneName()})</span>
          <input
            type="datetime-local"
            required
            value={departure}
            onChange={(e) => setDeparture(e.target.value)}
            className="w-full min-w-0 rounded-md border border-slate-300 bg-white px-2 py-2 text-sm outline-none focus:border-slate-500 focus:ring-2 focus:ring-slate-200"
          />
        </label>
        <label className="block">
          <span className="mb-1 block text-xs font-medium text-slate-600">Cargo weight (lb)</span>
          <input
            type="number"
            required
            min={0}
            max={80000}
            step={500}
            value={loadLb}
            onChange={(e) => setLoadLb(e.target.valueAsNumber || 0)}
            className="w-full min-w-0 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm outline-none focus:border-slate-500 focus:ring-2 focus:ring-slate-200"
          />
        </label>
      </div>

      <fieldset>
        <legend className="mb-1 text-xs font-medium text-slate-600">Check weather every</legend>
        <div className="grid grid-cols-3 rounded-md border border-slate-300 bg-white p-0.5 text-sm">
          {INTERVALS.map((mi) => (
            <label
              key={mi}
              className={`cursor-pointer rounded py-1.5 text-center has-focus-visible:ring-2 has-focus-visible:ring-slate-300 ${
                intervalMi === mi
                  ? 'bg-slate-900 font-medium text-white'
                  : 'text-slate-700 hover:bg-slate-100'
              }`}
            >
              <input
                type="radio"
                name="interval"
                value={mi}
                checked={intervalMi === mi}
                onChange={() => {
                  setIntervalMi(mi)
                  onIntervalChange(mi)
                }}
                className="sr-only"
              />
              {mi} mi
            </label>
          ))}
        </div>
      </fieldset>

      {error && (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      )}

      <button
        type="submit"
        disabled={loading || resolving}
        className="w-full rounded-md bg-slate-900 py-2.5 text-sm font-semibold text-white hover:bg-slate-800 disabled:cursor-wait disabled:opacity-70"
      >
        {loading ? 'Checking routes and weather…' : 'Find routes'}
      </button>
    </form>
  )
}
