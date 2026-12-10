import type { BufferGeometry } from 'three'
import type { CityMap, CrosswalkData, RoadEdge, StreetProfileData } from '../recording/types'
import { bayLines } from './bayMarkings'
import { edgeIndex, streets, streetSides, type Street, type StreetSides } from './cityLayout'
import type { Point } from './footprint'
import { MeshBuilder } from './meshBuilder'
import { ASPHALT_Y, PAINT_Y, SIDEWALK_Y } from './layers'
import { KERB_H, KERB_W } from './surfaces'
import { asphaltClass, markingKind, type MarkingKind } from './streetClass'

// The streets of a map that is not a grid (a generated city), each with its own cross-section, merged
// into four geometries: sidewalks, asphalt, kerbs and paint. A street is a strip from node to node, square
// at both ends. At every node the corners of the strips' ends are joined by their convex hull, which fills
// the wedge a bend or a junction leaves between the strips with a straight edge (a bevel join), for the
// asphalt (corners at the kerbs) and for the sidewalks (corners at the building lines). The hull never
// reaches further from the node than the widest street there, so a narrow street meeting a wide one does
// not bulge. Asphalt is drawn over the sidewalks, so where one street's sidewalk overlaps another's road
// the road wins, as on a real junction.

export { ASPHALT_Y, PAINT_Y, SIDEWALK_Y }

const DASH_M = 3
const GAP_M = 4
const DASH_W_M = 0.2
const SOLID_W_M = 0.15
const STRIPE_M = 0.6
const STRIPE_GAP_M = 0.6
const STOP_LINE_M = 0.4

/** One street seen from one of its ends. */
export interface Arm {
  node: number
  /** the other end */
  to: number
  /** unit direction from the node into the street, in sim metres */
  ux: number
  uy: number
  length: number
  /** kerb and building line right and left of travel away from the node */
  kerbRight: number
  kerbLeft: number
  outerRight: number
  outerLeft: number
}

/** What meets at a node: its arms, and how far its widest street reaches. */
export interface Junction {
  x: number
  y: number
  arms: Arm[]
  /** the widest building line of its arms, from the centreline */
  outerRadius: number
}

export function junctions(list: Street[], sides: StreetSides[]): Map<number, Junction> {
  const out = new Map<number, Junction>()
  const add = (node: Street['a'], to: Street['b'], s: { kerbRight: number; kerbLeft: number; outerRight: number; outerLeft: number }) => {
    const length = Math.hypot(to.x - node.x, to.y - node.y)
    if (length === 0) return
    let j = out.get(node.id)
    if (!j) {
      j = { x: node.x, y: node.y, arms: [], outerRadius: 0 }
      out.set(node.id, j)
    }
    j.arms.push({ node: node.id, to: to.id, ux: (to.x - node.x) / length, uy: (to.y - node.y) / length, length, ...s })
    j.outerRadius = Math.max(j.outerRadius, s.outerRight, s.outerLeft)
  }
  list.forEach((st, i) => {
    const s = sides[i]
    add(st.a, st.b, s)
    // seen from b, right and left swap
    add(st.b, st.a, { kerbRight: s.kerbLeft, kerbLeft: s.kerbRight, outerRight: s.outerLeft, outerLeft: s.outerRight })
  })
  return out
}

/** Convex hull (monotone chain), counter-clockwise, without repeated points. */
export function convexHull(points: Point[]): Point[] {
  const pts = [...points].sort((p, q) => p[0] - q[0] || p[1] - q[1])
  if (pts.length < 3) return pts
  const cross = (o: Point, a: Point, b: Point) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
  const half = (list: Point[]) => {
    const out: Point[] = []
    for (const p of list) {
      while (out.length >= 2 && cross(out[out.length - 2], out[out.length - 1], p) <= 1e-9) out.pop()
      out.push(p)
    }
    out.pop()
    return out
  }
  return [...half(pts), ...half([...pts].reverse())]
}

/** The patch that joins a node's streets: the hull of their ends' corners at the kerbs or the building lines. */
export function junctionPatch(j: Junction, edge: 'kerb' | 'outer'): Point[] {
  const corners: Point[] = []
  for (const arm of j.arms) {
    const right = edge === 'kerb' ? arm.kerbRight : arm.outerRight
    const left = edge === 'kerb' ? arm.kerbLeft : arm.outerLeft
    corners.push([j.x + arm.uy * right, j.y - arm.ux * right], [j.x - arm.uy * left, j.y + arm.ux * left])
  }
  return convexHull(corners)
}

/** The d >= 0 where a + b d lies in [lo, hi] (null if nowhere), as [from, to] (to may be Infinity). */
function interval(a: number, b: number, lo: number, hi: number): [number, number] | null {
  if (Math.abs(b) < 1e-9) return a >= lo && a <= hi ? [0, Infinity] : null
  const d1 = (lo - a) / b
  const d2 = (hi - a) / b
  const from = Math.max(0, Math.min(d1, d2))
  const to = Math.max(d1, d2)
  return to < from ? null : [from, to]
}

