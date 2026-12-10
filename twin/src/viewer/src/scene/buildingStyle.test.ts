import { describe, expect, it } from 'vitest'
import { BUILDING_KINDS } from '../recording/types'
import { buildingLook, facadeColor, hash, ROOF_COLOR } from './buildingStyle'
import { isLight } from './colour'

const ids = Array.from({ length: 24 }, (_, i) => `bld-0${1 + (i % 2)}-${String(i + 1).padStart(2, '0')}`)

describe('buildingLook', () => {
  it('is the same for the same building, whenever it is asked', () => {
    expect(buildingLook('bld-01-03')).toEqual(buildingLook('bld-01-03'))
    expect(facadeColor('bld-01-03')).toBe(buildingLook('bld-01-03').wall)
  })

  it('varies walls, shops and roofs across a city', () => {
    const looks = ids.map((id) => buildingLook(id))
    expect(new Set(looks.map((l) => l.wall)).size).toBeGreaterThan(3)
    expect(looks.some((l) => l.shop) && looks.some((l) => !l.shop)).toBe(true)
    expect(looks.some((l) => l.brick) && looks.some((l) => !l.brick)).toBe(true)
    expect(new Set(looks.map((l) => l.roofUnits)).size).toBeGreaterThan(1)
  })
})

/** The look as it was before kinds existed: the two-block map must keep it. */
function legacy(id: string) {
  const walls = [
    ['#e8dcc4', false], ['#d6c2a1', false], ['#c9d2d8', false], ['#f0e8dc', false],
    ['#a8553f', true], ['#b96b4a', true], ['#8c5a46', true], ['#bfc5b1', false],
  ] as const
  const trims = ['#f7f4ee', '#5b5148', '#2f3437', '#d8d2c6']
  const awnings = ['#c0392b', '#1f6f8b', '#2e8b57', '#d68910', '#6c3483', '#34495e']
  const windows = [[0.55, 0.55], [0.4, 0.62], [0.7, 0.5]]
  const pick = <T,>(list: readonly T[], salt: number) => list[hash(id, salt) % list.length]
  const wall = pick(walls, 1)
  const trim = pick(trims, 2)
  const [windowW, windowH] = pick(windows, 3)
  return {
    wall: wall[0], brick: wall[1], trim, bay: pick([2.6, 3.0, 3.4], 4), windowW, windowH,
    shop: hash(id, 5) % 3 !== 0, awning: pick(awnings, 6), roofUnits: hash(id, 7) % 3,
    textureKey: `${wall[0]}|${wall[1]}|${trim}|${windowW}|${windowH}`,
  }
}

describe('buildingLook without a kind', () => {
  const many = Array.from({ length: 300 }, (_, i) => `bld-0${1 + (i % 2)}-${i}`)

  it('is exactly the look it always was', () => {
    for (const id of many) expect(buildingLook(id)).toMatchObject(legacy(id))
    for (const id of many) expect(buildingLook(id, {})).toEqual(buildingLook(id))
  })

  it('keeps the old roof, glass and floor heights', () => {
    const look = buildingLook('bld-01-01')
    expect(look.roof).toBe(ROOF_COLOR)
    expect(look.roofGiven).toBe(false)
    expect(look.groundM).toBe(4)
    expect(look.floorM).toBe(3.2)
  })
})

describe('buildingLook by kind', () => {
  const many = Array.from({ length: 400 }, (_, i) => `way-${i * 7}`)
  const wallsOf = (kind: string) => new Set(many.map((id) => buildingLook(id, { kind }).wall))

  it('is deterministic', () => {
    for (const kind of BUILDING_KINDS) expect(buildingLook('way-12', { kind })).toEqual(buildingLook('way-12', { kind }))
  })

  it('varies within a kind, but only through a few looks so batches stay few', () => {
    for (const kind of BUILDING_KINDS) {
      const n = wallsOf(kind).size
      expect(n).toBeGreaterThan(1)
      expect(n).toBeLessThanOrEqual(16)
    }
  })

  it('looks different from kind to kind', () => {
    const palette = (kind: string) => [...wallsOf(kind)].sort().join()
    const all = BUILDING_KINDS.map(palette)
    expect(new Set(all).size).toBe(BUILDING_KINDS.length)
    expect(buildingLook('way-1', { kind: 'commercial' }).glass).not.toBe(buildingLook('way-1', { kind: 'residential' }).glass)
    expect(buildingLook('way-1', { kind: 'industrial' }).windowW).toBeLessThan(buildingLook('way-1', { kind: 'commercial' }).windowW)
  })

  it('treats a kind it does not know as other', () => {
    expect(buildingLook('way-3', { kind: 'spaceport' })).toEqual(buildingLook('way-3', { kind: 'other' }))
  })

  it('shows commercial buildings with a shop front and industrial ones without', () => {
    expect(many.every((id) => buildingLook(id, { kind: 'commercial' }).shop)).toBe(true)
    expect(many.some((id) => buildingLook(id, { kind: 'industrial' }).shop)).toBe(false)
  })

  it('needs few facade textures for a whole mixed city', () => {
    const kinds = [...BUILDING_KINDS, 'residential', 'residential', 'residential']
    const keys = new Set(Array.from({ length: 4000 }, (_, i) => buildingLook(`way-${i}`, { kind: kinds[i % kinds.length] }).textureKey))
    expect(keys.size).toBeLessThan(150)
  })
})

describe('buildingLook with the map data colours', () => {
  it('uses the facade colour as the wall, readable and on a coarse grid', () => {
    const a = buildingLook('way-1', { kind: 'residential', facade_colour: '#d9a066' })
    expect(a.wall).toMatch(/^#[0-9a-f]{6}$/)
    expect(a.brick).toBe(false)
    const b = buildingLook('way-1', { kind: 'residential', facade_colour: '#d9a164' })
    expect(b.wall).toBe(a.wall) // nearly the same colour, the same texture
  })

  it('clamps black and white so walls stay readable', () => {
    const black = buildingLook('way-1', { kind: 'other', facade_colour: '#000000' })
    const white = buildingLook('way-1', { kind: 'other', facade_colour: '#ffffff' })
    expect(black.wall).not.toBe('#000000')
    expect(white.wall).not.toBe('#ffffff')
    expect(isLight(white.wall)).toBe(true)
    expect(isLight(black.wall)).toBe(false)
    // and the trim contrasts with the wall
    expect(isLight(black.trim)).toBe(true)
  })

  it('ignores a colour it cannot read', () => {
    const look = buildingLook('way-1', { kind: 'civic', facade_colour: 'not-a-colour', roof_colour: 'red-ish' })
    expect(look).toEqual(buildingLook('way-1', { kind: 'civic' }))
    expect(look.roofGiven).toBe(false)
  })

  it('takes the roof colour, clamped, and keeps it out of the texture key', () => {
    const plain = buildingLook('way-1', { kind: 'residential' })
    const red = buildingLook('way-1', { kind: 'residential', roof_colour: '#cc3333' })
    expect(red.roofGiven).toBe(true)
    expect(red.roof).toBe('#cc3333')
    expect(red.textureKey).toBe(plain.textureKey)
    expect(buildingLook('way-1', { kind: 'residential', roof_colour: '#000000' }).roof).not.toBe('#000000')
    expect(buildingLook('way-1', { kind: 'residential', roof_colour: '#ffffff' }).roof).not.toBe('#ffffff')
  })

  it('a facade colour alone, without a kind, still styles the building', () => {
    const look = buildingLook('way-1', { facade_colour: '#8899aa' })
    expect(look.textureKey).not.toBe(buildingLook('way-1').textureKey)
  })
})
