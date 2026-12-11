// The soft edge of a generated city's ground: a square that is clear in the middle and the plain ground
// colour at its border, laid over the ground cover so land use, parks and water melt into the ground instead
// of ending on a straight line. Streets, markings and buildings are above it.

/** where the fade starts, as a share of the city's extent (its longer side) from the middle: about the detail window's edge */
export const CLEAR_HALF_SHARE = 0.4
/** metres from where it starts to where it is all ground colour */
export const FADE_WIDTH_M = 240

export interface EdgeFade {
  /** half the side of the fade square, metres */
  half: number
  /** the share of `half` that is left clear */
  clearShare: number
}

export function edgeFade(size: number): EdgeFade {
  const clear = CLEAR_HALF_SHARE * size
  const half = clear + FADE_WIDTH_M
  return { half, clearShare: clear / half }
}

/** The alpha (0 clear, 1 ground colour) at `t`, the share of the way from the middle (0) to the border (1). */
export function fadeAlpha(t: number, clearShare: number): number {
  if (t <= clearShare) return 0
  const k = Math.min(1, (t - clearShare) / (1 - clearShare))
  return k * k * (3 - 2 * k)
}
