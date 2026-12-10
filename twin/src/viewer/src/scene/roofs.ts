import type { BuildingData } from '../recording/types'
import { hash } from './buildingStyle'
import { footprintArea, type Point } from './footprint'
import type { MeshBuilder } from './meshBuilder'

// Roofs other than flat: a low pitched roof (gabled or hipped) over a small house, a dome over a religious
// building. They are built on the footprint's oriented bounding rectangle, so only an outline that nearly
// fills that rectangle gets one; anything else stays flat. Nothing here throws on a bad outline.

export type RoofKind = 'flat' | 'gabled' | 'hipped' | 'dome'

/** A small residential building: under this footprint (m2) and height (m) it can have a pitched roof. */
export const SMALL_AREA_M2 = 200
export const SMALL_HEIGHT_M = 9
/** The outline must fill at least this share of its bounding rectangle to be roofed as that rectangle. */
export const MIN_FILL = 0.9
const DOME_MIN_FILL = 0.75
const MAX_POINTS = 200
const EAVE_M = 0.3
const MIN_HALF_M = 1.5

/** A rectangle of any heading: centre, unit axes (u along the long side), half lengths (a >= b). */
export interface OrientedRect {
  cx: number
  cy: number
  ux: number
  uy: number
  a: number
  b: number
}

/** The smallest rectangle round the points, one side along one of the outline's edges; null if there is none. */
export function orientedRect(points: Point[]): OrientedRect | null {
  if (points.length < 3 || points.length > MAX_POINTS) return null
  let best: OrientedRect | null = null
  let bestArea = Infinity
  for (let i = 0; i < points.length; i++) {
    const p = points[i]
    const q = points[(i + 1) % points.length]
    const len = Math.hypot(q[0] - p[0], q[1] - p[1])
    if (!(len > 1e-6)) continue
    const dx = (q[0] - p[0]) / len
    const dy = (q[1] - p[1]) / len
    let lo = Infinity
    let hi = -Infinity
    let plo = Infinity
    let phi = -Infinity
    for (const [x, y] of points) {
      const along = x * dx + y * dy
      const across = -x * dy + y * dx
      lo = Math.min(lo, along)
      hi = Math.max(hi, along)
      plo = Math.min(plo, across)
      phi = Math.max(phi, across)
    }
    const area = (hi - lo) * (phi - plo)
    if (!(area < bestArea) || !Number.isFinite(area)) continue
    bestArea = area
    const mAlong = (lo + hi) / 2
    const mAcross = (plo + phi) / 2
    const halfAlong = (hi - lo) / 2
    const halfAcross = (phi - plo) / 2
    const cx = mAlong * dx - mAcross * dy
    const cy = mAlong * dy + mAcross * dx
    best =
      halfAlong >= halfAcross
        ? { cx, cy, ux: dx, uy: dy, a: halfAlong, b: halfAcross }
        : { cx, cy, ux: -dy, uy: dx, a: halfAcross, b: halfAlong }
  }
  return best
}

type Roofed = Pick<BuildingData, 'id' | 'kind' | 'roof_shape' | 'height'>

/** The roof shape this building gets (see the module comment). */
export function chooseRoof(b: Roofed, points: Point[], rect: OrientedRect | null = orientedRect(points)): RoofKind {
  if (!rect || rect.b < MIN_HALF_M || (!b.kind && !b.roof_shape)) return 'flat'
  const area = footprintArea(points)
  const fill = area / (4 * rect.a * rect.b)
  const shape = b.roof_shape?.toLowerCase()
  if (shape === 'dome' && b.kind === 'religious') return fill >= DOME_MIN_FILL && rect.b >= 2.5 ? 'dome' : 'flat'
  const small = area < SMALL_AREA_M2 && b.height < SMALL_HEIGHT_M && fill >= MIN_FILL
  if (!small) return 'flat'
  if (shape === 'gabled') return 'gabled'
  if (shape === 'hipped' || shape === 'pyramidal') return 'hipped'
  if (b.kind === 'residential' && !shape) {
    const h = hash(b.id, 21)
    if (h % 2 === 0) return 'flat'
    return (h >> 1) % 3 === 0 ? 'hipped' : 'gabled'
  }
  return 'flat'
}

type V3 = [number, number, number]
const world = (cx: number, cy: number, h: number): V3 => [cx, h, -cy]

