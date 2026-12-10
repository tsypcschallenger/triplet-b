import type { BuildingData } from '../recording/types'

// A building's outline (sim metres, x east, y north) and how the viewer draws it: the two-block map's
// rectangles as the detailed box building, anything else as its footprint extruded (FootprintBuildings).

export type Point = [number, number]

const SAME_POINT_M = 0.01
const ON_BOX_M = 0.05

/** Signed area (shoelace): positive when the corners run counter-clockwise. */
export function signedArea(points: Point[]): number {
  let a = 0
  for (let i = 0, j = points.length - 1; i < points.length; j = i++) {
    a += points[j][0] * points[i][1] - points[i][0] * points[j][1]
  }
  return a / 2
}

/** Floor area in square metres, whichever way the corners run. */
export function footprintArea(points: Point[]): number {
  return Math.abs(signedArea(points))
}

/** The four corners of the box x, y, width, depth, counter-clockwise. */
export function boxCorners(b: Pick<BuildingData, 'x' | 'y' | 'width' | 'depth'>): Point[] {
  const hw = b.width / 2
  const hd = b.depth / 2
  return [
    [b.x - hw, b.y - hd],
    [b.x + hw, b.y - hd],
    [b.x + hw, b.y + hd],
    [b.x - hw, b.y + hd],
  ]
}

/**
 * The outline ready to draw: repeated corners and a closing point removed, counter-clockwise.
 * A building without a usable footprint (older recordings, fewer than three corners) gets its box.
 */
export function outline(b: Pick<BuildingData, 'x' | 'y' | 'width' | 'depth' | 'footprint'>): Point[] {
  const out: Point[] = []
  for (const p of b.footprint ?? []) {
    const last = out[out.length - 1]
    if (!last || Math.hypot(p[0] - last[0], p[1] - last[1]) > SAME_POINT_M) out.push([p[0], p[1]])
  }
  while (out.length > 1 && Math.hypot(out[0][0] - out[out.length - 1][0], out[0][1] - out[out.length - 1][1]) <= SAME_POINT_M) out.pop()
  if (out.length < 3 || footprintArea(out) < SAME_POINT_M) return boxCorners(b)
  return signedArea(out) < 0 ? out.reverse() : out
}

/** Whether the footprint is just the axis-aligned box x, y, width, depth (or missing, which means that box). */
export function isBoxFootprint(b: Pick<BuildingData, 'x' | 'y' | 'width' | 'depth' | 'footprint'>): boolean {
  if (!b.footprint) return true
  const pts = outline(b)
  if (pts.length !== 4) return false
  const box = boxCorners(b)
  return box.every(([bx, by]) => pts.some(([x, y]) => Math.abs(x - bx) <= ON_BOX_M && Math.abs(y - by) <= ON_BOX_M))
}

/**
 * Draw this building as the detailed box (Building.tsx) or as its extruded footprint (FootprintBuildings)?
 * Boxes only on a grid map: there the city is small and every building is a rectangle. A generated city's
 * thousands of buildings are all merged into a few meshes, rectangles included, so it stays interactive.
 */
export function drawAsBox(b: Pick<BuildingData, 'x' | 'y' | 'width' | 'depth' | 'footprint'>, gridMap: boolean): boolean {
  return gridMap && isBoxFootprint(b)
}
