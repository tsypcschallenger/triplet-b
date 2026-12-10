import type { BlockRect } from './cityLayout'

// The sky, haze and reach of the view over a generated city, all worked out from how big the city is.
// The haze starts beyond the farthest the camera is allowed to be from the city, so the city itself is
// clear; the ground reaches past where the haze is complete, so its edge is never seen.

export const HORIZON_COLOUR = '#dde7ee'
export const ZENITH_COLOUR = '#6aa5d6'

const MIN_SIZE_M = 500

export interface Atmosphere {
  /** the longer side of the city's extent, at least 500 m */
  size: number
  /** the farthest the orbit camera may be from the city's centre */
  maxDistance: number
  fogNear: number
  fogFar: number
  /** camera far plane: the sky sphere and the last of the haze fit inside */
  far: number
  /** half the side of the ground square */
  groundHalf: number
}

export function atmosphere(area: BlockRect): Atmosphere {
  const size = Math.max(MIN_SIZE_M, area.maxX - area.minX, area.maxY - area.minY)
  const maxDistance = 1.5 * size
  const fogNear = 2 * size
  const fogFar = 4.5 * size
  return { size, maxDistance, fogNear, fogFar, far: fogFar * 1.1, groundHalf: fogFar + maxDistance + size / 2 }
}
