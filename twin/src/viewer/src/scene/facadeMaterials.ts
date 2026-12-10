import { DoubleSide, MeshStandardMaterial } from 'three'
import type { BuildingLook } from './buildingStyle'
import { groundTexture, windowsTexture } from './facadeTextures'
import { facadeKey, type FacadePart } from './footprintBatches'

// The materials of the footprint buildings, made once per facade texture and shared by every building
// with that look. The textures are the box buildings' own (facadeTextures.ts), left at a repeat of 1:
// the geometry's uv already counts the tiles.

export const ROOF_COLOR = '#6d7175'

const facades = new Map<string, MeshStandardMaterial>()
let roof: MeshStandardMaterial | null = null
let parapet: MeshStandardMaterial | null = null

export function facadeMaterial(look: BuildingLook, part: FacadePart): MeshStandardMaterial {
  const key = facadeKey(look, part)
  let m = facades.get(key)
  if (!m) {
    m = new MeshStandardMaterial({ map: part === 'ground' ? groundTexture(look) : windowsTexture(look), roughness: 0.85 })
    facades.set(key, m)
  }
  return m
}

export function roofMaterial(): MeshStandardMaterial {
  roof ??= new MeshStandardMaterial({ color: ROOF_COLOR, roughness: 0.95 })
  return roof
}

/** Seen from inside too: the roof is below the parapet's top. */
export function parapetMaterial(): MeshStandardMaterial {
  parapet ??= new MeshStandardMaterial({ vertexColors: true, roughness: 0.8, side: DoubleSide })
  return parapet
}
