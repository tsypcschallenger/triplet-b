import type { BuildingData } from '../recording/types'
import { NAMED_KINDS } from './buildingKinds'

// Which building names are painted on walls. On the two-block map (no kinds) every name, as always. In a
// generated city a name is written only on the selected building, on the buildings the selected person
// cares about, and on places of public interest that the camera is close to.

/** How near the camera must be to a public building for its name to show, metres. */
export const NAME_RANGE_M = 120

type Located = Pick<BuildingData, 'id' | 'x' | 'y' | 'height' | 'kind'>

/** Whether a building's name is written regardless of the camera: the old map, the selected, the person's own. */
export function alwaysNamed(b: Pick<BuildingData, 'id' | 'kind'>, selectedId: string | null | undefined, highlighted: ReadonlySet<string>): boolean {
  return !b.kind || b.id === selectedId || highlighted.has(b.id)
}

/** Whether this kind of building is one whose name shows when the camera is near. */
export function namedWhenNear(kind: string | undefined): boolean {
  return !!kind && (NAMED_KINDS as readonly string[]).includes(kind)
}

/** Distance from a camera at world (x, y, z) to the middle of a building (sim x, y; world z is -y). */
export function distanceTo(b: Pick<BuildingData, 'x' | 'y' | 'height'>, camera: { x: number; y: number; z: number }): number {
  return Math.hypot(b.x - camera.x, b.height / 2 - camera.y, -b.y - camera.z)
}

/** The ids of the buildings whose names show now, in the order of `buildings`. */
export function visibleNameIds(
  buildings: readonly Located[],
  camera: { x: number; y: number; z: number },
  selectedId: string | null | undefined = null,
  highlighted: ReadonlySet<string> = new Set(),
  range = NAME_RANGE_M,
): string[] {
  const out: string[] = []
  for (const b of buildings) {
    if (alwaysNamed(b, selectedId, highlighted) || (namedWhenNear(b.kind) && distanceTo(b, camera) <= range)) out.push(b.id)
  }
  return out
}
