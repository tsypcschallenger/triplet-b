import type { CityMap, RoadEdge, RoadNode, StreetProfileData } from '../recording/types'
import type { Point } from './footprint'

// Small maps and footprints for the tests: the two-block grid, a few irregular junctions, an L-shaped building.

export const PROFILE: StreetProfileData = { lane_width_m: 3.5, driving_outer_m: 3.5, parking_lane_m: 2.5, kerb_m: 6, sidewalk_width_m: 3 }

const node = (id: number, x: number, y: number): RoadNode => ({ id, x, y, has_light: false })

/** Both directions of every street, with the given profile per street (or none: older recordings). */
function twoWay(pairs: [number, number][], nodes: RoadNode[], profile?: (u: number, v: number) => StreetProfileData | undefined): RoadEdge[] {
  const at = new Map(nodes.map((n) => [n.id, n]))
  return pairs.flatMap(([a, b]) =>
    [
      [a, b],
      [b, a],
    ].map(([u, v]) => ({
      u,
      v,
      length: Math.hypot(at.get(v)!.x - at.get(u)!.x, at.get(v)!.y - at.get(u)!.y),
      lanes: 1,
      oneway: false,
      profile: profile?.(u, v),
    })),
  )
}

export function mapOf(nodes: RoadNode[], edges: RoadEdge[]): CityMap {
  return { lane_width_m: 3.5, roads: { nodes, edges }, parking: [], profile: PROFILE, crosswalks: [], stop_lines: [] }
}

/** world/map.py: n1 n2 n3 on y = 0, n4 n5 n6 on y = 80, 80 m apart. */
export function twoBlocks(): CityMap {
  const nodes = [node(1, 0, 0), node(2, 80, 0), node(3, 160, 0), node(4, 0, 80), node(5, 80, 80), node(6, 160, 80)]
  const streets: [number, number][] = [[1, 2], [2, 3], [4, 5], [5, 6], [1, 4], [2, 5], [3, 6]]
  return mapOf(nodes, twoWay(streets, nodes, () => PROFILE))
}

/** The two-block map turned by 30 degrees: still a grid, but not along the axes. */
export function rotatedBlocks(): CityMap {
  const m = twoBlocks()
  const c = Math.cos(Math.PI / 6)
  const s = Math.sin(Math.PI / 6)
  return mapOf(m.roads.nodes.map((n) => node(n.id, n.x * c - n.y * s, n.x * s + n.y * c)), m.roads.edges)
}

/** A Y junction: node 0 at the origin, arms to the east, north-west and south-west. */
export function yJunction(profile?: (u: number, v: number) => StreetProfileData | undefined): CityMap {
  const nodes = [node(0, 0, 0), node(1, 60, 0), node(2, -40, 40), node(3, -30, -50)]
  return mapOf(nodes, twoWay([[0, 1], [0, 2], [0, 3]], nodes, profile))
}

export { node, twoWay }

/** An L: 20 by 10 along the bottom, plus 10 by 10 over its left end, 300 m2, counter-clockwise. */
export const L_SHAPE: Point[] = [
  [0, 0],
  [20, 0],
  [20, 10],
  [10, 10],
  [10, 20],
  [0, 20],
]

/** The points turned by `angle` about the origin, then moved by (dx, dy). */
export function turned(points: Point[], angle: number, dx = 0, dy = 0): Point[] {
  const c = Math.cos(angle)
  const s = Math.sin(angle)
  return points.map(([x, y]) => [x * c - y * s + dx, x * s + y * c + dy])
}
