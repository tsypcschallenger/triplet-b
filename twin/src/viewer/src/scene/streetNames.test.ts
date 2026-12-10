import { describe, expect, it } from 'vitest'
import type { CityMap } from '../recording/types'
import { fitScale, MAX_SHOWN, readable, streetLabels, visibleLabels, type StreetLabel } from './streetNames'
import { mapOf, node, twoBlocks, twoWay } from './testMaps'

/** A bent street of three edges a-b-c-d (50 m each), a separate short one and an unnamed one. */
function named(): CityMap {
  const nodes = [node(1, 0, 0), node(2, 50, 0), node(3, 100, 10), node(4, 100, 70), node(5, 300, 0), node(6, 320, 0), node(7, 0, 100), node(8, 80, 100)]
  const edges = twoWay([[1, 2], [2, 3], [3, 4], [5, 6], [7, 8]], nodes)
  const nameOf = (u: number, v: number) => ([1, 2, 3, 4].includes(u) && [1, 2, 3, 4].includes(v) ? 'Rue Longue' : u >= 5 && v <= 6 ? 'Impasse' : undefined)
  return mapOf(nodes, edges.map((e) => ({ ...e, name: nameOf(e.u, e.v) })))
}

const label = (id: number, x: number, y: number): StreetLabel => ({ id, name: `n${id}`, x, y, heading: 0, segment: 50 })

describe('streetLabels', () => {
  it('writes one label for a chain of edges with one name, on its longest segment, none for short or unnamed streets', () => {
    const labels = streetLabels(named())
    expect(labels).toHaveLength(1) // Impasse is 20 m, the unnamed street has no name
    expect(labels[0].name).toBe('Rue Longue')
    expect(labels[0].segment).toBeCloseTo(60) // node 3 -> 4
    expect(labels[0].x).toBeCloseTo(100)
    expect(labels[0].y).toBeCloseTo(40)
  })

  it('writes the same name twice when its stretches are not connected', () => {
    const m = named()
    m.roads.edges = m.roads.edges.map((e) => (e.u >= 7 && e.v >= 7 ? { ...e, name: 'Rue Longue' } : e))
    expect(streetLabels(m).map((l) => l.name)).toEqual(['Rue Longue', 'Rue Longue'])
  })

  it('does not join stretches of different names that share a node', () => {
    const m = named()
    m.roads.edges = m.roads.edges.map((e) => (e.u >= 3 && e.v >= 3 && e.u <= 4 && e.v <= 4 ? { ...e, name: 'Autre' } : e))
    expect(streetLabels(m).map((l) => l.name).sort()).toEqual(['Autre', 'Rue Longue'])
  })

  it('writes nothing on the two-block map', () => {
    const m = twoBlocks()
    m.roads.edges = m.roads.edges.map((e) => ({ ...e, name: 'Grid Street' }))
    expect(streetLabels(m)).toEqual([])
  })
})

describe('readable', () => {
  it('turns leftward text round so it never reads upside down', () => {
    expect(readable(Math.PI)).toBeCloseTo(0)
    expect(readable(-Math.PI + 0.1)).toBeCloseTo(0.1)
    expect(readable(0.5)).toBeCloseTo(0.5)
    for (let a = -7; a < 7; a += 0.3) expect(Math.cos(readable(a))).toBeGreaterThanOrEqual(-1e-9)
  })
})

describe('fitScale', () => {
  it('shrinks text that is wider than its street and never enlarges it', () => {
    expect(fitScale(10, 100)).toBe(1)
    expect(fitScale(100, 50)).toBeCloseTo(0.45)
  })
})

describe('visibleLabels', () => {
  const labels = Array.from({ length: 40 }, (_, i) => label(i, i * 2, 0))
  const cam = { x: 0, y: 0, height: 30, pitch: 0.8 }

  it('keeps the nearest few within range, nearest first', () => {
    const shown = visibleLabels(labels, cam)
    expect(shown).toHaveLength(MAX_SHOWN)
    expect(shown.map((l) => l.id)).toEqual(Array.from({ length: MAX_SHOWN }, (_, i) => i))
  })

  it('drops labels beyond the range and shows none when the camera looks along the ground', () => {
    expect(visibleLabels([label(0, 400, 0)], cam)).toEqual([])
    expect(visibleLabels(labels, { ...cam, pitch: 0.1 })).toEqual([])
  })
})
