import { useMemo } from 'react'
import type { CityMap } from '../recording/types'
import { blocks, bounds, extent, isGridMap, streetProfile, streets } from './cityLayout'
import { Buildings } from './Buildings'
import { CityBlock } from './CityBlock'
import { Drains } from './Drains'
import { Crosswalk } from './Crosswalk'
import { atmosphere } from './atmosphere'
import { Ground } from './Ground'
import { EdgeFade } from './EdgeFade.tsx'
import { GroundCover } from './GroundCover.tsx'
import { Kerbs } from './Kerbs'
import { ParkingBay } from './ParkingBay'
import { Station } from './Station'
import { StopLine } from './StopLine'
import { StreetNames } from './StreetNames.tsx'
import { StreetNetwork } from './StreetNetwork.tsx'
import { Trees } from './Trees.tsx'
import { StreetSegment } from './StreetSegment'
import { PedestrianSignals } from './PedestrianSignals'
import { TrafficLights } from './TrafficLights'

/**
 * Everything that does not move except the signal lamps: ground, streets, markings, parking bays, blocks, buildings, stations, lights, drains.
 * A grid map (the two-block map) is drawn street by street with lawns in its blocks; any other map (a generated city) gets its
 * streets merged, each with its own widths (StreetNetwork), the ground cover (water, parks, land use) and a neutral ground under them,
 * street names, trees, and no blocks: only a grid has them.
 */
export function StaticCity({
  map,
  selectedBuildingId,
  onSelectBuilding,
  selectedDrainId,
  onSelectDrain,
}: {
  map: CityMap
  selectedBuildingId: string | null
  onSelectBuilding: (id: string) => void
  selectedDrainId: string | null
  onSelectDrain: (id: string) => void
}) {
  const grid = useMemo(() => isGridMap(map), [map])
  const profile = useMemo(() => streetProfile(map), [map])
  const streetList = useMemo(() => (grid ? streets(map) : []), [map, grid])
  const blockList = useMemo(() => (grid ? blocks(map) : []), [map, grid])
  const area = useMemo(() => (grid ? bounds(map) : extent(map)), [map, grid])

  return (
    <group>
      <Ground area={area} apron={grid ? profile.sidewalkOuter : 0} concrete={grid} half={grid ? undefined : atmosphere(area).groundHalf} />
      {!grid && <GroundCover map={map} />}
      {!grid && <EdgeFade area={area} />}
      {grid ? (
        <>
          {streetList.map((s) => (
            <group key={`${s.a.id}-${s.b.id}`}>
              <StreetSegment street={s} halfWidth={profile.asphaltHalfWidth} />
              <Kerbs street={s} kerbOffset={profile.asphaltHalfWidth} inset={profile.sidewalkOuter} />
            </group>
          ))}
          {map.crosswalks.map((cw) => (
            <Crosswalk key={cw.id} data={cw} sidewalkWidth={map.profile.sidewalk_width_m} />
          ))}
          {map.parking.map((p) =>
            // recordings made before bays carried their size have no markings
            p.length && p.width ? (
              <ParkingBay key={p.id} x={p.x} y={p.y} heading={p.heading} length={p.length} width={p.width} />
            ) : null,
          )}
          {map.stop_lines.map((s) => (
            <StopLine key={`${s.approach[0]}-${s.approach[1]}`} data={s} />
          ))}
        </>
      ) : (
        <>
          <StreetNetwork map={map} />
          <StreetNames map={map} />
          <Trees map={map} />
        </>
      )}
      {blockList.map((rect, i) => (
        <CityBlock key={i} rect={rect} inset={profile.sidewalkOuter} seed={i + 1} withBuildings={!map.buildings} />
      ))}
      {map.buildings && <Buildings buildings={map.buildings} gridMap={grid} selectedId={selectedBuildingId} onSelect={onSelectBuilding} />}
      {(map.stations ?? []).map((st) => (
        <Station key={st.id} data={st} />
      ))}
      <TrafficLights map={map} />
      <PedestrianSignals map={map} />
      <Drains zones={map.flood_zones ?? []} selectedId={selectedDrainId} onSelect={onSelectDrain} />
    </group>
  )
}
