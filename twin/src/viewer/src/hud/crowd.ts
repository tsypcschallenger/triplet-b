import type { CityParams } from '../api/twinApi'
import type { CityMap } from '../recording/types'

/** The two-block map's fixed limits (twin/world/scenarios.py), used when the map names none. */
export const FIXED_MAX = { cars: 47, pedestrians: 100 }

/** The largest value of the cars or the people slider: the city's own limit, or the two-block map's. */
export function crowdMax(map: Pick<CityMap, 'crowd'>, key: keyof CityParams): number | null {
  if (key !== 'cars' && key !== 'pedestrians') return null
  const crowd = map.crowd
  if (!crowd) return FIXED_MAX[key]
  return key === 'cars' ? crowd.max_cars : crowd.max_pedestrians
}

/** Residents of the area with thousands separated: "7,990"; a figure of this size is never exact, so it is rounded to tens. */
export function residentsText(residents: number): string {
  return (Math.round(residents / 10) * 10).toLocaleString('en-US')
}

/** The sentence under the people slider: how many residents the area has and how many each simulated person stands for. */
export function residentsLine(map: Pick<CityMap, 'population' | 'crowd'>, pedestrians: number): string | null {
  const residents = map.population?.residents
  if (!residents) return null
  const year = map.population?.year
  const per = pedestrians > 0 ? Math.max(1, Math.round(residents / pedestrians)) : null
  const base = `About ${residentsText(residents)} people live in this area${year ? ` (${year})` : ''}.`
  return per === null ? base : `${base} Each walker stands for about ${per}.`
}
