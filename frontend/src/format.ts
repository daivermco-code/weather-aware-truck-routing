import type { Level } from './api'

export const LEVELS: Level[] = ['Low', 'Moderate', 'High', 'Severe', 'No Travel']

export const LEVEL_COLORS: Record<Level, string> = {
  Low: '#22c55e',
  Moderate: '#eab308',
  High: '#f97316',
  Severe: '#dc2626',
  'No Travel': '#a21caf',
}

// The UI is in English, so times are too; the time zone is still the browser's.
const clock = new Intl.DateTimeFormat('en-US', { weekday: 'short', hour: 'numeric', minute: '2-digit' })
const zone = new Intl.DateTimeFormat('en-US', { timeZoneName: 'short' })

export function formatTime(unixSeconds: number) {
  return clock.format(new Date(unixSeconds * 1000))
}

export function timeZoneName() {
  return zone.formatToParts(new Date()).find((p) => p.type === 'timeZoneName')?.value ?? ''
}

export function formatDuration(seconds: number) {
  const h = Math.floor(seconds / 3600)
  const m = Math.round((seconds % 3600) / 60)
  return h ? `${h} h ${m} min` : `${m} min`
}

export function formatMiles(miles: number) {
  return `${Math.round(miles).toLocaleString('en-US')} mi`
}
