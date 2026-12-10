import { BufferGeometry, Color, Float32BufferAttribute, ShapeUtils, Vector2 } from 'three'
import type { Point } from './footprint'

// Builds one non-indexed geometry out of many small pieces (walls, roofs, strips, discs) given in sim
// metres, so a whole city's worth of them draws in one call. Sim (x, y) is world (x, height, -y)
// (coords.ts). Every triangle remembers who it belongs to (`owner`): a click's faceIndex finds it.

type V3 = [number, number, number]

const world = (p: Point, height: number): V3 => [p[0], height, -p[1]]

/** y of the normal of triangle a b c (counter-clockwise front): positive when it faces up. */
function upness(a: V3, b: V3, c: V3): number {
  return (b[2] - a[2]) * (c[0] - a[0]) - (b[0] - a[0]) * (c[2] - a[2])
}

export class MeshBuilder {
  private positions: number[] = []
  private uvs: number[] = []
  private colors: number[] = []
  private owners: number[] = []
  /** the owner given to the triangles added from now on */
  owner = 0
  /** the vertex colour given to the triangles added from now on (only kept when `withColors`) */
  readonly color = new Color()

  private readonly withUvs: boolean
  private readonly withColors: boolean

  constructor(withUvs = false, withColors = false) {
    this.withUvs = withUvs
    this.withColors = withColors
  }

  get triangleCount(): number {
    return this.owners.length
  }

  private vertex(p: V3, uv: [number, number]) {
    this.positions.push(p[0], p[1], p[2])
    if (this.withUvs) this.uvs.push(uv[0], uv[1])
    if (this.withColors) this.colors.push(this.color.r, this.color.g, this.color.b)
  }

  triangle(a: V3, b: V3, c: V3, uv: [[number, number], [number, number], [number, number]] = [[0, 0], [0, 0], [0, 0]]) {
    this.vertex(a, uv[0])
    this.vertex(b, uv[1])
    this.vertex(c, uv[2])
    this.owners.push(this.owner)
  }

  /**
   * A vertical wall from p0 to p1, between heights y0 and y1, facing the right of travel p0 -> p1 (outward
   * for a counter-clockwise outline). Texture u runs u0 to u1 along it, v runs v0 to v1 up it.
   */
  wall(p0: Point, p1: Point, y0: number, y1: number, u: [number, number] = [0, 0], v: [number, number] = [0, 0]) {
    const a = world(p0, y0)
    const b = world(p1, y0)
    const c = world(p1, y1)
    const d = world(p0, y1)
    this.triangle(a, b, c, [[u[0], v[0]], [u[1], v[0]], [u[1], v[1]]])
    this.triangle(a, c, d, [[u[0], v[0]], [u[1], v[1]], [u[0], v[1]]])
  }

  /** Every wall of a counter-clockwise outline, with texture u in metres along the perimeter divided by `uPer`. */
  walls(outline: Point[], y0: number, y1: number, uPer = 1, v: [number, number] = [0, 0]) {
    let along = 0
    for (let i = 0; i < outline.length; i++) {
      const p0 = outline[i]
      const p1 = outline[(i + 1) % outline.length]
      const length = Math.hypot(p1[0] - p0[0], p1[1] - p0[1])
      this.wall(p0, p1, y0, y1, [along / uPer, (along + length) / uPer], v)
      along += length
    }
  }

  /** A flat polygon at `height`, facing up, any winding (convex or not, no holes). */
  flat(points: Point[], height: number) {
    if (points.length < 3) return
    const faces = ShapeUtils.triangulateShape(points.map(([x, y]) => new Vector2(x, y)), [])
    for (const [i, j, k] of faces) {
      const a = world(points[i], height)
      const b = world(points[j], height)
      const c = world(points[k], height)
      if (upness(a, b, c) >= 0) this.triangle(a, b, c)
      else this.triangle(a, c, b)
    }
  }

  /** A flat strip along p0 -> p1, from `left` metres left of it to `right` metres right of it. */
  strip(p0: Point, p1: Point, left: number, right: number, height: number) {
    const length = Math.hypot(p1[0] - p0[0], p1[1] - p0[1])
    if (length === 0) return
    const rx = (p1[1] - p0[1]) / length // right of travel is (dy, -dx)
    const ry = -(p1[0] - p0[0]) / length
    this.flat(
      [
        [p0[0] - rx * left, p0[1] - ry * left],
        [p1[0] - rx * left, p1[1] - ry * left],
        [p1[0] + rx * right, p1[1] + ry * right],
        [p0[0] + rx * right, p0[1] + ry * right],
      ],
      height,
    )
  }

  /** A flat rectangle centred on (x, y), `along` long in the direction `heading` and `across` wide. */
  rect(x: number, y: number, heading: number, along: number, across: number, height: number) {
    const c = Math.cos(heading)
    const s = Math.sin(heading)
    const half = along / 2
    this.strip([x - c * half, y - s * half], [x + c * half, y + s * half], across / 2, across / 2, height)
  }

  /** A flat disc of `radius` round (x, y). */
  disc(x: number, y: number, radius: number, height: number, segments = 20) {
    if (radius <= 0) return
    const centre = world([x, y], height)
    for (let i = 0; i < segments; i++) {
      const a0 = (i / segments) * Math.PI * 2
      const a1 = ((i + 1) / segments) * Math.PI * 2
      const p = world([x + Math.cos(a0) * radius, y + Math.sin(a0) * radius], height)
      const q = world([x + Math.cos(a1) * radius, y + Math.sin(a1) * radius], height)
      this.triangle(centre, p, q) // counter-clockwise in sim is counter-clockwise seen from above: faces up
    }
  }

  /** Triangle index -> owner, in the order the triangles were added (a non-indexed geometry's faceIndex). */
  ownerTable(): Int32Array {
    return Int32Array.from(this.owners)
  }

  toGeometry(): BufferGeometry {
    const g = new BufferGeometry()
    g.setAttribute('position', new Float32BufferAttribute(this.positions, 3))
    if (this.withUvs) g.setAttribute('uv', new Float32BufferAttribute(this.uvs, 2))
    if (this.withColors) g.setAttribute('color', new Float32BufferAttribute(this.colors, 3))
    g.computeVertexNormals()
    g.computeBoundingSphere()
    return g
  }
}
