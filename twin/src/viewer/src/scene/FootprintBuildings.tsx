import type { ThreeEvent } from '@react-three/fiber'
import { useEffect, useMemo } from 'react'
import type { BufferGeometry, Material } from 'three'
import type { BuildingData } from '../recording/types'
import { facadeMaterial, parapetMaterial, roofMaterial } from './facadeMaterials'
import { disposeBatches, footprintBatches } from './footprintBatches'
import { SelectedFootprint } from './SelectedFootprint'

/** One merged mesh of many buildings; a click finds the building from the triangle it hit. */
function BuildingBatch({
  geometry,
  material,
  owners,
  ids,
  onSelect,
}: {
  geometry: BufferGeometry
  material: Material
  owners: Int32Array
  ids: string[]
  onSelect: (id: string) => void
}) {
  const click = (e: ThreeEvent<MouseEvent>) => {
    const id = e.faceIndex == null ? undefined : ids[owners[e.faceIndex]]
    if (id === undefined) return
    e.stopPropagation()
    onSelect(id)
  }
  return <mesh geometry={geometry} material={material} onClick={click} castShadow receiveShadow />
}

/**
 * Buildings drawn from their footprints (a generated city): walls with the same facade textures as the box
 * buildings, a flat roof and a parapet, all merged per texture (footprintBatches.ts). Click one to select it.
 */
export function FootprintBuildings({
  buildings,
  selectedId,
  onSelect,
}: {
  buildings: BuildingData[]
  selectedId: string | null
  onSelect: (id: string) => void
}) {
  const batches = useMemo(() => footprintBatches(buildings), [buildings])
  useEffect(() => () => disposeBatches(batches), [batches])
  const selected = selectedId ? buildings.find((b) => b.id === selectedId) : undefined
  const { ids } = batches

  return (
    <group>
      {batches.facades.map((f) => (
        <BuildingBatch key={f.key} geometry={f.geometry} material={facadeMaterial(f.look, f.part)} owners={f.owners} ids={ids} onSelect={onSelect} />
      ))}
      <BuildingBatch geometry={batches.roofs.geometry} material={roofMaterial()} owners={batches.roofs.owners} ids={ids} onSelect={onSelect} />
      <BuildingBatch geometry={batches.parapets.geometry} material={parapetMaterial()} owners={batches.parapets.owners} ids={ids} onSelect={onSelect} />
      {selected && <SelectedFootprint building={selected} />}
    </group>
  )
}
