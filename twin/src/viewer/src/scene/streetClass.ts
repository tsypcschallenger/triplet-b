// What kind of street an OpenStreetMap class makes: which grey its asphalt is and which centreline it gets.

export type AsphaltClass = 'major' | 'minor'
export type MarkingKind = 'none' | 'dashed' | 'solid'

const MAJOR = new Set(['motorway', 'motorway_link', 'trunk', 'trunk_link', 'primary', 'primary_link', 'secondary', 'secondary_link'])
const NO_LINE = new Set(['service', 'living_street', 'pedestrian', 'track', 'path', 'footway', 'cycleway', 'steps'])
/** a residential street narrower than this (kerb to kerb, metres) is too small for a centreline */
const NARROW_M = 8

export function asphaltClass(highway: string | null | undefined): AsphaltClass {
  return highway && MAJOR.has(highway) ? 'major' : 'minor'
}

/**
 * The centreline of a two-way street: dashed on a major one and on a wide residential one, a continuous thin
 * line on a tertiary or unclassified one, none on a service street or a narrow residential one. A street whose
 * class is unknown (older recordings) keeps the dashes it always had.
 */
export function markingKind(highway: string | null | undefined, roadWidth: number, twoWay: boolean): MarkingKind {
  if (!twoWay) return 'none'
  if (!highway) return 'dashed'
  if (NO_LINE.has(highway)) return 'none'
  if (MAJOR.has(highway)) return 'dashed'
  if (highway === 'residential') return roadWidth >= NARROW_M ? 'dashed' : 'none'
  return 'solid'
}
