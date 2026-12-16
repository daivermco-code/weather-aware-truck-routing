import type { FeatureCollection } from 'geojson'
import type { ExpressionSpecification } from 'maplibre-gl'
import type { Heatmap } from './api'
import { LEVEL_COLORS } from './format'

export type HeatVariable = 'risk' | 'wind' | 'rain' | 'snow'

interface Band {
  from: number
  color: string
  label: string
}

// Bands follow the risk tables, so the legend reads the same as the rules.
export const HEAT_BANDS: Record<HeatVariable, { title: string; bands: Band[] }> = {
  risk: {
    title: 'Risk for this load',
    bands: [
      { from: 0, color: 'rgba(34, 197, 94, 0.12)', label: 'Low' },
      { from: 1, color: LEVEL_COLORS.Moderate, label: 'Moderate' },
      { from: 2, color: LEVEL_COLORS.High, label: 'High' },
      { from: 3, color: LEVEL_COLORS.Severe, label: 'Severe' },
      { from: 4, color: LEVEL_COLORS['No Travel'], label: 'No Travel' },
    ],
  },
  wind: {
    title: 'Wind (mph)',
    bands: [
      { from: 0, color: 'rgba(148, 163, 184, 0.1)', label: '<15' },
      { from: 15, color: '#bae6fd', label: '15' },
      { from: 25, color: '#38bdf8', label: '25' },
      { from: 35, color: '#0369a1', label: '35' },
      { from: 45, color: '#1e3a8a', label: '45' },
      { from: 55, color: '#0f0a3c', label: '55+' },
    ],
  },
  rain: {
    title: 'Rain (in/hr)',
    bands: [
      { from: 0, color: 'rgba(0, 0, 0, 0)', label: '0' },
      { from: 0.01, color: '#bfdbfe', label: '0.01' },
      { from: 0.1, color: '#60a5fa', label: '0.10' },
      { from: 0.25, color: '#2563eb', label: '0.25' },
      { from: 0.5, color: '#1e3a8a', label: '0.50' },
      { from: 1.01, color: '#0b1029', label: '>1' },
    ],
  },
  snow: {
    title: 'Snow (in/hr)',
    bands: [
      { from: 0, color: 'rgba(0, 0, 0, 0)', label: '0' },
      { from: 0.05, color: '#ede9fe', label: '0.05' },
      { from: 0.5, color: '#c4b5fd', label: '0.5' },
      { from: 1, color: '#8b5cf6', label: '1' },
      { from: 2, color: '#6d28d9', label: '2' },
      { from: 3.01, color: '#3b0764', label: '>3' },
    ],
  },
}

const PREFIX: Record<HeatVariable, string> = { risk: 'r', wind: 'w', rain: 'p', snow: 's' }

/** One square per grid cell, with every hour of every variable as a property. */
export function heatFeatures(heat: Heatmap): FeatureCollection {
  const half = heat.cell_size / 2
  return {
    type: 'FeatureCollection',
    features: heat.cells.map(([lat, lon], i) => {
      const properties: Record<string, number> = {}
      for (let h = 0; h < heat.hours; h++) {
        properties[`r${h}`] = heat.risk[i][h]
        properties[`w${h}`] = heat.wind[i][h]
        properties[`p${h}`] = heat.rain[i][h]
        properties[`s${h}`] = heat.snow[i][h]
      }
      return {
        type: 'Feature',
        properties,
        geometry: {
          type: 'Polygon',
          coordinates: [
            [
              [lon - half, lat - half],
              [lon + half, lat - half],
              [lon + half, lat + half],
              [lon - half, lat + half],
              [lon - half, lat - half],
            ],
          ],
        },
      }
    }),
  }
}

/** Colour expression for one variable at one hour. Changing the hour only swaps this. */
export function heatColor(variable: HeatVariable, hour: number): ExpressionSpecification {
  const [first, ...rest] = HEAT_BANDS[variable].bands
  const stops = rest.flatMap((b) => [b.from, b.color])
  return ['step', ['get', `${PREFIX[variable]}${hour}`], first.color, ...stops] as ExpressionSpecification
}
