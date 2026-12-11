import { describe, expect, it } from 'vitest'
import { edgeFade, fadeAlpha } from './edgeFade'

describe('edgeFade', () => {
  const { half, clearShare } = edgeFade(1300)

  it('is clear in the middle and the ground colour at the border', () => {
    expect(fadeAlpha(0, clearShare)).toBe(0)
    expect(fadeAlpha(clearShare, clearShare)).toBe(0)
    expect(fadeAlpha(1, clearShare)).toBe(1)
    expect(fadeAlpha(1.4, clearShare)).toBe(1)
  })

  it('rises smoothly and never falls', () => {
    let last = 0
    for (let t = 0; t <= 1; t += 0.02) {
      const a = fadeAlpha(t, clearShare)
      expect(a).toBeGreaterThanOrEqual(last)
      last = a
    }
  })

  it('starts near the detail window and ends past the city', () => {
    expect(half * clearShare).toBeCloseTo(520, 5)
    expect(half).toBeGreaterThan(650)
  })
})