/**
 * How far from the node a kerb (or any line beside an arm, `offset` metres right of it; negative is left)
 * must start to stay out of the other arms' corridors: each other arm's road plus, at a real junction
 * (3 arms or more), its sidewalks, so the corners stay open for the crosswalks. On a grid this is the
 * crossing street's building line, as on the two-block map. Never more than half the street.
 */
export function kerbTrim(junction: Junction, arm: Arm, offset: number): number {
  const rx = arm.uy // right of travel is (dy, -dx)
  const ry = -arm.ux
  const real = junction.arms.length >= 3
  let trim = 0
  for (const other of junction.arms) {
    if (other === arm) continue
    const nx = other.uy
    const ny = -other.ux
    // the point d along the arm, `offset` to its side: across the other arm (lateral) and along it (ahead)
    const lateral = interval(offset * (rx * nx + ry * ny), arm.ux * nx + arm.uy * ny, -(real ? other.outerLeft : other.kerbLeft), real ? other.outerRight : other.kerbRight)
    const ahead = interval(offset * (rx * other.ux + ry * other.uy), arm.ux * other.ux + arm.uy * other.uy, 0, Infinity)
    if (!lateral || !ahead) continue
    const from = Math.max(lateral[0], ahead[0])
    const to = Math.min(lateral[1], ahead[1], other.length)
    if (to > from) trim = Math.max(trim, to)
  }
  return Math.min(trim, arm.length / 2)
}

/** The sidewalk widths at the crosswalk's a and b ends, from the street it crosses (its node's arm nearest
 * to it), or null when the junction is not known. */
export function crossedSidewalks(cw: CrosswalkData, at: Map<number, Junction>): [number, number] | null {
  const j = cw.node === undefined ? undefined : at.get(cw.node)
  if (!j) return null
  const mx = (cw.a[0] + cw.b[0]) / 2 - j.x
  const my = (cw.a[1] + cw.b[1]) / 2 - j.y
  let best: Arm | null = null
  let bestOff = Infinity
  for (const arm of j.arms) {
    if (mx * arm.ux + my * arm.uy < 0) continue
    const off = Math.abs(mx * arm.uy - my * arm.ux)
    if (off < bestOff) {
      best = arm
      bestOff = off
    }
  }
  if (!best) return null
  const right = best.outerRight - best.kerbRight
  const left = best.outerLeft - best.kerbLeft
  const aRight = (cw.a[0] - j.x) * best.uy - (cw.a[1] - j.y) * best.ux > 0 // (a - node) . (right of the arm)
  return aRight ? [right, left] : [left, right]
}

export interface StreetNetworkGeometry {
  sidewalks: BufferGeometry
  /** residential and other minor streets */
  asphalt: BufferGeometry
  /** motorways, trunk, primary and secondary streets: a lighter grey */
  asphaltMajor: BufferGeometry
  kerbs: BufferGeometry
  paint: BufferGeometry
}

function kerbStone(m: MeshBuilder, j: Junction, arm: Arm, far: Junction, back: Arm, side: 1 | -1) {
  // the kerb's centre line, `side` = 1 right of travel away from j, -1 left
  const offset = side * (side === 1 ? arm.kerbRight : arm.kerbLeft)
  const start = kerbTrim(j, arm, offset)
  const end = arm.length - kerbTrim(far, back, -offset) // seen from the far end the side flips
  if (end - start <= 0.1) return
  const rx = arm.uy
  const ry = -arm.ux
  const at = (d: number, o: number): Point => [j.x + arm.ux * d + rx * o, j.y + arm.uy * d + ry * o]
  const outside = offset + (side * KERB_W) / 2
  const inside = offset - (side * KERB_W) / 2
  // walls face away from the kerb's middle: right of travel for the side away from the centreline on the right
  if (side === 1) {
    m.wall(at(start, outside), at(end, outside), 0, KERB_H)
    m.wall(at(end, inside), at(start, inside), 0, KERB_H)
  } else {
    m.wall(at(end, outside), at(start, outside), 0, KERB_H)
    m.wall(at(start, inside), at(end, inside), 0, KERB_H)
  }
  m.strip(at(start, offset), at(end, offset), KERB_W / 2, KERB_W / 2, KERB_H)
}

function centreLine(m: MeshBuilder, j: Junction, arm: Arm, far: Junction, kind: Exclude<MarkingKind, 'none'>) {
  const trim = (k: Junction) => (k.arms.length >= 3 ? k.outerRadius : 0)
  const from = trim(j)
  const run = arm.length - from - trim(far)
  if (kind === 'solid') {
    if (run <= 1) return
    const heading = Math.atan2(arm.uy, arm.ux)
    m.rect(j.x + arm.ux * (from + run / 2), j.y + arm.uy * (from + run / 2), heading, run, SOLID_W_M, PAINT_Y)
    return
  }
  const n = Math.max(0, Math.floor(run / (DASH_M + GAP_M)))
  const first = from + (run - (n - 1) * (DASH_M + GAP_M)) / 2
  const heading = Math.atan2(arm.uy, arm.ux)
  for (let i = 0; i < n; i++) {
    const d = first + i * (DASH_M + GAP_M)
    m.rect(j.x + arm.ux * d, j.y + arm.uy * d, heading, DASH_M, DASH_W_M, PAINT_Y)
  }
}

