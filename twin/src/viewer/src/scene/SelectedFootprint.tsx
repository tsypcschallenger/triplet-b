import { Edges } from '@react-three/drei'
import { useEffect, useMemo } from 'react'
import type { BuildingData } from '../recording/types'
import { SELECTED_COLOR } from './buildingStyle'
import { facadeMaterial } from './facadeMaterials'
import { disposeBatches, footprintBatches } from './footprintBatches'

/**
 * The selected footprint building drawn again over the merged city: its walls tinted yellow and outlined,
 * like a selected box building. Drawn a hair in front of the merged walls (polygon offset), so it wins.
 */
export function SelectedFootprint({ building }: { building: BuildingData }) {
  const batches = useMemo(() => footprintBatches([building]), [building])
  const materials = useMemo(
    () =>
      batches.facades.map((f) => {
        const m = facadeMaterial(f.look, f.part).clone() // shares the texture
        m.emissive.set(SELECTED_COLOR)
        m.emissiveIntensity = 0.18
        m.polygonOffset = true
        m.polygonOffsetFactor = -1
        m.polygonOffsetUnits = -1
        return m
      }),
    [batches],
  )
  useEffect(
    () => () => {
      disposeBatches(batches)
      for (const m of materials) m.dispose()
    },
    [batches, materials],
  )

  return (
    <group>
      {batches.facades.map((f, i) => (
        <mesh key={f.key} geometry={f.geometry} material={materials[i]}>
          <Edges color={SELECTED_COLOR} lineWidth={2} />
        </mesh>
      ))}
    </group>
  )
}
