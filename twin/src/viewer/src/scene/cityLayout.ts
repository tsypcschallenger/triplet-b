import type { CityMap, RoadEdge, RoadNode, StreetProfileData } from '../recording/types'

// Cross-section of a street, measured from the centreline; exported by the sim
// (app/street_profile.py) so the models sit exactly where the engines put them.
export interface StreetProfile {
  asphaltHalfWidth: number // driving lanes + parking lane, up to the kerb
  sidewalkOuter: number // where the block (grass, buildings) starts
}

export function streetProfile(map: CityMap): StreetProfile {
  return {
    asphaltHalfWidth: map.profile.kerb_m,
    sidewalkOuter: map.profile.kerb_m + map.profile.sidewalk_width_m,
  }
}

export interface Street {
  a: RoadNode
  b: RoadNode
}

/** One entry per undirected street (the graph stores both directions). */
export function streets(map: CityMap): Street[] {
  const byId = new Map(map.roads.nodes.map((n) => [n.id, n]))
  const seen = new Set<string>()
  const out: Street[] = []
  for (const e of map.roads.edges) {
    const key = e.u < e.v ? `${e.u}-${e.v}` : `${e.v}-${e.u}`
    if (seen.has(key)) continue
    seen.add(key)
    const a = byId.get(e.u)
    const b = byId.get(e.v)
    if (a && b) out.push({ a, b })
  }
  return out
}

export interface BlockRect {
  minX: number
  maxX: number
  minY: number
  maxY: number
}

const ON_LINE_M = 0.01

/**
 * Whether the streets form a full rectangular grid: every street runs along x or y, the junctions are every
 * crossing of the distinct x and y lines, and every pair of neighbouring junctions is joined by a street.
 * Only then are the cells between the lines city blocks (`blocks`); a real city's streets are not.
 */
export function isGridMap(map: CityMap): boolean {
  const { nodes, edges } = map.roads
  if (nodes.length < 4 || edges.length === 0) return false
  const byId = new Map(nodes.map((n) => [n.id, n]))
  const joined = new Set<string>()
  for (const e of edges) {
    const a = byId.get(e.u)
    const b = byId.get(e.v)
    if (!a || !b) return false
    if (Math.abs(a.x - b.x) > ON_LINE_M && Math.abs(a.y - b.y) > ON_LINE_M) return false
    joined.add(`${e.u}-${e.v}`).add(`${e.v}-${e.u}`)
  }
  const xs = [...new Set(nodes.map((n) => n.x))].sort((p, q) => p - q)
  const ys = [...new Set(nodes.map((n) => n.y))].sort((p, q) => p - q)
  if (xs.length < 2 || ys.length < 2 || xs.length * ys.length !== nodes.length) return false
  const at = new Map(nodes.map((n) => [`${n.x},${n.y}`, n.id]))
  for (let i = 0; i < xs.length; i++) {
    for (let j = 0; j < ys.length; j++) {
      const here = at.get(`${xs[i]},${ys[j]}`)
      if (here === undefined) return false
      const east = i + 1 < xs.length ? at.get(`${xs[i + 1]},${ys[j]}`) : undefined
      const north = j + 1 < ys.length ? at.get(`${xs[i]},${ys[j + 1]}`) : undefined
      if (east !== undefined && !joined.has(`${here}-${east}`)) return false
      if (north !== undefined && !joined.has(`${here}-${north}`)) return false
    }
  }
  return true
}

/** Index of the edges by `u-v`, for maps with thousands of them. */
export function edgeIndex(map: CityMap): Map<string, RoadEdge> {
  return new Map(map.roads.edges.map((e) => [`${e.u}-${e.v}`, e]))
}

/**
 * The cross-section to the right of travel u -> v: that edge's own profile, or for a one-way street seen
 * against its direction the other edge's (a one-way cross-section is symmetric), else the map's common one.
 */
export function sideProfile(edges: Map<string, RoadEdge>, fallback: StreetProfileData, u: number, v: number): StreetProfileData {
  const own = edges.get(`${u}-${v}`)
  if (own) return own.profile ?? fallback
  return edges.get(`${v}-${u}`)?.profile ?? fallback
}

/** Kerb and building line on both sides of a street, from a to b: right and left of travel a -> b. */
export interface StreetSides {
  kerbRight: number
  kerbLeft: number
  outerRight: number
  outerLeft: number
  /** cars drive both ways: it gets a dashed centreline */
  twoWay: boolean
}

export function streetSides(edges: Map<string, RoadEdge>, fallback: StreetProfileData, street: Street): StreetSides {
  const { a, b } = street
  const right = sideProfile(edges, fallback, a.id, b.id)
  // the left of a -> b is the right of b -> a; a one-way street has only one edge, the same both sides
  const left = edges.has(`${b.id}-${a.id}`) ? sideProfile(edges, fallback, b.id, a.id) : right
  const ab = edges.get(`${a.id}-${b.id}`)
  const ba = edges.get(`${b.id}-${a.id}`)
  const oneway = Boolean(ab?.oneway || ba?.oneway) || !ab || !ba
  return {
    kerbRight: right.kerb_m,
    kerbLeft: left.kerb_m,
    outerRight: right.kerb_m + right.sidewalk_width_m,
    outerLeft: left.kerb_m + left.sidewalk_width_m,
    twoWay: !oneway,
  }
}

/** City blocks of a rectangular street grid: the cells between neighbouring street lines. */
export function blocks(map: CityMap): BlockRect[] {
  const xs = [...new Set(map.roads.nodes.map((n) => n.x))].sort((p, q) => p - q)
  const ys = [...new Set(map.roads.nodes.map((n) => n.y))].sort((p, q) => p - q)
  const out: BlockRect[] = []
  for (let i = 0; i + 1 < xs.length; i++) {
    for (let j = 0; j + 1 < ys.length; j++) {
      out.push({ minX: xs[i], maxX: xs[i + 1], minY: ys[j], maxY: ys[j + 1] })
    }
  }
  return out
}

export function bounds(map: CityMap): BlockRect {
  // a loop, not Math.min(...xs): a real city has more nodes than a call takes arguments
  const out = { minX: Infinity, maxX: -Infinity, minY: Infinity, maxY: -Infinity }
  for (const n of map.roads.nodes) {
    out.minX = Math.min(out.minX, n.x)
    out.maxX = Math.max(out.maxX, n.x)
    out.minY = Math.min(out.minY, n.y)
    out.maxY = Math.max(out.maxY, n.y)
  }
  return out
}

/** The streets and every building footprint together: what the ground must cover. */
export function extent(map: CityMap): BlockRect {
  const out = bounds(map)
  for (const b of map.buildings ?? []) {
    const corners = b.footprint ?? [
      [b.x - b.width / 2, b.y - b.depth / 2],
      [b.x + b.width / 2, b.y + b.depth / 2],
    ]
    for (const [x, y] of corners) {
      out.minX = Math.min(out.minX, x)
      out.maxX = Math.max(out.maxX, x)
      out.minY = Math.min(out.minY, y)
      out.maxY = Math.max(out.maxY, y)
    }
  }
  return out
}
