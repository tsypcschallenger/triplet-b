import type { BuildingData } from '../recording/types'
import { footprintArea, isBoxFootprint, outline } from '../scene/footprint'

/** 125.4 -> "02:05": simulated time as a clock. */
export function clockText(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds))
  const mm = String(Math.floor(whole / 60)).padStart(2, '0')
  const ss = String(whole % 60).padStart(2, '0')
  return `${mm}:${ss}`
}

/** 0.5 -> "0.5x", 2 -> "2x". */
export function speedText(rate: number): string {
  return `${Number.isInteger(rate) ? rate : rate.toString()}x`
}

type Sized = Pick<BuildingData, 'x' | 'y' | 'width' | 'depth' | 'height' | 'footprint'>

/** "12 by 14 m" for a box building; "420 m² footprint" for any other outline. */
export function footprintText(b: Sized): string {
  if (isBoxFootprint(b)) return `${b.width.toFixed(0)} by ${b.depth.toFixed(0)} m`
  return `${Math.round(footprintArea(outline(b)))} m² footprint`
}

/** "12 by 14 m, 11 m tall" for a box building; "420 m² footprint, 11 m tall" for any other outline. */
export function buildingSize(b: Sized): string {
  return `${footprintText(b)}, ${b.height.toFixed(0)} m tall`
}

const HEIGHT_SOURCES: Record<string, string> = {
  data: 'from the map data',
  floors: 'from its floors',
  guess: 'estimated',
}

/** "Height: 9.6 m (estimated)"; just the height when the source is not known. */
export function heightText(b: Pick<BuildingData, 'height' | 'height_source'>): string {
  const source = b.height_source ? HEIGHT_SOURCES[b.height_source] : undefined
  return `Height: ${b.height.toFixed(1)} m${source ? ` (${source})` : ''}`
}
