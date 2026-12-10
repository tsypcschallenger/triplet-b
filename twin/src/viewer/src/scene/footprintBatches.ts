import type { BufferGeometry } from 'three'
import type { BuildingData } from '../recording/types'
import { buildingLook, GROUND_FLOOR_M, type BuildingLook } from './buildingStyle'
import { outline } from './footprint'
import { MeshBuilder } from './meshBuilder'
import { chooseRoof, dome, orientedRect, pitchedRoof } from './roofs'

// Buildings drawn from their footprints, merged so a city of thousands takes a few hundred draw calls at
// most: one geometry per facade texture (the look's walls and windows, ground floor or upper floors), one
// for every roof and one for every parapet (coloured per building). Facade u is metres along the
// perimeter over two window bays, v the floors over two storeys, the same tiling as the box buildings,
// so the shared textures repeat themselves and no building needs its own copy.

export const PARAPET_M = 0.5

export type FacadePart = 'ground' | 'upper'

export interface FacadeBatch {
  /** names the texture: buildings with this key share one material */
  key: string
  part: FacadePart
  /** a look with this texture: what the material is made from */
  look: BuildingLook
  geometry: BufferGeometry
  /** triangle index -> index into `ids` */
  owners: Int32Array
}

export interface PlainBatch {
  geometry: BufferGeometry
  owners: Int32Array
}

export interface FootprintBatches {
  /** the building ids, in the order `owners` counts them */
  ids: string[]
  facades: FacadeBatch[]
  roofs: PlainBatch
  /** vertex coloured with each building's trim */
  parapets: PlainBatch
}

/** Height of the ground floor of a building this tall: the same split as the box buildings. */
export function groundFloorHeight(height: number, groundM = GROUND_FLOOR_M): number {
  return Math.min(groundM, height * 0.4)
}

export function facadeKey(look: BuildingLook, part: FacadePart): string {
  return part === 'ground' ? `gnd|${look.shop}|${look.textureKey}` : `win|${look.textureKey}`
}

export function footprintBatches(buildings: BuildingData[]): FootprintBatches {
  const facades = new Map<string, { part: FacadePart; look: BuildingLook; mesh: MeshBuilder }>()
  const roofs = new MeshBuilder(false, true)
  const parapets = new MeshBuilder(false, true)
  const facade = (look: BuildingLook, part: FacadePart) => {
    const key = facadeKey(look, part)
    let hit = facades.get(key)
    if (!hit) {
      hit = { part, look, mesh: new MeshBuilder(true) }
      facades.set(key, hit)
    }
    return hit.mesh
  }

  buildings.forEach((b, i) => {
    const look = buildingLook(b.id, b)
    const shape = outline(b)
    const ground = groundFloorHeight(b.height, look.groundM)
    const uPer = 2 * look.bay
    const lower = facade(look, 'ground')
    lower.owner = i
    lower.walls(shape, 0, ground, uPer, [0, 1])
    const upper = facade(look, 'upper')
    upper.owner = i
    upper.walls(shape, ground, b.height, uPer, [0, (b.height - ground) / (2 * look.floorM)])
    roofs.owner = i
    roofs.color.set(look.roof)
    const rect = orientedRect(shape)
    const kind = chooseRoof(b, shape, rect)
    if (rect && (kind === 'gabled' || kind === 'hipped')) {
      pitchedRoof(roofs, rect, b.height, kind, look.wall) // eaves over the walls: no parapet
      return
    }
    roofs.flat(shape, b.height)
    if (rect && kind === 'dome') dome(roofs, rect, b.height)
    parapets.owner = i
    parapets.color.set(look.roofGiven ? look.roof : look.trim)
    parapets.walls(shape, b.height, b.height + PARAPET_M)
  })

  const plain = (m: MeshBuilder): PlainBatch => ({ geometry: m.toGeometry(), owners: m.ownerTable() })
  return {
    ids: buildings.map((b) => b.id),
    facades: [...facades].map(([key, f]) => ({ key, part: f.part, look: f.look, geometry: f.mesh.toGeometry(), owners: f.mesh.ownerTable() })),
    roofs: plain(roofs),
    parapets: plain(parapets),
  }
}

export function disposeBatches(batches: FootprintBatches) {
  for (const f of batches.facades) f.geometry.dispose()
  batches.roofs.geometry.dispose()
  batches.parapets.geometry.dispose()
}
