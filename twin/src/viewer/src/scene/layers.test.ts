import { describe, expect, it } from 'vitest'
import { atmosphere } from './atmosphere'
import { ASPHALT_OFFSET, ASPHALT_Y, BASE_Y, COVER_OFFSET, COVER_Y, NAME_OFFSET, NAME_Y, PAINT_OFFSET, PAINT_Y, SIDEWALK_OFFSET, SIDEWALK_Y } from './layers'
import { streetNetwork } from './streetNetwork'
import { yJunction } from './testMaps'

function heights(g: ReturnType<typeof streetNetwork>['asphalt']): Set<number> {
  const p = g.getAttribute('position')
  return new Set(Array.from({ length: p.count }, (_, i) => Number(p.getY(i).toFixed(4))))
}

describe('draw order of a generated city', () => {
  it('stacks ground < cover < sidewalk < asphalt < paint < names, each pushed nearer the camera than the one below', () => {
    const ys = [BASE_Y, COVER_Y, SIDEWALK_Y, ASPHALT_Y, PAINT_Y, NAME_Y]
    expect([...ys].sort((a, b) => a - b)).toEqual(ys)
    expect(new Set(ys).size).toBe(ys.length)
    const offsets = [COVER_OFFSET, SIDEWALK_OFFSET, ASPHALT_OFFSET, PAINT_OFFSET, NAME_OFFSET]
    expect([...offsets].sort((a, b) => b - a)).toEqual(offsets) // more negative = nearer
  })

  it('puts the street meshes at those heights, asphalt above the sidewalks', () => {
    const g = streetNetwork({ ...yJunction(), crosswalks: [{ id: 'c', a: [10, -7.5], b: [10, 7.5], width: 3, signalised: true, node: 0 }] })
    expect([...heights(g.sidewalks)]).toEqual([SIDEWALK_Y])
    expect([...heights(g.asphalt)]).toEqual([ASPHALT_Y])
    expect([...heights(g.paint)]).toEqual([PAINT_Y])
  })
})

describe('atmosphere', () => {
  it('keeps the haze beyond the farthest camera and the ground beyond the haze, inside the far plane', () => {
    const a = atmosphere({ minX: 0, maxX: 1000, minY: 0, maxY: 1000 })
    expect(a.fogNear).toBeGreaterThanOrEqual(a.maxDistance + 1000 / 2)
    expect(a.far).toBeGreaterThan(a.fogFar)
    expect(a.groundHalf - a.maxDistance).toBeGreaterThanOrEqual(a.fogFar)
  })

  it('has a size floor for tiny maps and grows with the city', () => {
    expect(atmosphere({ minX: 0, maxX: 10, minY: 0, maxY: 10 }).size).toBe(500)
    expect(atmosphere({ minX: 0, maxX: 4000, minY: 0, maxY: 100 }).far).toBeGreaterThan(atmosphere({ minX: 0, maxX: 1000, minY: 0, maxY: 100 }).far)
  })
})
