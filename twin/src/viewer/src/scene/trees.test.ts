import { describe, expect, it } from 'vitest'
import type { BuildingData, CityMap, GroundArea } from '../recording/types'
import { outline } from './footprint'
import { MAX_TREES, pointInPolygon, seeded, thin, treeSpots } from './trees'
import { PROFILE, mapOf, node, twoBlocks, twoWay } from './testMaps'

const square = (x: number, y: number, s: number): [number, number][] => [[x, y], [x + s, y], [x + s, y + s], [x, y + s]]

function building(id: string, x: number, y: number, size: number): BuildingData {
  return { id, x: x + size / 2, y: y + size / 2, width: size, depth: size, height: 10, street: [0, 1], front: [x, y], footprint: square(x, y, size) }
}

/** An east-west residential street 300 m long (nodes 0 and 1) and a bent road, with a park, a wood and a building in the park. */
function city(extra: Partial<CityMap> = {}): CityMap {
  const nodes = [node(0, 0, 0), node(1, 300, 0), node(2, 150, 100)]
  const edges = twoWay([[0, 1], [1, 2]], nodes, () => PROFILE).map((e) => ({ ...e, highway: e.u + e.v === 1 ? 'residential' : 'primary' }))
  const ground: GroundArea[] = [
    { kind: 'park', outline: square(20, 40, 100) },
    { kind: 'wood', outline: square(160, 20, 80) },
    { kind: 'water', outline: square(0, 200, 100) },
  ]
  return { ...mapOf(nodes, edges), ground, buildings: [building('b1', 50, 60, 20)], ...extra }
}

describe('seeded', () => {
  it('gives the same numbers for a seed and different ones for another', () => {
    const a = seeded(5)
    const b = seeded(5)
    expect([a(), a(), a()]).toEqual([b(), b(), b()])
    expect(seeded(6)()).not.toBe(seeded(5)())
  })
})

describe('pointInPolygon', () => {
  it('handles a concave outline', () => {
    const L: [number, number][] = [[0, 0], [20, 0], [20, 10], [10, 10], [10, 20], [0, 20]]
    expect(pointInPolygon(5, 15, L)).toBe(true)
    expect(pointInPolygon(15, 15, L)).toBe(false)
  })
})

describe('treeSpots', () => {
  const map = city()
  const spots = treeSpots(map)

  it('plants park trees inside the park, cones in the wood, none in water', () => {
    const park = spots.filter((s) => pointInPolygon(s.x, s.y, square(20, 40, 100)))
    const wood = spots.filter((s) => pointInPolygon(s.x, s.y, square(160, 20, 80)))
    expect(park.length).toBeGreaterThan(5)
    expect(wood.length).toBeGreaterThan(park.length) // denser
    expect(wood.every((s) => s.kind === 'conifer')).toBe(true)
    expect(spots.some((s) => pointInPolygon(s.x, s.y, square(0, 200, 100)))).toBe(false)
  })

  it('never puts a tree inside a building footprint or on asphalt', () => {
    const poly = outline(map.buildings![0])
    expect(spots.some((s) => pointInPolygon(s.x, s.y, poly))).toBe(false)
    for (const s of spots) {
      expect(Math.abs(s.y) >= PROFILE.kerb_m || s.x < 0 || s.x > 300).toBe(true) // clear of the residential street's asphalt
    }
  })

  it('lines a residential street with trees every 25 m on one side only, on the sidewalk', () => {
    const row = spots.filter((s) => s.y < 0 && s.y > -PROFILE.kerb_m - PROFILE.sidewalk_width_m - 0.1)
    expect(row.length).toBeGreaterThanOrEqual(10)
    for (const s of row) expect(-s.y).toBeCloseTo(PROFILE.kerb_m + PROFILE.sidewalk_width_m / 2)
    const xs = row.map((s) => s.x).sort((a, b) => a - b)
    for (let i = 1; i < xs.length; i++) expect(xs[i] - xs[i - 1]).toBeCloseTo(25, 5)
    expect(spots.some((s) => s.y > 0 && s.y < PROFILE.kerb_m + PROFILE.sidewalk_width_m && s.x > 10 && s.x < 290)).toBe(false)
  })

  it('is the same every time and respects the cap', () => {
    expect(treeSpots(city())).toEqual(spots)
    const small = treeSpots(map, 7)
    expect(small).toHaveLength(7)
    expect(spots.length).toBeLessThanOrEqual(MAX_TREES)
  })

  it('plants nothing on the two-block map', () => {
    expect(treeSpots({ ...twoBlocks(), ground: [{ kind: 'wood', outline: square(0, 0, 80) }] })).toEqual([])
  })

  it('works with no ground data (street trees only)', () => {
    const none = treeSpots(city({ ground: undefined }))
    expect(none.length).toBeGreaterThan(0)
    expect(none.every((s) => s.kind === 'broadleaf')).toBe(true)
  })
})

describe('thin', () => {
  it('keeps every item under the cap and spreads the rest evenly', () => {
    expect(thin([1, 2, 3], 5)).toEqual([1, 2, 3])
    expect(thin([0, 1, 2, 3, 4, 5, 6, 7, 8, 9], 5)).toEqual([0, 2, 4, 6, 8])
  })
})