function crosswalkStripes(m: MeshBuilder, cw: CrosswalkData, sidewalks: [number, number]) {
  const [ax, ay] = cw.a
  const [bx, by] = cw.b
  const total = Math.hypot(bx - ax, by - ay)
  if (total === 0) return
  // the ends sit on the sidewalk centrelines: half of each sidewalk is not painted (sidewalks: at a, at b)
  const painted = total - (sidewalks[0] + sidewalks[1]) / 2
  const stripes = Math.max(1, Math.floor((painted + STRIPE_GAP_M) / (STRIPE_M + STRIPE_GAP_M)))
  const ux = (bx - ax) / total
  const uy = (by - ay) / total
  const heading = Math.atan2(uy, ux)
  // centred between the two kerbs, which is the midpoint only when both sidewalks are as wide
  const mid = total / 2 + (sidewalks[0] - sidewalks[1]) / 4
  for (let i = 0; i < stripes; i++) {
    const d = mid + (i - (stripes - 1) / 2) * (STRIPE_M + STRIPE_GAP_M)
    m.rect(ax + ux * d, ay + uy * d, heading, STRIPE_M, cw.width, PAINT_Y)
  }
}

/** Every surface of a non-grid map's streets. */
export function streetNetwork(map: CityMap): StreetNetworkGeometry {
  const edges: Map<string, RoadEdge> = edgeIndex(map)
  const fallback: StreetProfileData = map.profile
  const list = streets(map)
  const sides = list.map((s) => streetSides(edges, fallback, s))
  const at = junctions(list, sides)

  const sidewalks = new MeshBuilder()
  const asphalt = new MeshBuilder()
  const asphaltMajor = new MeshBuilder()
  const kerbs = new MeshBuilder()
  const paint = new MeshBuilder()

  const majorNodes = new Set<number>() // where a major street ends: its junction patch is major too
  list.forEach((st, i) => {
    const s = sides[i]
    const a: Point = [st.a.x, st.a.y]
    const b: Point = [st.b.x, st.b.y]
    sidewalks.strip(a, b, s.outerLeft, s.outerRight, SIDEWALK_Y)
    const highway = (edges.get(`${st.a.id}-${st.b.id}`) ?? edges.get(`${st.b.id}-${st.a.id}`))?.highway
    const major = asphaltClass(highway) === 'major'
    if (major) majorNodes.add(st.a.id).add(st.b.id)
    ;(major ? asphaltMajor : asphalt).strip(a, b, s.kerbLeft, s.kerbRight, ASPHALT_Y)
    const ja = at.get(st.a.id)
    const jb = at.get(st.b.id)
    const arm = ja?.arms.find((x) => x.to === st.b.id)
    const back = jb?.arms.find((x) => x.to === st.a.id)
    if (!ja || !jb || !arm || !back) return
    kerbStone(kerbs, ja, arm, jb, back, 1)
    kerbStone(kerbs, ja, arm, jb, back, -1)
    const line = markingKind(highway, s.kerbLeft + s.kerbRight, s.twoWay)
    if (line !== 'none') centreLine(paint, ja, arm, jb, line)
  })
  for (const [id, j] of at) {
    if (j.arms.length < 2) continue // a dead end stays square
    sidewalks.flat(junctionPatch(j, 'outer'), SIDEWALK_Y)
    ;(majorNodes.has(id) ? asphaltMajor : asphalt).flat(junctionPatch(j, 'kerb'), ASPHALT_Y)
  }

  for (const cw of map.crosswalks) {
    const sw = crossedSidewalks(cw, at) ?? [fallback.sidewalk_width_m, fallback.sidewalk_width_m]
    crosswalkStripes(paint, cw, sw)
  }
  for (const s of map.stop_lines) paint.rect(s.x, s.y, s.heading, STOP_LINE_M, s.length, PAINT_Y)
  for (const p of map.parking) {
    if (!p.length || !p.width) continue // older recordings: bays without a size have no markings
    const c = Math.cos(p.heading)
    const sn = Math.sin(p.heading)
    for (const l of bayLines(p.length, p.width)) {
      // the bay's +x is the lane's direction, its +z the kerb side (right of travel: (sin, -cos))
      paint.rect(p.x + c * l.x + sn * l.z, p.y + sn * l.x - c * l.z, p.heading, l.along, l.across, PAINT_Y)
    }
  }

  return { sidewalks: sidewalks.toGeometry(), asphalt: asphalt.toGeometry(), asphaltMajor: asphaltMajor.toGeometry(), kerbs: kerbs.toGeometry(), paint: paint.toGeometry() }
}
