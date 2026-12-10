import type { CityMap } from '../recording/types'
import { edgeIndex, isGridMap, streets, streetSides } from './cityLayout'
import { drawableGround } from './groundCover'
import { outline, type Point } from './footprint'

// Where the trees of a generated city stand: scattered in parks and woods, and in a row along the sidewalks of
// residential streets. Everything is worked out from the map alone with a seeded generator, so a city has the
// same trees every time. Never on asphalt, never inside a building. None on the two-block map.

export const MAX_TREES = 2500
/** metres of ground per tree: a park is airy, a wood is dense */
const AREA_PER_TREE: Record<string, number> = { park: 420, wood: 110 }
const ROW_SPACING_M = 25
/** a street's own ends are junctions: no tree there */
const ROW_END_GAP_M = 10
const MIN_SIDEWALK_M = 2
const ROW_STREETS = new Set(['residential', 'living_street', 'unclassified', 'tertiary'])
const CELL_M = 40

export type TreeKind = 'broadleaf' | 'conifer'

export interface TreeSpot {
  x: number
  y: number
  kind: TreeKind
  /** 0.8 to 1.25 */
  scale: number
  /** 0 to 1, for a little variety in colour */
  tint: number
}

/** mulberry32: a small seeded generator, 0 to 1 */
export function seeded(seed: number): () => number {
  let a = seed >>> 0
  return () => {
    a = (a + 0x6d2b79f5) >>> 0
    let t = a
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

/** Whether (x, y) is inside the polygon (even-odd). */
export function pointInPolygon(x: number, y: number, poly: Point[]): boolean {
  let inside = false
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i]
    const [xj, yj] = poly[j]
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside
  }
  return inside
}

function bbox(poly: Point[]): [number, number, number, number] {
  let x0 = Infinity
  let y0 = Infinity
  let x1 = -Infinity
  let y1 = -Infinity
  for (const [x, y] of poly) {
    x0 = Math.min(x0, x)
    y0 = Math.min(y0, y)
    x1 = Math.max(x1, x)
    y1 = Math.max(y1, y)
  }
  return [x0, y0, x1, y1]
}

/** Buckets of shapes by the cells their bounding boxes touch, for asking what is near a point. */
class CellIndex<T> {
  private cells = new Map<string, T[]>()
  add(item: T, [x0, y0, x1, y1]: [number, number, number, number]) {
    for (let i = Math.floor(x0 / CELL_M); i <= Math.floor(x1 / CELL_M); i++) {
      for (let j = Math.floor(y0 / CELL_M); j <= Math.floor(y1 / CELL_M); j++) {
        const key = `${i},${j}`
        const list = this.cells.get(key)
        if (list) list.push(item)
        else this.cells.set(key, [item])
      }
    }
  }
  near(x: number, y: number): T[] {
    return this.cells.get(`${Math.floor(x / CELL_M)},${Math.floor(y / CELL_M)}`) ?? []
  }
}

interface Road {
  ax: number
  ay: number
  bx: number
  by: number
  /** half widths from the centreline: the kerb (asphalt) and the building line */
  kerb: number
  outer: number
}

function distanceToSegment(x: number, y: number, r: Road): number {
  const dx = r.bx - r.ax
  const dy = r.by - r.ay
  const len2 = dx * dx + dy * dy
  const t = len2 === 0 ? 0 : Math.max(0, Math.min(1, ((x - r.ax) * dx + (y - r.ay) * dy) / len2))
  return Math.hypot(x - (r.ax + t * dx), y - (r.ay + t * dy))
}

/** What is already there: building footprints and streets, to keep trees off them. */
export class Obstacles {
  private readonly buildings = new CellIndex<Point[]>()
  private readonly roads = new CellIndex<Road>()

  constructor(map: CityMap) {
    for (const b of map.buildings ?? []) {
      const poly = outline(b)
      this.buildings.add(poly, bbox(poly))
    }
    const edges = edgeIndex(map)
    for (const st of streets(map)) {
      const s = streetSides(edges, map.profile, st)
      const kerb = Math.max(s.kerbLeft, s.kerbRight)
      const outer = Math.max(s.outerLeft, s.outerRight)
      const road = { ax: st.a.x, ay: st.a.y, bx: st.b.x, by: st.b.y, kerb, outer }
      const [x0, y0, x1, y1] = bbox([[st.a.x, st.a.y], [st.b.x, st.b.y]])
      this.roads.add(road, [x0 - outer, y0 - outer, x1 + outer, y1 + outer])
    }
  }

