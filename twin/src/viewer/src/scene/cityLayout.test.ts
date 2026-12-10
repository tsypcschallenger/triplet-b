import { describe, expect, it } from 'vitest'
import { blocks, edgeIndex, extent, isGridMap, streets, streetSides } from './cityLayout'
import { mapOf, node, PROFILE, rotatedBlocks, twoBlocks, twoWay, yJunction } from './testMaps'

describe('isGridMap', () => {
  it('knows the two-block map for a grid, and finds its two blocks', () => {
    const m = twoBlocks()
    expect(isGridMap(m)).toBe(true)
    expect(blocks(m)).toHaveLength(2)
  })

  it('does not take a turned grid, a junction at an angle, or a grid with a street missing for one', () => {
    expect(isGridMap(rotatedBlocks())).toBe(false)
    expect(isGridMap(yJunction())).toBe(false)
    const m = twoBlocks()
    const holed = mapOf(
      m.roads.nodes,
      m.roads.edges.filter((e) => !((e.u === 2 && e.v === 5) || (e.u === 5 && e.v === 2))),
    )
    expect(isGridMap(holed)).toBe(false)
  })

  it('does not take streets along the axes whose junctions do not fill the lattice', () => {
    // an L: three junctions of a 2 by 2 lattice
    const nodes = [node(1, 0, 0), node(2, 50, 0), node(3, 0, 50)]
    expect(isGridMap(mapOf(nodes, twoWay([[1, 2], [1, 3]], nodes)))).toBe(false)
  })
})

describe('streetSides', () => {
  const wide = { ...PROFILE, kerb_m: 9, sidewalk_width_m: 5 }
  const narrow = { ...PROFILE, kerb_m: 4, sidewalk_width_m: 2 }

  it("uses each direction's own profile for its own side", () => {
    const m = yJunction((u, v) => (u === 0 && v === 1 ? wide : v === 0 && u === 1 ? narrow : undefined))
    const st = streets(m).find((s) => s.a.id === 0 && s.b.id === 1)!
    const sides = streetSides(edgeIndex(m), m.profile, st)
    expect(sides).toMatchObject({ kerbRight: 9, outerRight: 14, kerbLeft: 4, outerLeft: 6, twoWay: true })
  })

  it("falls back to the map's profile for a street without its own", () => {
    const m = yJunction()
    const st = streets(m)[0]
    const sides = streetSides(edgeIndex(m), m.profile, st)
    expect(sides).toMatchObject({ kerbRight: PROFILE.kerb_m, kerbLeft: PROFILE.kerb_m, outerRight: PROFILE.kerb_m + PROFILE.sidewalk_width_m })
  })

  it('draws a one-way street the same on both sides, from its only edge, without a centreline', () => {
    const nodes = [node(1, 0, 0), node(2, 30, 40)]
    const m = mapOf(nodes, [{ u: 1, v: 2, length: 50, lanes: 2, oneway: true, profile: wide }])
    const sides = streetSides(edgeIndex(m), m.profile, streets(m)[0])
    expect(sides).toMatchObject({ kerbRight: 9, kerbLeft: 9, outerRight: 14, outerLeft: 14, twoWay: false })
  })
})

describe('extent', () => {
  it('covers the buildings beyond the outermost streets', () => {
    const m = { ...twoBlocks(), buildings: [{ id: 'b', x: 0, y: 0, width: 1, depth: 1, height: 5, street: [1, 2] as [number, number], front: [0, 0] as [number, number], footprint: [[-30, -20], [-10, -20], [-10, -5]] as [number, number][] }] }
    expect(extent(m)).toEqual({ minX: -30, maxX: 160, minY: -20, maxY: 80 })
  })
})