/** A triangle turned so its normal points away from `from` (any point inside the roof's volume). */
function outward(mb: MeshBuilder, a: V3, b: V3, c: V3, from: V3) {
  const n: V3 = [
    (b[1] - a[1]) * (c[2] - a[2]) - (b[2] - a[2]) * (c[1] - a[1]),
    (b[2] - a[2]) * (c[0] - a[0]) - (b[0] - a[0]) * (c[2] - a[2]),
    (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]),
  ]
  if (Math.hypot(n[0], n[1], n[2]) < 1e-9) return // a sliver: nothing to draw
  const g: V3 = [(a[0] + b[0] + c[0]) / 3 - from[0], (a[1] + b[1] + c[1]) / 3 - from[1], (a[2] + b[2] + c[2]) / 3 - from[2]]
  if (n[0] * g[0] + n[1] * g[1] + n[2] * g[2] >= 0) mb.triangle(a, b, c)
  else mb.triangle(a, c, b)
}

function quad(mb: MeshBuilder, a: V3, b: V3, c: V3, d: V3, from: V3) {
  outward(mb, a, b, c, from)
  outward(mb, a, c, d, from)
}

/** How high the ridge rises over the eaves: a low pitch, about 25 degrees. */
export function ridgeRise(halfSpan: number): number {
  return Math.min(2.6, Math.max(0.9, halfSpan * 0.47))
}

/**
 * A gabled or hipped roof over `rect`, eaves at `height`. Slopes take the colour `mb.color` holds when
 * called; the gable ends (gabled only) take `gableColor`. Returns the triangles added.
 */
export function pitchedRoof(mb: MeshBuilder, rect: OrientedRect, height: number, kind: 'gabled' | 'hipped', gableColor?: string): number {
  const before = mb.triangleCount
  const { cx, cy, ux, uy } = rect
  const vx = -uy
  const vy = ux
  const A = rect.a + (kind === 'hipped' ? EAVE_M : 0)
  const B = rect.b + EAVE_M
  const rise = ridgeRise(B)
  const corner = (su: number, sv: number): V3 => world(cx + su * A * ux + sv * B * vx, cy + su * A * uy + sv * B * vy, height)
  const from: V3 = world(cx, cy, height)
  const ridgeHalf = kind === 'hipped' ? Math.max(A - B, 0) : A
  const apex = ridgeHalf < 0.05
  const top = (s: number): V3 => world(cx + s * ridgeHalf * ux, cy + s * ridgeHalf * uy, height + rise)
  const slope = mb.color.clone()
  // long slopes
  if (apex) {
    const t = top(0)
    for (const sv of [-1, 1]) outward(mb, corner(-1, sv), corner(1, sv), t, from)
  } else {
    for (const sv of [-1, 1]) quad(mb, corner(-1, sv), corner(1, sv), top(1), top(-1), from)
  }
  // the ends: a hip (slope colour) or a gable (wall colour)
  if (kind === 'gabled' && gableColor) mb.color.set(gableColor)
  for (const su of [-1, 1]) outward(mb, corner(su, -1), corner(su, 1), apex ? top(0) : top(su), from)
  mb.color.copy(slope)
  return mb.triangleCount - before
}

const DOME_SEGMENTS = 16
const DOME_RINGS = 4

/** A dome of the roof colour on the middle of `rect`, standing on `height`. Returns the triangles added. */
export function dome(mb: MeshBuilder, rect: OrientedRect, height: number): number {
  const before = mb.triangleCount
  const radius = Math.min(rect.b * 0.75, 12)
  const top = radius * 0.85
  const from: V3 = world(rect.cx, rect.cy, height)
  const ring = (i: number, k: number): V3 => {
    const polar = (i / DOME_RINGS) * (Math.PI / 2)
    const az = (k / DOME_SEGMENTS) * Math.PI * 2
    const r = Math.cos(polar) * radius
    return world(rect.cx + Math.cos(az) * r, rect.cy + Math.sin(az) * r, height + Math.sin(polar) * top)
  }
  for (let i = 0; i < DOME_RINGS; i++) {
    for (let k = 0; k < DOME_SEGMENTS; k++) {
      const a = ring(i, k)
      const b = ring(i, k + 1)
      const c = ring(i + 1, k + 1)
      const d = ring(i + 1, k)
      if (i === DOME_RINGS - 1) outward(mb, a, b, d, from)
      else quad(mb, a, b, c, d, from)
    }
  }
  return mb.triangleCount - before
}
