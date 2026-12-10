import type { CityMap } from '../recording/types'
import { isGridMap } from './cityLayout'

// Which street names to write on the ground, and where. A name is written once per connected stretch of
// streets that carry it, at the middle of the stretch's longest street, along it. Only the labels near the
// camera are drawn.

export const MIN_STRETCH_M = 40
export const MIN_SEGMENT_M = 20
export const SHOW_RANGE_M = 150
export const MAX_SHOWN = 25
/** the camera must look down at least this far below the horizon (radians) */
export const MIN_PITCH = 0.35

export interface StreetLabel {
  /** index in the label list, stable for a map */
  id: number
  name: string
  /** the middle of its segment (sim metres) */
  x: number
  y: number
  /** direction of the text in sim radians, always within a quarter turn of +x so it reads left to right */
  heading: number
  /** the segment the text must fit on */
  segment: number
}

/** The direction turned by a half turn when it points leftwards, so text along it is never upside down. */
export function readable(heading: number): number {
  let h = Math.atan2(Math.sin(heading), Math.cos(heading))
  if (h > Math.PI / 2 + 1e-9) h -= Math.PI
  else if (h <= -Math.PI / 2 + 1e-9) h += Math.PI
  return h
}

/** The scale that makes text `width` metres wide fit on a segment of `segment` metres (never enlarges). */
export function fitScale(width: number, segment: number): number {
  return width <= 0 ? 1 : Math.min(1, (segment * 0.9) / width)
}

class Union {
  private parent = new Map<number, number>()
  find(a: number): number {
    let p = this.parent.get(a) ?? a
    if (p !== a) {
      p = this.find(p)
      this.parent.set(a, p)
    }
    return p
  }
  join(a: number, b: number) {
    this.parent.set(this.find(a), this.find(b))
  }
}

/** One label per named stretch of street, at least MIN_STRETCH_M long; none on a grid map or for unnamed streets. */
export function streetLabels(map: CityMap): StreetLabel[] {
  if (isGridMap(map)) return []
  const nodes = new Map(map.roads.nodes.map((n) => [n.id, n]))
  type Seg = { name: string; u: number; v: number; length: number }
  const seen = new Set<string>()
  const segs: Seg[] = []
  for (const e of map.roads.edges) {
    const name = e.name?.trim()
    if (!name) continue
    const key = e.u < e.v ? `${e.u}-${e.v}` : `${e.v}-${e.u}`
    if (seen.has(key)) continue
    seen.add(key)
    const a = nodes.get(e.u)
    const b = nodes.get(e.v)
    if (!a || !b) continue
    segs.push({ name, u: e.u, v: e.v, length: Math.hypot(b.x - a.x, b.y - a.y) })
  }
  // segments with one name that meet at a node are one stretch (the union works on segment indexes)
  const stretch = new Union()
  const firstAt = new Map<string, number>()
  segs.forEach((s, i) => {
    for (const n of [s.u, s.v]) {
      const key = `${s.name}|${n}`
      const other = firstAt.get(key)
      if (other !== undefined) stretch.join(other, i)
      else firstAt.set(key, i)
    }
  })
  const groups = new Map<number, Seg[]>()
  segs.forEach((s, i) => {
    const root = stretch.find(i)
    const list = groups.get(root)
    if (list) list.push(s)
    else groups.set(root, [s])
  })
  const out: StreetLabel[] = []
  for (const group of groups.values()) {
    const total = group.reduce((sum, s) => sum + s.length, 0)
    const longest = group.reduce((best, s) => (s.length > best.length ? s : best))
    if (total < MIN_STRETCH_M || longest.length < MIN_SEGMENT_M) continue
    const a = nodes.get(longest.u)!
    const b = nodes.get(longest.v)!
    out.push({
      id: out.length,
      name: longest.name,
      x: (a.x + b.x) / 2,
      y: (a.y + b.y) / 2,
      heading: readable(Math.atan2(b.y - a.y, b.x - a.x)),
      segment: longest.length,
    })
  }
  return out
}

export interface CameraView {
  x: number
  /** height above the ground */
  height: number
  /** sim y (world -z) */
  y: number
  /** how far below the horizon it looks, radians (negative: up) */
  pitch: number
}

/** The labels to draw now: within range of the camera, only while it looks down enough, the nearest `max`. */
export function visibleLabels(labels: StreetLabel[], cam: CameraView, range = SHOW_RANGE_M, max = MAX_SHOWN): StreetLabel[] {
  if (cam.pitch < MIN_PITCH) return []
  const scored: [number, StreetLabel][] = []
  for (const l of labels) {
    const d = Math.hypot(l.x - cam.x, l.y - cam.y, cam.height)
    if (d <= range) scored.push([d, l])
  }
  scored.sort((p, q) => p[0] - q[0])
  return scored.slice(0, max).map(([, l]) => l)
}
