import { describe, expect, it } from 'vitest'
import type { BufferGeometry } from 'three'
import { edgeIndex, streets, streetSides } from './cityLayout'
import { convexHull, crossedSidewalks, junctionPatch, junctions, kerbTrim, streetNetwork } from './streetNetwork'
import { PROFILE, twoBlocks, yJunction } from './testMaps'

function junctionsOf(map: ReturnType<typeof twoBlocks>) {
  const list = streets(map)
  return junctions(list, list.map((s) => streetSides(edgeIndex(map), map.profile, s)))
}

function normalsUp(g: BufferGeometry): boolean {
  const n = g.getAttribute('normal')
  for (let i = 0; i < n.count; i++) if (n.getY(i) < 0.999) return false
  return n.count > 0
}

describe('kerbTrim', () => {
  it("on a grid stops a kerb at the crossing street's building line, as the two-block map does", () => {
    const j = junctionsOf(twoBlocks()).get(2)! // T junction on the south street: arms west, east, north
    const east = j.arms.find((a) => a.to === 3)!
    const outer = PROFILE.kerb_m + PROFILE.sidewalk_width_m
    expect(kerbTrim(j, east, -PROFILE.kerb_m)).toBeCloseTo(outer) // left (north) kerb meets the north arm
    expect(kerbTrim(j, east, PROFILE.kerb_m)).toBe(0) // right (south) kerb runs on: no street there
  })

  it('keeps kerbs off the other streets of a junction at any angle', () => {
    const j = junctionsOf(yJunction()).get(0)!
    for (const arm of j.arms) {
      for (const side of [1, -1]) {
        const offset = side * PROFILE.kerb_m
        const d = kerbTrim(j, arm, offset)
        expect(d).toBeGreaterThan(0)
        // where the kerb starts it is outside every other arm's road and sidewalks
        const x = arm.ux * d + arm.uy * offset
        const y = arm.uy * d - arm.ux * offset
        for (const other of j.arms.filter((o) => o !== arm)) {
          const ahead = x * other.ux + y * other.uy
          const across = Math.abs(x * other.uy - y * other.ux)
          expect(ahead < 1e-6 || across >= PROFILE.kerb_m + PROFILE.sidewalk_width_m - 1e-6).toBe(true)
        }
      }
    }
  })
})

describe('junction patches', () => {
  it('hull the street ends, counter-clockwise, within the widest street', () => {
    expect(convexHull([[0, 0], [2, 0], [1, 1], [2, 2], [0, 2], [1, 0]])).toEqual([[0, 0], [2, 0], [2, 2], [0, 2]])
    const j = junctionsOf(yJunction()).get(0)!
    const patch = junctionPatch(j, 'kerb')
    expect(patch.length).toBeGreaterThanOrEqual(3)
    for (const [x, y] of patch) expect(Math.hypot(x, y)).toBeLessThanOrEqual(PROFILE.kerb_m + 1e-9)
  })
})

describe('crossedSidewalks', () => {
  it("finds the street a crosswalk crosses and its sidewalks at each end", () => {
    const wide = { ...PROFILE, sidewalk_width_m: 5 }
    const map = yJunction((u, v) => (u === 0 && v === 1 ? wide : undefined))
    const at = junctionsOf(map)
    // across the east arm, 10 m out, from its south (right) side to its north (left) side
    const cw = { id: 'cw', a: [10, -8] as [number, number], b: [10, 8] as [number, number], width: 3, signalised: false, node: 0 }
    expect(crossedSidewalks(cw, at)).toEqual([5, PROFILE.sidewalk_width_m])
    expect(crossedSidewalks({ ...cw, a: cw.b, b: cw.a }, at)).toEqual([PROFILE.sidewalk_width_m, 5])
  })
})

describe('streetNetwork', () => {
  it('builds every surface of an irregular junction, flat ones facing up', () => {
    const g = streetNetwork({ ...yJunction(), crosswalks: [{ id: 'cw', a: [10, -7.5], b: [10, 7.5], width: 3, signalised: true, node: 0 }] })
    expect(normalsUp(g.sidewalks)).toBe(true)
    expect(normalsUp(g.asphalt)).toBe(true)
    expect(normalsUp(g.paint)).toBe(true)
    expect(g.kerbs.getAttribute('position').count).toBeGreaterThan(0)
  })

  it('makes each street as wide as its own profile, falling back to the map', () => {
    const wide = { ...PROFILE, kerb_m: 10 }
    const g = streetNetwork(yJunction((u, v) => ((u === 0 && v === 1) || (u === 1 && v === 0) ? wide : undefined)))
    const p = g.asphalt.getAttribute('position')
    const across = (x: number) => {
      let most = 0
      for (let i = 0; i < p.count; i++) if (Math.abs(p.getX(i) - x) < 1e-6) most = Math.max(most, Math.abs(p.getZ(i)))
      return most
    }
    // the east street ends at x = 60, 10 m either side; the north-west one at x = -40, 6 m (the map's) either side
    expect(across(60)).toBeCloseTo(10)
    let farthest = 0
    for (let i = 0; i < p.count; i++) {
      const x = p.getX(i)
      const y = -p.getZ(i)
      if (x < 0 && y > 0) farthest = Math.max(farthest, Math.abs(x * Math.SQRT1_2 + y * Math.SQRT1_2)) // distance from the NW street's line
    }
    expect(farthest).toBeCloseTo(PROFILE.kerb_m)
  })
})
