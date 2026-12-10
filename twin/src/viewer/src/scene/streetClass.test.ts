import { describe, expect, it } from 'vitest'
import { asphaltClass, markingKind } from './streetClass'
import { streetNetwork } from './streetNetwork'
import { yJunction } from './testMaps'

describe('asphaltClass', () => {
  it('makes primary and bigger streets major, everything else minor', () => {
    expect(asphaltClass('primary')).toBe('major')
    expect(asphaltClass('secondary_link')).toBe('major')
    expect(asphaltClass('residential')).toBe('minor')
    expect(asphaltClass(null)).toBe('minor')
    expect(asphaltClass(undefined)).toBe('minor')
  })
})

describe('markingKind', () => {
  it('draws no centreline on one-way streets, service streets and narrow residential ones', () => {
    expect(markingKind('primary', 14, false)).toBe('none')
    expect(markingKind('service', 12, true)).toBe('none')
    expect(markingKind('residential', 6, true)).toBe('none')
  })
  it('dashes major and wide residential streets, a thin solid line on tertiary ones, dashes when the class is unknown', () => {
    expect(markingKind('primary', 14, true)).toBe('dashed')
    expect(markingKind('residential', 12, true)).toBe('dashed')
    expect(markingKind('tertiary', 10, true)).toBe('solid')
    expect(markingKind(undefined, 12, true)).toBe('dashed')
  })
})

describe('streetNetwork by class', () => {
  it('puts a primary street in the major asphalt and the rest in the minor one', () => {
    const map = yJunction()
    map.roads.edges = map.roads.edges.map((e) => ({ ...e, highway: (e.u === 1 || e.v === 1) ? 'primary' : 'residential' }))
    const g = streetNetwork(map)
    expect(g.asphaltMajor.getAttribute('position').count).toBeGreaterThan(0)
    expect(g.asphalt.getAttribute('position').count).toBeGreaterThan(0)
  })
  it('has no major asphalt when no street is major', () => {
    expect(streetNetwork(yJunction()).asphaltMajor.getAttribute('position').count).toBe(0)
  })
})
