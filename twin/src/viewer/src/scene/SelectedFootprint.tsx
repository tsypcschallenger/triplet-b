import { Edges } from '@react-three/drei'
import { useEffect, useMemo } from 'react'
import type { MeshStandardMaterial } from 'three'
import type { BuildingData } from '../recording/types'
import { SELECTED_COLOR } from './buildingStyle'
import { facadeMaterial, roofMaterial } from './facadeMaterials'
import { disposeBatches, footprintBatches } from './footprintBatches'

/** A copy of a shared material (same texture) tinted yellow, drawn a hair in front of the merged city. */
function tinted(base: MeshStandardMaterial): MeshStandardMaterial {
  const m = base.clone()
  m.emissive.set(SELECTED_COLOR)
  m.emissiveIntensity = 0.18
  m.polygonOffset = true
  m.polygonOffsetFactor = -1
  m.polygonOffsetUnits = -1
  return m
}

/**
 * The selected footprint building drawn again over the merged city: its walls tinted yellow and outlined,
 * like a selected box building. Drawn a hair in front of the merged walls (polygon offset), so it wins.
 */
export function SelectedFootprint({ building }: { building: BuildingData }) {
  const batches = useMemo(() => footprintBatches([building]), [building])
  const materials = useMemo(
    () =>
      batches.facades.map((f) => tinted(facadeMaterial(f.look, f.part))),
    [batches],
  )
  const roofTint = useMemo(() => tinted(roofMaterial()), [])
  useEffect(
    () => () => {
      disposeBatches(batches)
      for (const m of materials) m.dispose()
    },
    [batches, materials],
  )
  useEffect(() => () => roofTint.dispose(), [roofTint])

  return (
    <group>
      {batches.facades.map((f, i) => (
        <mesh key={f.key} geometry={f.geometry} material={materials[i]}>
          <Edges color={SELECTED_COLOR} lineWidth={2} />
        </mesh>
      ))}
      {/* the roof too, so a pitched roof is part of the highlight */}
      <mesh geometry={batches.roofs.geometry} material={roofTint}>
        <Edges color={SELECTED_COLOR} lineWidth={2} />
      </mesh>
    </group>
  )
}
