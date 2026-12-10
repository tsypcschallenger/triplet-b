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

/** "12 by 14 m, 11 m tall" for a box building; "420 m² footprint, 11 m tall" for any other outline. */
export function buildingSize(b: Pick<BuildingData, 'x' | 'y' | 'width' | 'depth' | 'height' | 'footprint'>): string {
  const tall = `${b.height.toFixed(0)} m tall`
  if (isBoxFootprint(b)) return `${b.width.toFixed(0)} by ${b.depth.toFixed(0)} m, ${tall}`
  return `${Math.round(footprintArea(outline(b)))} m² footprint, ${tall}`
}
