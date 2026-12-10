import { Color } from 'three'
import { describe, expect, it } from 'vitest'
import type { GroundArea } from '../recording/types'
import { COVER_Y } from './layers'
import { GROUND_COLOURS, drawableGround, groundColour, groundCover, groundOutline } from './groundCover'
import { twoBlocks, yJunction } from './testMaps'

const square = (x: number, y: number, s: number): [number, number][] => [[x, y], [x + s, y], [x + s, y + s], [x, y + s]]
const withGround = (ground: GroundArea[]) => ({ ...yJunction(), ground })

function area(g: NonNullable<ReturnType<typeof groundCover>>): number {
  const p = g.getAttribute('position')
  let total = 0
  for (let i = 0; i < p.count; i += 3) {
    const [ax, ay, bx, by, cx, cy] = [p.getX(i), -p.getZ(i), p.getX(i + 1), -p.getZ(i + 1), p.getX(i + 2), -p.getZ(i + 2)]
    total += Math.abs((bx - ax) * (cy - ay) - (cx - ax) * (by - ay)) / 2
  }
  return total
}

describe('groundColour', () => {
  it('has the colour of each kind, and a fallback for an unknown one', () => {
    expect(groundColour('water')).toBe('#5aa9d6')
    expect(groundColour('park')).toBe('#7fc46b')
    expect(groundColour('wood')).toBe('#4f9a55')
    expect(groundColour('farmland')).toBe('#c9d27a')
    expect(groundColour('sand')).toBe('#e6d8a8')
    expect(groundColour('mystery')).toBe(GROUND_COLOURS.other)
  })
})

describe('groundOutline', () => {
  it('drops repeated corners and the closing point, and refuses what is not an area', () => {
    expect(groundOutline([...square(0, 0, 10), [0, 0]])).toHaveLength(4)
    expect(groundOutline([[0, 0], [10, 0]])).toBeNull()
    expect(groundOutline([[0, 0], [10, 0], [20, 0]])).toBeNull()
  })
})

describe('groundCover', () => {
  it('triangulates a concave polygon to exactly its area, flat at the cover height', () => {
    const L: [number, number][] = [[0, 0], [20, 0], [20, 10], [10, 10], [10, 20], [0, 20]] // 300 m2
    const g = groundCover(withGround([{ kind: 'park', outline: L }]))!
    expect(area(g)).toBeCloseTo(300)
    const p = g.getAttribute('position')
    for (let i = 0; i < p.count; i++) expect(p.getY(i)).toBeCloseTo(COVER_Y, 5)
    const n = g.getAttribute('normal')
    for (let i = 0; i < n.count; i++) expect(n.getY(i)).toBeGreaterThan(0.99)
  })

  it('keeps the data order and gives each triangle its own kind colour', () => {
    const g = groundCover(withGround([{ kind: 'water', outline: square(0, 0, 10) }, { kind: 'park', outline: square(5, 5, 10) }]))!
    const c = g.getAttribute('color')
    const first = new Color(GROUND_COLOURS.water)
    const last = new Color(GROUND_COLOURS.park)
    expect([c.getX(0), c.getY(0), c.getZ(0)]).toEqual([first.r, first.g, first.b].map((v) => Math.fround(v)))
    const end = c.count - 1
    expect([c.getX(end), c.getY(end), c.getZ(end)]).toEqual([last.r, last.g, last.b].map((v) => Math.fround(v)))
  })

  it('is empty without ground data and on the grid map', () => {
    expect(groundCover(yJunction())).toBeNull()
    expect(groundCover(withGround([]))).toBeNull()
    expect(groundCover({ ...twoBlocks(), ground: [{ kind: 'park', outline: square(0, 0, 10) }] })).toBeNull()
    expect(drawableGround({ ...twoBlocks(), ground: [{ kind: 'park', outline: square(0, 0, 10) }] })).toEqual([])
  })
})
