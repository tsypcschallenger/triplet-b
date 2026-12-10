import type { BuildingData } from '../recording/types'
import { isBoxFootprint, outline } from './footprint'

/** One sign on one wall, in three.js world coordinates (a plane faces +z before it is turned). */
export interface WallFace {
  /** a box's four walls by compass, or the n-th wall of a footprint */
  side: 'east' | 'west' | 'north' | 'south' | `wall-${number}`
  position: [number, number, number]
  rotationY: number
  width: number
  height: number
}

const GAP_M = 0.06            // the sign floats this far off the wall, enough not to flicker against it
const MAX_SIGN_WIDTH_M = 11
const SIGN_ASPECT = 4         // width / height of the painted sign
const FILL = 0.9              // of the wall's length
const MIN_WALL_M = 4          // a footprint's walls shorter than this get no sign
const FOOTPRINT_SIGNS = 4     // on a footprint, the longest walls get one each

type Walled = Pick<BuildingData, 'x' | 'y' | 'width' | 'depth' | 'height' | 'footprint'>

/** The sign's size on a wall this long, and how high its centre goes. */
function sign(b: Walled, length: number) {
  const width = Math.min(length * FILL, MAX_SIGN_WIDTH_M, b.height * 0.6 * SIGN_ASPECT)
  const height = width / SIGN_ASPECT
  return { width, height, y: Math.min(b.height * 0.6, b.height - height / 2 - 0.4) }
}

/** On a footprint that is not a box: a sign on each of its longest walls, centred, facing out. */
function footprintFaces(b: Walled): WallFace[] {
  const pts = outline(b) // counter-clockwise: outward is right of travel
  const walls = pts.map((p, i) => {
    const q = pts[(i + 1) % pts.length]
    return { i, p, q, length: Math.hypot(q[0] - p[0], q[1] - p[1]) }
  })
  return walls
    .filter((w) => w.length >= MIN_WALL_M)
    .sort((m, n) => n.length - m.length)
    .slice(0, FOOTPRINT_SIGNS)
    .map((w) => {
      const dx = (w.q[0] - w.p[0]) / w.length
      const dy = (w.q[1] - w.p[1]) / w.length
      // outward in sim is (dy, -dx), in world (dy, 0, dx); a plane turned by theta faces (sin theta, 0, cos theta)
      const s = sign(b, w.length)
      const mx = (w.p[0] + w.q[0]) / 2 + dy * GAP_M
      const my = (w.p[1] + w.q[1]) / 2 - dx * GAP_M
      return { side: `wall-${w.i}` as const, position: [mx, s.y, -my], rotationY: Math.atan2(dy, dx), width: s.width, height: s.height }
    })
}

/**
 * The signs of a building, so its name reads from any street: one on each of a box's four walls, or on
 * each of the longest walls of any other footprint.
 * Sim (x, y) is world (x, -y): the building's depth runs along world z.
 */
export function wallFaces(b: Walled): WallFace[] {
  if (!isBoxFootprint(b)) return footprintFaces(b)
  const cx = b.x
  const cz = -b.y
  const place = (length: number) => {
    const s = sign(b, length)
    return { width: s.width, height: s.height }
  }
  const along = place(b.depth) // east and west walls run along z
  const across = place(b.width) // north and south walls run along x
  const y = (h: number) => Math.min(b.height * 0.6, b.height - h / 2 - 0.4)
  return [
    { side: 'east', position: [cx + b.width / 2 + GAP_M, y(along.height), cz], rotationY: Math.PI / 2, ...along },
    { side: 'west', position: [cx - b.width / 2 - GAP_M, y(along.height), cz], rotationY: -Math.PI / 2, ...along },
    { side: 'south', position: [cx, y(across.height), cz + b.depth / 2 + GAP_M], rotationY: 0, ...across },
    { side: 'north', position: [cx, y(across.height), cz - b.depth / 2 - GAP_M], rotationY: Math.PI, ...across },
  ]
}
