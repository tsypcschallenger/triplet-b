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

describe('footprintBatches with kinds and roofs', () => {
  const rect = (x: number, w = 10, d = 8): Point[] => [[x, 0], [x + w, 0], [x + w, d], [x, d]]
  const house = (id: string, x: number, extra: Partial<BuildingData> = {}): BuildingData => ({ ...building(id, rect(x), 6), kind: 'residential', roof_shape: 'gabled', ...extra })

  it('puts a pitched roof on a small house, with no parapet, and keeps picking by owner', () => {
    const city = [house('h0', 0), building('flat', rect(40), 6), house('h2', 80)]
    const b = footprintBatches(city)
    const roofs = triangles(b.roofs.geometry)
    expect(roofs.length).toBe(b.roofs.owners.length)
    const ownersOf = (id: string) => roofs.filter((_, i) => b.ids[b.roofs.owners[i]] === id)
    expect(ownersOf('h0').length).toBe(6)
    expect(ownersOf('h2').length).toBe(6)
    expect(ownersOf('flat').length).toBe(2)
    expect(Math.max(...ownersOf('h0').flatMap((t) => t.v.map((v) => v[1])))).toBeGreaterThan(6.5)
    expect(ownersOf('h0').every((t) => t.v.every((v) => v[0] < 20))).toBe(true) // the roof sits on its own house
    const parapetOwners = new Set(Array.from(b.parapets.owners).map((o) => b.ids[o]))
    expect(parapetOwners).toEqual(new Set(['flat']))
    expect(b.parapets.owners.length).toBe(8)
  })

  it('keeps a no-kind building exactly as before: flat roof, parapet, old colours', () => {
    const b = footprintBatches([building('bld-x', L_SHAPE, 12)])
    expect(b.roofs.geometry.getAttribute('position').count / 3).toBe(L_SHAPE.length - 2)
    const col = b.roofs.geometry.getAttribute('color')
    expect(col.getX(0)).toBeCloseTo(0.153, 2) // #6d7175 in linear space
    for (const f of b.facades) expect(f.look.groundM).toBe(4)
  })

  it('never throws on degenerate outlines', () => {
    const odd = [
      house('line', 0, { footprint: [[0, 0], [5, 0], [10, 0]] }),
      house('dup', 0, { footprint: [[0, 0], [0, 0], [0, 0]] }),
      house('tiny', 0, { footprint: [[0, 0], [0.5, 0], [0.5, 0.5], [0, 0.5]] }),
      house('spike', 0, { footprint: [[0, 0], [10, 0], [10, 0.01], [0, 0.02]] }),
    ]
    expect(() => footprintBatches(odd)).not.toThrow()
  })

  it('keeps the draw calls few for thousands of buildings of every kind', () => {
    const kinds = ['residential', 'residential', 'residential', 'commercial', 'industrial', 'civic', 'education', 'religious', 'medical', 'emergency', 'hospitality', 'transport', 'other']
    const city = Array.from({ length: 4000 }, (_, i) => {
      const x = (i % 80) * 30
      const y = Math.floor(i / 80) * 30
      return { ...building(`way-${i}`, rect(x).map(([px, py]) => [px, py + y] as Point), 5 + (i % 17)), kind: kinds[i % kinds.length] } as BuildingData
    })
    const b = footprintBatches(city)
    expect(b.facades.length).toBeLessThan(3 * 146)
    expect(b.roofs.owners.length).toBeGreaterThan(4000 * 2)
  })
})
