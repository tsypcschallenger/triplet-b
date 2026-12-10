import { describe, expect, it } from 'vitest'
import type { BufferGeometry } from 'three'
import type { BuildingData } from '../recording/types'
import { footprintArea, type Point } from './footprint'
import { footprintBatches, groundFloorHeight, PARAPET_M } from './footprintBatches'
import { L_SHAPE, turned } from './testMaps'

function building(id: string, footprint: Point[], height = 12): BuildingData {
  return { id, x: 0, y: 0, width: 0, depth: 0, height, street: [0, 1], front: [0, 0], footprint }
}

/** Each triangle of a non-indexed geometry: its world corners and its (unnormalised) normal. */
function triangles(g: BufferGeometry) {
  const p = g.getAttribute('position')
  const out = []
  for (let i = 0; i < p.count; i += 3) {
    const v = [0, 1, 2].map((k) => [p.getX(i + k), p.getY(i + k), p.getZ(i + k)])
    const e1 = [v[1][0] - v[0][0], v[1][1] - v[0][1], v[1][2] - v[0][2]]
    const e2 = [v[2][0] - v[0][0], v[2][1] - v[0][1], v[2][2] - v[0][2]]
    const n = [e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0]]
    out.push({ v, n, area: Math.hypot(n[0], n[1], n[2]) / 2 })
  }
  return out
}

/** Is world point (x, z) inside the sim polygon? (sim y is world -z) */
function inside(points: Point[], x: number, z: number): boolean {
  const y = -z
  let hit = false
  for (let i = 0, j = points.length - 1; i < points.length; j = i++) {
    const [xi, yi] = points[i]
    const [xj, yj] = points[j]
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) hit = !hit
  }
  return hit
}

describe.each([
  ['an L', L_SHAPE],
  ['an L turned and moved, given clockwise', turned([...L_SHAPE].reverse(), 0.7, 1200, -850)],
  ['a turned rectangle', turned([[0, 0], [16, 0], [16, 9], [0, 9]], -0.4, -30, 40)],
])('footprintBatches on %s', (_, shape) => {
  const b = building('bld-x', shape)
  const batches = footprintBatches([b])

  it('roofs it exactly: flat at its height, facing up, covering its area', () => {
    const tris = triangles(batches.roofs.geometry)
    expect(tris.length).toBe(shape.length - 2)
    for (const t of tris) {
      expect(t.n[1]).toBeGreaterThan(0)
      for (const v of t.v) expect(v[1]).toBeCloseTo(12)
    }
    expect(tris.reduce((s, t) => s + t.area, 0)).toBeCloseTo(footprintArea(shape))
  })

  it('walls it all round, ground floor and upper floors, every wall facing out', () => {
    const walls = batches.facades.flatMap((f) => triangles(f.geometry))
    expect(walls.length).toBe(shape.length * 2 * 2) // two triangles per side, ground and upper
    for (const t of walls) {
      expect(Math.abs(t.n[1])).toBeLessThan(1e-6)
      // a step out from the wall's middle along its normal is outside the building
      const cx = (t.v[0][0] + t.v[1][0] + t.v[2][0]) / 3
      const cz = (t.v[0][2] + t.v[1][2] + t.v[2][2]) / 3
      const len = Math.hypot(t.n[0], t.n[2])
      expect(inside(shape, cx + (t.n[0] / len) * 0.1, cz + (t.n[2] / len) * 0.1)).toBe(false)
      expect(inside(shape, cx - (t.n[0] / len) * 0.1, cz - (t.n[2] / len) * 0.1)).toBe(true)
    }
    const heights = walls.flatMap((t) => t.v.map((v) => v[1]))
    expect(Math.min(...heights)).toBeCloseTo(0)
    expect(Math.max(...heights)).toBeCloseTo(12)
    expect(heights.some((h) => Math.abs(h - groundFloorHeight(12)) < 1e-6)).toBe(true)
  })

  it('puts a parapet round the roof', () => {
    const heights = triangles(batches.parapets.geometry).flatMap((t) => t.v.map((v) => v[1]))
    expect(Math.min(...heights)).toBeCloseTo(12)
    expect(Math.max(...heights)).toBeCloseTo(12 + PARAPET_M)
  })
})

describe('footprintBatches for a city', () => {
  const city = Array.from({ length: 40 }, (_, i) => building(`bld-${i}`, turned(L_SHAPE, i * 0.3, i * 50, 0), 6 + i))
  const batches = footprintBatches(city)

  it('shares one geometry per facade texture, not one per building', () => {
    expect(batches.facades.length).toBeLessThan(city.length * 2)
    expect(new Set(batches.facades.map((f) => f.key)).size).toBe(batches.facades.length)
  })

  it('knows which building every triangle belongs to, for picking', () => {
    const roofs = triangles(batches.roofs.geometry)
    expect(batches.roofs.owners).toHaveLength(roofs.length)
    roofs.forEach((t, i) => {
      const owner = batches.ids[batches.roofs.owners[i]]
      expect(owner).toBe(`bld-${Math.round(t.v[0][1] - 6)}`) // building i is 6 + i m tall
    })
    for (const f of batches.facades) expect(f.owners).toHaveLength(triangles(f.geometry).length)
  })

  it('tiles the facade in metres: u counts pairs of window bays along the walls', () => {
    const f = footprintBatches([city[0]]).facades[0]
    const uv = f.geometry.getAttribute('uv')
    let maxU = 0
    for (let i = 0; i < uv.count; i++) maxU = Math.max(maxU, uv.getX(i))
    expect(maxU).toBeCloseTo(80 / (2 * f.look.bay), 5) // the L's perimeter is 80 m
  })
})
