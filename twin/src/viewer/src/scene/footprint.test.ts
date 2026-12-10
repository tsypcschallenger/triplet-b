import { describe, expect, it } from 'vitest'
import { buildingSize } from '../hud/format'
import { drawAsBox, footprintArea, isBoxFootprint, outline, signedArea, type Point } from './footprint'
import { L_SHAPE, turned } from './testMaps'

const box = { x: 20, y: 30, width: 12, depth: 14 }
const corners: Point[] = [
  [14, 23],
  [26, 23],
  [26, 37],
  [14, 37],
]

describe('footprint vs box', () => {
  it('takes the four box corners, in any order and either way round, for the box', () => {
    expect(isBoxFootprint({ ...box, footprint: corners })).toBe(true)
    expect(isBoxFootprint({ ...box, footprint: [...corners].reverse() })).toBe(true)
    expect(isBoxFootprint({ ...box, footprint: [...corners.slice(2), ...corners.slice(0, 2), corners[2]] })).toBe(true) // closing point
    expect(isBoxFootprint(box)).toBe(true) // older recordings: no footprint at all
  })

  it('does not take a turned rectangle or an L for the box', () => {
    const rotated = turned(corners.map(([x, y]) => [x - 20, y - 30]), 0.3, 20, 30)
    expect(isBoxFootprint({ ...box, footprint: rotated })).toBe(false)
    expect(isBoxFootprint({ x: 8.3, y: 8.3, width: 20, depth: 20, footprint: L_SHAPE })).toBe(false)
  })

  it('draws boxes only on a grid map: a generated city merges every building', () => {
    const b = { ...box, footprint: corners }
    expect(drawAsBox(b, true)).toBe(true)
    expect(drawAsBox(b, false)).toBe(false)
    expect(drawAsBox({ ...box, footprint: turned(corners, 0.3) }, true)).toBe(false)
  })
})

describe('footprintArea', () => {
  it('measures a box, an L and a turned L whichever way they run', () => {
    expect(footprintArea(corners)).toBeCloseTo(168)
    expect(footprintArea(L_SHAPE)).toBeCloseTo(300)
    expect(footprintArea([...L_SHAPE].reverse())).toBeCloseTo(300)
    expect(footprintArea(turned(L_SHAPE, 1.1, 500, -300))).toBeCloseTo(300)
  })
})

describe('outline', () => {
  it('drops repeated corners and the closing point, and runs counter-clockwise', () => {
    const messy: Point[] = [[0, 0], [0, 20], [10, 20], [10, 10], [10, 10], [20, 10], [20, 0], [0, 0]]
    const clean = outline({ x: 0, y: 0, width: 20, depth: 20, footprint: messy })
    expect(clean).toHaveLength(6)
    expect(signedArea(clean)).toBeCloseTo(300)
  })

  it('falls back to the box when the footprint is not a polygon', () => {
    expect(outline({ ...box, footprint: [[0, 0], [1, 1]] })).toEqual(corners)
  })
})

describe('buildingSize', () => {
  it('gives a box its sides and any other footprint its area', () => {
    expect(buildingSize({ ...box, height: 11, footprint: corners })).toBe('12 by 14 m, 11 m tall')
    expect(buildingSize({ x: 8.3, y: 8.3, width: 20, depth: 20, height: 9, footprint: L_SHAPE })).toBe('300 m² footprint, 9 m tall')
  })
})