  inBuilding(x: number, y: number): boolean {
    return this.buildings.near(x, y).some((poly) => pointInPolygon(x, y, poly))
  }

  /** within `reach` of a street's asphalt (reach 0: on it), or of its sidewalks when `sidewalks` */
  onRoad(x: number, y: number, sidewalks: boolean, reach = 0): boolean {
    return this.roads.near(x, y).some((r) => distanceToSegment(x, y, r) < (sidewalks ? r.outer : r.kerb) + reach)
  }
}

function inParks(map: CityMap, obstacles: Obstacles): TreeSpot[] {
  const out: TreeSpot[] = []
  drawableGround(map).forEach((area, index) => {
    const per = AREA_PER_TREE[area.kind]
    if (!per) return
    const rand = seeded(index * 7919 + 17)
    const [x0, y0, x1, y1] = bbox(area.outline)
    const step = Math.sqrt(per)
    for (let gx = x0 + step / 2; gx < x1; gx += step) {
      for (let gy = y0 + step / 2; gy < y1; gy += step) {
        // always draw the same numbers per cell, so a rejected cell does not shift the others
        const jx = (rand() - 0.5) * step * 0.8
        const jy = (rand() - 0.5) * step * 0.8
        const scale = 0.8 + rand() * 0.45
        const tint = rand()
        const x = gx + jx
        const y = gy + jy
        if (!pointInPolygon(x, y, area.outline)) continue
        if (obstacles.inBuilding(x, y) || obstacles.onRoad(x, y, true, 1)) continue
        out.push({ x, y, kind: area.kind === 'wood' ? 'conifer' : 'broadleaf', scale, tint })
      }
    }
  })
  return out
}

function alongStreets(map: CityMap, obstacles: Obstacles): TreeSpot[] {
  const out: TreeSpot[] = []
  const edges = edgeIndex(map)
  streets(map).forEach((st, index) => {
    const edge = edges.get(`${st.a.id}-${st.b.id}`) ?? edges.get(`${st.b.id}-${st.a.id}`)
    if (!edge?.highway || !ROW_STREETS.has(edge.highway)) return
    const s = streetSides(edges, map.profile, st)
    const sidewalk = s.outerRight - s.kerbRight
    if (sidewalk < MIN_SIDEWALK_M) return
    const dx = st.b.x - st.a.x
    const dy = st.b.y - st.a.y
    const length = Math.hypot(dx, dy)
    const run = length - 2 * ROW_END_GAP_M
    if (run < 0) return
    const ux = dx / length
    const uy = dy / length
    const offset = s.kerbRight + sidewalk / 2 // the middle of the right sidewalk
    const rand = seeded(index * 104729 + 3)
    const count = Math.floor(run / ROW_SPACING_M) + 1
    const first = ROW_END_GAP_M + (run - (count - 1) * ROW_SPACING_M) / 2
    for (let i = 0; i < count; i++) {
      const scale = 0.8 + rand() * 0.45
      const tint = rand()
      const d = first + i * ROW_SPACING_M
      // right of travel is (uy, -ux)
      const x = st.a.x + ux * d + uy * offset
      const y = st.a.y + uy * d - ux * offset
      if (obstacles.inBuilding(x, y) || obstacles.onRoad(x, y, false, 0.3)) continue
      out.push({ x, y, kind: 'broadleaf', scale: scale * 0.85, tint })
    }
  })
  return out
}

/** At most `cap` of the spots, evenly spread over the list (so the trimmed ones are not all in one place). */
export function thin<T>(spots: T[], cap: number): T[] {
  if (spots.length <= cap) return spots
  return Array.from({ length: cap }, (_, i) => spots[Math.floor((i * spots.length) / cap)])
}

/** The trees of a map: none on a grid map. */
export function treeSpots(map: CityMap, cap = MAX_TREES): TreeSpot[] {
  if (isGridMap(map)) return []
  const obstacles = new Obstacles(map)
  return thin([...inParks(map, obstacles), ...alongStreets(map, obstacles)], cap)
}
