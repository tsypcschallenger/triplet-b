import { describe, expect, it } from 'vitest'
import { alwaysNamed, distanceTo, NAME_RANGE_M, namedWhenNear, visibleNameIds } from './nameVisibility'

const at = (id: string, x: number, kind?: string) => ({ id, x, y: 0, height: 10, kind })
const camera = (x: number, y = 30) => ({ x, y, z: 0 })

describe('which names show on the walls', () => {
  const city = [at('old', 5000), at('clinic', 100, 'medical'), at('school', 300, 'education'), at('flat', 90, 'residential'), at('shop', 90, 'commercial')]

  it('shows every name where no kind is known (the two-block map), wherever the camera is', () => {
    expect(visibleNameIds([at('a', 0), at('b', 9999)], camera(0))).toEqual(['a', 'b'])
  })

  it('shows only public kinds near the camera in a generated city', () => {
    expect(visibleNameIds(city, camera(100))).toEqual(['old', 'clinic'])
    expect(visibleNameIds(city, camera(300))).toEqual(['old', 'school'])
  })

  it('never shows the name of a home or a shop unless selected', () => {
    expect(visibleNameIds(city, camera(90))).not.toContain('flat')
    expect(visibleNameIds(city, camera(90), 'flat')).toContain('flat')
    expect(visibleNameIds(city, camera(90), 'shop')).toContain('shop')
  })

  it('shows the selected building at any distance, and the person own places', () => {
    expect(visibleNameIds(city, camera(0), 'school')).toContain('school')
    expect(visibleNameIds(city, camera(0), null, new Set(['flat']))).toContain('flat')
  })

  it('uses the camera height: a camera far above sees nothing near', () => {
    expect(visibleNameIds(city, camera(100, 400))).toEqual(['old'])
  })

  it('draws the line at the range', () => {
    const b = at('c', 0, 'civic')
    expect(visibleNameIds([b], camera(0, 5 + NAME_RANGE_M))).toEqual(['c'])
    expect(visibleNameIds([b], camera(0, 5 + NAME_RANGE_M + 1))).toEqual([])
  })

  it('has simple helpers', () => {
    expect(namedWhenNear('religious')).toBe(true)
    expect(namedWhenNear('industrial')).toBe(false)
    expect(namedWhenNear(undefined)).toBe(false)
    expect(alwaysNamed({ id: 'x', kind: undefined }, null, new Set())).toBe(true)
    expect(distanceTo({ x: 0, y: 0, height: 10 }, { x: 0, y: 5, z: 0 })).toBe(0)
  })
})
