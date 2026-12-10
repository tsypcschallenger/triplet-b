import { useMemo } from 'react'
import type { BuildingData } from '../recording/types'
import { Building } from './Building'
import { drawAsBox } from './footprint'
import { FootprintBuildings } from './FootprintBuildings'

/**
 * The buildings the engine knows, each drawn in its own look; the selected one is outlined. On a grid map
 * (the two-block map) every rectangle is the detailed box building; anything else, and every building of a
 * generated city, is drawn from its footprint, merged (FootprintBuildings).
 */
export function Buildings({
  buildings,
  gridMap,
  selectedId,
  onSelect,
}: {
  buildings: BuildingData[]
  gridMap: boolean
  selectedId: string | null
  onSelect: (id: string) => void
}) {
  const [boxes, footprints] = useMemo(() => {
    const box: BuildingData[] = []
    const rest: BuildingData[] = []
    for (const b of buildings) (drawAsBox(b, gridMap) ? box : rest).push(b)
    return [box, rest]
  }, [buildings, gridMap])

  return (
    <group>
      {boxes.map((b) => (
        <Building key={b.id} spec={b} selected={b.id === selectedId} onSelect={onSelect} />
      ))}
      {footprints.length > 0 && <FootprintBuildings buildings={footprints} selectedId={selectedId} onSelect={onSelect} />}
    </group>
  )
}
