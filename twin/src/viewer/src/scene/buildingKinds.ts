import { BUILDING_KINDS } from '../recording/types'

// What each kind of building looks like in a generated city: a few wall colours with their trim, the
// windows, the glass, a roof colour and how the floors are cut. buildingStyle.ts picks from these by id.

export type BuildingKind = (typeof BUILDING_KINDS)[number]

export interface WallChoice {
  color: string
  trim: string
  brick?: boolean
}

export interface KindStyle {
  walls: WallChoice[]
  /** window width and height as a share of a bay and a floor */
  windows: [number, number][]
  glass: string
  roof: string
  /** chance (0..1) that the ground floor is a shop front */
  shop: number
  /** ground floor height in metres, at most 40 percent of the building */
  groundM: number
  /** floor to floor, metres: a tall floor makes few, tall windows */
  floorM: number
  /** the metres between window centres to pick from */
  bays: number[]
}

const BAYS = [2.6, 3.0, 3.4]

export const KIND_STYLES: Record<BuildingKind, KindStyle> = {
  residential: {
    walls: [
      { color: '#f1e6d2', trim: '#fbf8f2' },
      { color: '#ead7c0', trim: '#f7f4ee' },
      { color: '#f4efe6', trim: '#d8d2c6' },
      { color: '#dfa98c', trim: '#f7f4ee' },
      { color: '#b4694a', trim: '#f0e4d4', brick: true },
    ],
    windows: [[0.4, 0.62], [0.45, 0.6]],
    glass: '#26405a',
    roof: '#b0644a',
    shop: 0.12,
    groundM: 3.4,
    floorM: 3.0,
    bays: BAYS,
  },
  commercial: {
    walls: [
      { color: '#a9b7c3', trim: '#e9eef2' },
      { color: '#c5cacd', trim: '#5b6670' },
      { color: '#8fa4b8', trim: '#e9eef2' },
      { color: '#d6d3cb', trim: '#4a5058' },
    ],
    windows: [[0.78, 0.55], [0.7, 0.5]],
    glass: '#3d6b8c',
    roof: '#9aa4ac',
    shop: 1,
    groundM: 4.8,
    floorM: 3.4,
    bays: [3.0, 3.4],
  },
  industrial: {
    walls: [
      { color: '#9aa59b', trim: '#d4d8d2' },
      { color: '#a9afa3', trim: '#3d433f' },
      { color: '#8d9a92', trim: '#d4d8d2' },
    ],
    windows: [[0.24, 0.2]],
    glass: '#3a4a54',
    roof: '#7d8580',
    shop: 0,
    groundM: 4.0,
    floorM: 5.0,
    bays: [3.4],
  },
  civic: {
    walls: [
      { color: '#d9cdb1', trim: '#f2ede0' },
      { color: '#cfc2a3', trim: '#f2ede0' },
      { color: '#e0d6bd', trim: '#8a7f68' },
    ],
    windows: [[0.4, 0.66]],
    glass: '#2d4a66',
    roof: '#8a8478',
    shop: 0,
    groundM: 4.4,
    floorM: 3.8,
    bays: BAYS,
  },
  education: {
    walls: [
      { color: '#a8553f', trim: '#f0e4d4', brick: true },
      { color: '#b3623f', trim: '#f0e4d4', brick: true },
      { color: '#dcb465', trim: '#fbf5e6' },
      { color: '#e3bf72', trim: '#fbf5e6' },
    ],
    windows: [[0.55, 0.6]],
    glass: '#2d4a66',
    roof: '#8e6e5c',
    shop: 0,
    groundM: 3.6,
    floorM: 3.4,
    bays: [2.6, 3.0],
  },
  religious: {
    walls: [
      { color: '#f7f3ea', trim: '#c8b78f' },
      { color: '#e9d9b6', trim: '#f7f3ea' },
    ],
    windows: [[0.16, 0.5]],
    glass: '#3b5f7a',
    roof: '#5f9aa0',
    shop: 0,
    groundM: 4.0,
    floorM: 6.5,
    bays: [3.4],
  },
  medical: {
    walls: [
      { color: '#f4f7f9', trim: '#2b7fbf' },
      { color: '#e8f0f5', trim: '#2b7fbf' },
    ],
    windows: [[0.55, 0.55]],
    glass: '#3a7ca5',
    roof: '#c4d0da',
    shop: 0,
    groundM: 4.0,
    floorM: 3.4,
    bays: [3.0],
  },
  emergency: {
    walls: [
      { color: '#b83a30', trim: '#ffffff' },
      { color: '#f1f1ef', trim: '#c0392b' },
      { color: '#2e5c9a', trim: '#ffffff' },
    ],
    windows: [[0.5, 0.5]],
    glass: '#26405a',
    roof: '#8c7f78',
    shop: 0,
    groundM: 4.2,
    floorM: 3.6,
    bays: [3.4],
  },
  hospitality: {
    walls: [
      { color: '#efc8c0', trim: '#fbf3ee' },
      { color: '#ecd4a6', trim: '#fbf3ee' },
      { color: '#f2dcc0', trim: '#c47b5c' },
    ],
    windows: [[0.5, 0.6], [0.4, 0.62]],
    glass: '#2d4a66',
    roof: '#b86b4f',
    shop: 0.3,
    groundM: 4.2,
    floorM: 3.2,
    bays: [2.6, 3.0],
  },
  transport: {
    walls: [
      { color: '#8d959c', trim: '#dfe3e6' },
      { color: '#a1a8ad', trim: '#3a4046' },
      { color: '#7b848b', trim: '#dfe3e6' },
    ],
    windows: [[0.8, 0.4]],
    glass: '#4b6a80',
    roof: '#6a7279',
    shop: 0,
    groundM: 4.5,
    floorM: 4.2,
    bays: [3.4],
  },
  other: {
    walls: [
      { color: '#f3ecdd', trim: '#f9f6ef' },
      { color: '#e6d3b3', trim: '#f2efe8' },
      { color: '#dcb89a', trim: '#f4eee4' },
      { color: '#cfd6d6', trim: '#5b5148' },
    ],
    windows: [[0.5, 0.55], [0.4, 0.62]],
    glass: '#26405a',
    roof: '#a59b8e',
    shop: 0.2,
    groundM: 3.8,
    floorM: 3.2,
    bays: BAYS,
  },
}

export function isKind(kind: string | undefined | null): kind is BuildingKind {
  return !!kind && (BUILDING_KINDS as readonly string[]).includes(kind)
}

/** Kinds whose name is worth painting on the walls of a city: places the public goes to. */
export const NAMED_KINDS: readonly BuildingKind[] = ['medical', 'emergency', 'education', 'religious', 'civic', 'hospitality']

/** A readable label for a kind ("Medical", "Education"). */
export function kindLabel(kind: string | undefined | null): string | null {
  if (!kind) return null
  return kind.charAt(0).toUpperCase() + kind.slice(1)
}
