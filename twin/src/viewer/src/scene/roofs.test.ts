import { describe, expect, it } from 'vitest'
import type { BufferGeometry } from 'three'
import { footprintArea, type Point } from './footprint'
import { MeshBuilder } from './meshBuilder'
import { chooseRoof, dome, orientedRect, pitchedRoof, ridgeRise } from './roofs'
import { L_SHAPE, turned } from './testMaps'

const rectangle = (w: number, d: number): Point[] => [[-w / 2, -d / 2], [w / 2, -d / 2], [w / 2, d / 2], [-w / 2, d / 2]]
const house = { id: 'way-1', kind: 'residential', height: 6 }

function triangles(g: BufferGeometry) {
  const p = g.getAttribute('position')
  const out = []
  for (let i = 0; i < p.count; i += 3) {
    const v = [0, 1, 2].map((k) => [p.getX(i + k), p.getY(i + k), p.getZ(i + k)])
    const e1 = v[1].map((c, j) => c - v[0][j])
    const e2 = v[2].map((c, j) => c - v[0][j])
    const n = [e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0]]
    out.push({ v, n })
  }
  return out
}

describe('orientedRect', () => {
  it('finds the rectangle of a turned rectangle, long side first', () => {
    const r = orientedRect(turned(rectangle(14, 6), 0.6, 30, -10))!
    expect(r.a).toBeCloseTo(7)
    expect(r.b).toBeCloseTo(3)
    expect(r.cx).toBeCloseTo(30)
    expect(r.cy).toBeCloseTo(-10)
    expect(Math.hypot(r.ux, r.uy)).toBeCloseTo(1)
    expect(Math.abs(Math.cos(0.6) * r.ux + Math.sin(0.6) * r.uy)).toBeCloseTo(1) // along the 0.6 rad heading
  })

  it('does not throw on a degenerate outline', () => {
    expect(orientedRect([])).toBeNull()
    expect(orientedRect([[0, 0], [1, 1]])).toBeNull()
    expect(orientedRect([[0, 0], [0, 0], [0, 0]])).toBeNull()
    expect(() => orientedRect([[0, 0], [1, 0], [2, 0]])).not.toThrow()
  })
})

describe('chooseRoof', () => {
  const small = rectangle(10, 8)

  it('gives a flat roof to anything without a kind or roof shape (the old map)', () => {
    expect(chooseRoof({ id: 'x', height: 6 }, small)).toBe('flat')
  })

  it('follows roof_shape for a small house', () => {
    expect(chooseRoof({ ...house, roof_shape: 'gabled' }, small)).toBe('gabled')
    expect(chooseRoof({ ...house, roof_shape: 'hipped' }, small)).toBe('hipped')
    expect(chooseRoof({ ...house, roof_shape: 'pyramidal' }, small)).toBe('hipped')
    expect(chooseRoof({ ...house, roof_shape: 'flat' }, small)).toBe('flat')
    expect(chooseRoof({ ...house, roof_shape: 'zigzag' }, small)).toBe('flat')
  })

  it('pitches about half of the small houses that have no roof shape, the same ones every time', () => {
    const roofs = Array.from({ length: 400 }, (_, i) => chooseRoof({ ...house, id: `way-${i}` }, small))
    const pitched = roofs.filter((r) => r !== 'flat').length
    expect(pitched).toBeGreaterThan(140)
    expect(pitched).toBeLessThan(260)
    expect(roofs).toEqual(Array.from({ length: 400 }, (_, i) => chooseRoof({ ...house, id: `way-${i}` }, small)))
  })

  it('keeps big, tall, non-residential and complicated buildings flat', () => {
    const shape = { ...house, roof_shape: 'gabled' }
    expect(chooseRoof(shape, rectangle(20, 14))).toBe('flat') // 280 m2
    expect(chooseRoof({ ...shape, height: 12 }, small)).toBe('flat')
    expect(chooseRoof(shape, turned(L_SHAPE, 0, 0, 0))).toBe('flat')
    expect(chooseRoof({ id: 'way-5', kind: 'residential', height: 6 }, [[0, 0], [1, 0], [2, 0]])).toBe('flat')
    expect(chooseRoof({ id: 'way-5', kind: 'commercial', height: 6 }, small)).toBe('flat') // guessed roofs are for houses
  })

  it('gives a dome only to a religious building that says so', () => {
    const big = rectangle(24, 24)
    expect(chooseRoof({ id: 'w', kind: 'religious', roof_shape: 'dome', height: 14 }, big)).toBe('dome')
    expect(chooseRoof({ id: 'w', kind: 'residential', roof_shape: 'dome', height: 14 }, big)).toBe('flat')
    expect(chooseRoof({ id: 'w', kind: 'religious', height: 14 }, big)).toBe('flat')
    expect(chooseRoof({ id: 'w', kind: 'religious', roof_shape: 'dome', height: 14 }, rectangle(3, 3))).toBe('flat')
  })
})

