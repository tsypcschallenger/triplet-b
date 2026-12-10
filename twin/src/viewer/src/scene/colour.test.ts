import { describe, expect, it } from 'vitest'
import { hexToHsl, hslToHex, parseHex, readableRoof, readableWall, shifted } from './colour'

describe('colour', () => {
  it('parses hex and refuses anything else', () => {
    expect(parseHex('#ff8000')).toEqual([255, 128, 0])
    expect(parseHex('#f80')).toEqual([255, 136, 0])
    for (const bad of ['red', '#12345', '', undefined, null, '#gggggg']) expect(parseHex(bad as string)).toBeNull()
  })

  it('goes to HSL and back', () => {
    for (const hex of ['#ff0000', '#336699', '#d9a066', '#808080', '#000000', '#ffffff']) expect(hslToHex(hexToHsl(hex)!)).toBe(hex)
  })

  it('shifts lightness within range', () => {
    expect(hexToHsl(shifted('#808080', 0, 0.9))![2]).toBeLessThanOrEqual(1)
    expect(shifted('nope', 5, 0.1)).toBe('nope')
  })

  it('makes walls readable and few', () => {
    for (const hex of ['#000000', '#ffffff', '#ff0000', '#00ff00']) {
      const l = hexToHsl(readableWall(hex)!)![2]
      expect(l).toBeGreaterThanOrEqual(0.49)
      expect(l).toBeLessThanOrEqual(0.87)
    }
    expect(hexToHsl(readableWall('#ff0000')!)![1]).toBeLessThanOrEqual(0.56)
    expect(readableWall('#d9a066')).toBe(readableWall('#d9a164'))
    expect(readableWall('oops')).toBeNull()
  })

  it('clamps roofs', () => {
    expect(hexToHsl(readableRoof('#000000')!)![2]).toBeGreaterThan(0.17)
    expect(hexToHsl(readableRoof('#ffffff')!)![2]).toBeLessThan(0.79)
    expect(readableRoof('#cc3333')).toBe('#cc3333')
    expect(readableRoof(undefined)).toBeNull()
  })
})
