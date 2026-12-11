// How each building looks: chosen from its id (and, in a generated city, its kind and colours), so every
// load and every viewer shows the same city. Without a kind the look is the two-block map's, unchanged.

import { isKind, KIND_STYLES, type BuildingKind } from './buildingKinds'
import { isLight, readableRoof, readableWall, shifted } from './colour'

export interface BuildingLook {
  /** wall colour, and whether it is brick (courses drawn) or plaster */
  wall: string
  brick: boolean
  /** window frames and cornices */
  trim: string
  /** metres between window centres along the facade */
  bay: number
  /** window width and height as a share of a bay and a floor */
  windowW: number
  windowH: number
  /** a shop on the ground floor, with its awning colour */
  shop: boolean
  awning: string
  /** boxes on the roof: plant rooms, air conditioning */
  roofUnits: number
  /** a key naming the textures this look needs, shared by buildings that look alike */
  textureKey: string
  /** the roof colour (vertex coloured, so it never splits a batch) */
  roof: string
  /** window glass, and whether the roof colour came from the map data */
  glass: string
  roofGiven: boolean
  /** ground floor height and floor to floor, metres */
  groundM: number
  floorM: number
}

/** What the map data says about a building's looks. */
export interface LookTraits {
  kind?: string
  facade_colour?: string
  roof_colour?: string
}

export const FLOOR_M = 3.2
export const GROUND_FLOOR_M = 4.0
export const ROOF_COLOR = '#6d7175'
export const GLASS_COLOR = '#26405a'
/** The tint and outline of the selected building. */
export const SELECTED_COLOR = '#ffd400'

const WALLS: { color: string; brick: boolean }[] = [
  { color: '#e8dcc4', brick: false },
  { color: '#d6c2a1', brick: false },
  { color: '#c9d2d8', brick: false },
  { color: '#f0e8dc', brick: false },
  { color: '#a8553f', brick: true },
  { color: '#b96b4a', brick: true },
  { color: '#8c5a46', brick: true },
  { color: '#bfc5b1', brick: false },
]
const TRIMS = ['#f7f4ee', '#5b5148', '#2f3437', '#d8d2c6']
const AWNINGS = ['#c0392b', '#1f6f8b', '#2e8b57', '#d68910', '#6c3483', '#34495e']
const BAYS = [2.6, 3.0, 3.4]
const WINDOWS: [number, number][] = [
  [0.55, 0.55],
  [0.4, 0.62],
  [0.7, 0.5],
]

export function hash(text: string, salt: number): number {
  let h = 2166136261 ^ salt
  for (const ch of text) h = Math.imul(h ^ ch.charCodeAt(0), 16777619)
  return h >>> 0
}

const pick = <T,>(list: T[], id: string, salt: number): T => list[hash(id, salt) % list.length]

/** Small steps in hue (degrees) and lightness, so one palette colour gives three walls, not one. */
const VARIANTS: [number, number][] = [
  [0, 0],
  [3, 0.05],
  [-3, -0.05],
]

/** Steps in hue (degrees) and lightness for roofs: neighbouring roofs differ, so a city seen from above is not one grey. */
const ROOF_VARIANTS: [number, number][] = [
  [0, 0],
  [-6, 0.07],
  [5, -0.06],
  [8, 0.12],
  [-4, -0.1],
]

/** Today's look for a building with nothing known but its id. */
function plainLook(id: string): BuildingLook {
  const wall = pick(WALLS, id, 1)
  const trim = pick(TRIMS, id, 2)
  const [windowW, windowH] = pick(WINDOWS, id, 3)
  const bay = pick(BAYS, id, 4)
  const look = {
    wall: wall.color,
    brick: wall.brick,
    trim,
    bay,
    windowW,
    windowH,
    shop: hash(id, 5) % 3 !== 0,
    awning: pick(AWNINGS, id, 6),
    roofUnits: hash(id, 7) % 3,
  }
  return {
    ...look,
    textureKey: `${look.wall}|${look.brick}|${look.trim}|${look.windowW}|${look.windowH}`,
    roof: ROOF_COLOR,
    glass: GLASS_COLOR,
    roofGiven: false,
    groundM: GROUND_FLOOR_M,
    floorM: FLOOR_M,
  }
}

/** The look of a building of a known kind: a palette colour of the kind (or the map's own facade colour). */
function kindLook(id: string, kindName: BuildingKind, traits: LookTraits): BuildingLook {
  const style = KIND_STYLES[kindName]
  const choice = pick(style.walls, id, 11)
  const [dHue, dLight] = pick(VARIANTS, id, 12)
  const given = readableWall(traits.facade_colour)
  const wall = given ? shifted(given, dHue, 0) : shifted(choice.color, dHue, dLight)
  const trim = given ? (isLight(given) ? '#f7f4ee' : '#e8e2d4') : choice.trim
  const [windowW, windowH] = pick(style.windows, id, 3)
  const roofGiven = readableRoof(traits.roof_colour)
  const brick = !given && !!choice.brick
  const shop = hash(id, 5) % 1000 < style.shop * 1000
  return {
    wall,
    brick,
    trim,
    bay: pick(style.bays, id, 4),
    windowW,
    windowH,
    shop,
    awning: pick(AWNINGS, id, 6),
    roofUnits: kindName === 'religious' || kindName === 'emergency' ? 0 : hash(id, 7) % 3,
    textureKey: `${wall}|${brick}|${trim}|${windowW}|${windowH}|${style.glass}`,
    roof: roofGiven ?? shifted(style.roof, ...pick(ROOF_VARIANTS, id, 13)),
    glass: style.glass,
    roofGiven: roofGiven !== null,
    groundM: style.groundM,
    floorM: style.floorM,
  }
}

/**
 * The look of a building. With a kind (or a facade colour) it is styled by what it is, varied by its id;
 * with neither it is exactly the two-block map's look.
 */
export function buildingLook(id: string, traits: LookTraits = {}): BuildingLook {
  if (!traits.kind && !traits.facade_colour && !traits.roof_colour) return plainLook(id)
  return kindLook(id, isKind(traits.kind) ? traits.kind : 'other', traits)
}

/** The wall colour alone (kept for whoever only needs a colour). */
export function facadeColor(id: string): string {
  return buildingLook(id).wall
}