describe.each(['gabled', 'hipped', 'gabled turned', 'hipped square'])('pitchedRoof %s', (name) => {
  const kind = name.startsWith('gabled') ? 'gabled' : 'hipped'
  const base = name === 'hipped square' ? rectangle(8, 8) : rectangle(12, 7)
  const shape = name.includes('turned') ? turned(base, 0.8, 40, 25) : base
  const rect = orientedRect(shape)!
  const mb = new MeshBuilder(false, true)
  mb.owner = 3
  mb.color.set('#b0644a')
  const added = pitchedRoof(mb, rect, 6, kind, '#eeeeee')
  const tris = triangles(mb.toGeometry())

  it('adds a few triangles, every one owned by its building', () => {
    expect(added).toBe(tris.length)
    expect(added).toBeGreaterThanOrEqual(4)
    expect(added).toBeLessThanOrEqual(6)
    expect(Array.from(mb.ownerTable()).every((o) => o === 3)).toBe(true)
  })

  it('rises a low pitch above the eaves and never goes below them', () => {
    const ys = tris.flatMap((t) => t.v.map((v) => v[1]))
    expect(Math.min(...ys)).toBeCloseTo(6)
    expect(Math.max(...ys)).toBeGreaterThan(6.8)
    expect(Math.max(...ys)).toBeLessThan(6 + 2.7)
  })

  it('faces up or outward, never down and never into the building', () => {
    const cx = rect.cx
    const cz = -rect.cy
    for (const t of tris) {
      expect(t.n[1]).toBeGreaterThanOrEqual(-1e-9)
      const gx = (t.v[0][0] + t.v[1][0] + t.v[2][0]) / 3 - cx
      const gz = (t.v[0][2] + t.v[1][2] + t.v[2][2]) / 3 - cz
      const gy = (t.v[0][1] + t.v[1][1] + t.v[2][1]) / 3 - 6
      expect(t.n[0] * gx + t.n[1] * gy + t.n[2] * gz).toBeGreaterThan(0)
    }
  })

  it('covers the walls: the roof reaches past the outline', () => {
    const xs = tris.flatMap((t) => t.v.map((v) => v[0]))
    const zs = tris.flatMap((t) => t.v.map((v) => v[2]))
    const w = Math.max(...xs) - Math.min(...xs)
    const d = Math.max(...zs) - Math.min(...zs)
    const outlineBox = { x: Math.max(...shape.map((p) => p[0])) - Math.min(...shape.map((p) => p[0])), y: Math.max(...shape.map((p) => p[1])) - Math.min(...shape.map((p) => p[1])) }
    expect(w).toBeGreaterThanOrEqual(outlineBox.x - 1e-6)
    expect(d).toBeGreaterThanOrEqual(outlineBox.y - 1e-6)
    expect(footprintArea(shape)).toBeGreaterThan(0)
  })

  it('restores the colour it was given', () => {
    expect(mb.color.getHexString()).toBe(mb.color.clone().set('#b0644a').getHexString())
  })
})

describe('dome', () => {
  it('stands on the roof, rounded, facing outward', () => {
    const rect = orientedRect(rectangle(20, 20))!
    const mb = new MeshBuilder(false, true)
    const n = dome(mb, rect, 10)
    const tris = triangles(mb.toGeometry())
    expect(tris.length).toBe(n)
    expect(n).toBeGreaterThan(40)
    const ys = tris.flatMap((t) => t.v.map((v) => v[1]))
    expect(Math.min(...ys)).toBeCloseTo(10)
    expect(Math.max(...ys)).toBeGreaterThan(14)
    for (const t of tris) {
      const gx = (t.v[0][0] + t.v[1][0] + t.v[2][0]) / 3
      const gz = (t.v[0][2] + t.v[1][2] + t.v[2][2]) / 3
      const gy = (t.v[0][1] + t.v[1][1] + t.v[2][1]) / 3 - 10
      expect(t.n[0] * gx + t.n[1] * gy + t.n[2] * gz).toBeGreaterThan(0)
    }
  })
})

describe('ridgeRise', () => {
  it('is a low pitch, bounded', () => {
    expect(ridgeRise(0.1)).toBe(0.9)
    expect(ridgeRise(100)).toBe(2.6)
    expect(ridgeRise(3)).toBeCloseTo(1.41)
  })
})
