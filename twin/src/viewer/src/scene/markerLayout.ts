// Where the badges over accidents and callers go so they do not sit on top of each other, and how much
// each one says at a given camera distance. Pure functions, no scene needed.

export interface Spot {
  id: string
  x: number
  y: number
}

/** Markers closer together than this (metres, in the plane) are stacked. */
export const STACK_RADIUS_M = 4
/** How far up the screen each stacked marker is lifted, pixels. */
export const STACK_STEP_PX = 22

/**
 * For every marker, its place in its stack: 0 for the first of a group of markers within `radius` metres
 * of each other (measured from the group's first marker, taken in id order), then 1, 2, 3...
 * The same markers always stack the same way, whatever order they come in.
 */
export function stackMarkers(spots: readonly Spot[], radius = STACK_RADIUS_M): Map<string, number> {
  const sorted = [...spots].sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0))
  const anchors: { spot: Spot; count: number }[] = []
  const out = new Map<string, number>()
  for (const s of sorted) {
    const group = anchors.find((g) => Math.hypot(g.spot.x - s.x, g.spot.y - s.y) <= radius)
    if (group) out.set(s.id, group.count++)
    else {
      anchors.push({ spot: s, count: 1 })
      out.set(s.id, 0)
    }
  }
  return out
}

export type MarkerDetail = 'near' | 'mid' | 'far'

export const NEAR_M = 70
export const MID_M = 200

/** Full label up close, icon and number at a distance, a bare dot far away. */
export function markerDetail(distance: number): MarkerDetail {
  return distance <= NEAR_M ? 'near' : distance <= MID_M ? 'mid' : 'far'
}

/** A few words for an accident kind, for the compact marker. */
export function accidentShort(kind: string): string {
  switch (kind) {
    case 'car_pedestrian':
      return 'Pedestrian hit'
    case 'car_car':
      return 'Car crash'
    case 'flooded_car':
      return 'Car in flood'
    case 'trapped_pedestrian':
      return 'Trapped in flood'
    default:
      return 'Accident'
  }
}
