import { describe, expect, it } from 'vitest'
import { accidentShort, markerDetail, MID_M, NEAR_M, stackMarkers } from './markerLayout'

describe('stackMarkers', () => {
  it('leaves markers that are apart alone', () => {
    const s = stackMarkers([{ id: 'a', x: 0, y: 0 }, { id: 'b', x: 50, y: 0 }])
    expect([...s.values()]).toEqual([0, 0])
  })

  it('stacks markers within a few metres of each other', () => {
    const s = stackMarkers([{ id: 'c', x: 1, y: 1 }, { id: 'a', x: 0, y: 0 }, { id: 'b', x: 2, y: 0 }, { id: 'far', x: 80, y: 0 }])
    expect(s.get('a')).toBe(0)
    expect(s.get('b')).toBe(1)
    expect(s.get('c')).toBe(2)
    expect(s.get('far')).toBe(0)
  })

  it('stacks the same way whatever order the markers come in', () => {
    const spots = [{ id: 'a', x: 0, y: 0 }, { id: 'b', x: 1, y: 0 }, { id: 'c', x: 2, y: 0 }]
    expect(stackMarkers(spots)).toEqual(stackMarkers([...spots].reverse()))
  })

  it('handles no markers', () => {
    expect(stackMarkers([]).size).toBe(0)
  })
})

describe('markerDetail', () => {
  it('says less the farther away', () => {
    expect(markerDetail(10)).toBe('near')
    expect(markerDetail(NEAR_M)).toBe('near')
    expect(markerDetail(NEAR_M + 1)).toBe('mid')
    expect(markerDetail(MID_M + 1)).toBe('far')
  })
})

describe('accidentShort', () => {
  it('names every kind in a few words', () => {
    for (const k of ['car_pedestrian', 'car_car', 'flooded_car', 'trapped_pedestrian', 'new_kind']) expect(accidentShort(k).length).toBeLessThan(20)
    expect(accidentShort('car_car')).not.toBe(accidentShort('car_pedestrian'))
  })
})
