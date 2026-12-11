import type { BufferGeometry } from 'three'
import type { CityMap, GroundArea } from '../recording/types'
import { isGridMap } from './cityLayout'
import { footprintArea, type Point } from './footprint'
import { COVER_Y } from './layers'
import { MeshBuilder } from './meshBuilder'

export type GroundKind = GroundArea['kind']

/** What each kind of ground looks like from above. */
export const GROUND_COLOURS: Record<GroundKind, string> = {
  water: '#5aa9d6',
  park: '#6fbf5d',
  wood: '#4f9a55',
  grass: '#93c46d',
  farmland: '#c9d27a',
  sand: '#e6d8a8',
  residential: '#d3c7ae',
  commercial: '#c3c0ba',
  industrial: '#b8b6ae',
  institutional: '#d9cfae',
  other: '#c9cdb8',
}

const SAME_POINT_M = 0.01
const MIN_AREA_M2 = 1

export function groundColour(kind: string): string {
  return GROUND_COLOURS[kind as GroundKind] ?? GROUND_COLOURS.other
}

/** The polygon without repeated corners or a closing point, or null when it is not an area. */
export function groundOutline(points: [number, number][]): Point[] | null {
  const out: Point[] = []
  for (const p of points) {
    const last = out[out.length - 1]
    if (!last || Math.hypot(p[0] - last[0], p[1] - last[1]) > SAME_POINT_M) out.push([p[0], p[1]])
  }
  while (out.length > 1 && Math.hypot(out[0][0] - out[out.length - 1][0], out[0][1] - out[out.length - 1][1]) <= SAME_POINT_M) out.pop()
  return out.length >= 3 && footprintArea(out) >= MIN_AREA_M2 ? out : null
}

/** The ground areas of a generated city that can be drawn, in the order the data gives them (later ones over earlier ones). */
export function drawableGround(map: CityMap): { kind: GroundKind; outline: Point[] }[] {
  if (isGridMap(map)) return []
  const out: { kind: GroundKind; outline: Point[] }[] = []
  for (const area of map.ground ?? []) {
    const outline = groundOutline(area.outline)
    if (outline) out.push({ kind: area.kind, outline })
  }
  return out
}

/**
 * All ground areas in one geometry with a vertex colour per kind, the triangles in the data's order.
 * The mesh does not write depth, so a later triangle simply paints over an earlier one: the order of the
 * data decides, with no flicker where areas overlap. Null on the two-block map or when there is no ground data.
 */
export function groundCover(map: CityMap): BufferGeometry | null {
  const areas = drawableGround(map)
  if (areas.length === 0) return null
  const m = new MeshBuilder(false, true)
  for (const a of areas) {
    m.color.set(groundColour(a.kind))
    m.flat(a.outline, COVER_Y)
  }
  return m.toGeometry()
}
