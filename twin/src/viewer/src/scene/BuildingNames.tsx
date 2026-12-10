import { useFrame } from '@react-three/fiber'
import { useEffect, useMemo, useRef, useState } from 'react'
import type { BuildingData, PlaceData } from '../recording/types'
import { namedWhenNear, visibleNameIds } from './nameVisibility'
import { type Highlight, type PlaceRole, roleOf } from './placeLabels'
import { makeWallTexture } from './wallTexture'
import { wallFaces } from './wallFaces'

/** The wall sign's icon for a kind of building that has a name but no place of its own. */
const KIND_CATEGORY: Record<string, string> = { medical: 'hospital', education: 'school', religious: 'worship' }
const CHECK_EVERY_FRAMES = 8

/** One building's name, painted on all four of its walls. */
function BuildingName({ building, place, role }: { building: BuildingData; place: PlaceData; role: PlaceRole }) {
  const texture = useMemo(() => makeWallTexture(place.name, place.category, role), [place.name, place.category, role])
  useEffect(() => () => texture.dispose(), [texture])
  const faces = useMemo(() => wallFaces(building), [building])
  return (
    <group>
      {faces.map((f) => (
        <mesh key={f.side} position={f.position} rotation={[0, f.rotationY, 0]} renderOrder={2}>
          <planeGeometry args={[f.width, f.height]} />
          <meshBasicMaterial map={texture} transparent toneMapped={false} polygonOffset polygonOffsetFactor={-2} />
        </mesh>
      ))}
    </group>
  )
}

/** The place a building's sign is made from: its own place, or (a named public building) its map name. */
function placeFor(b: BuildingData, byBuilding: Map<string, PlaceData>): PlaceData | undefined {
  const place = byBuilding.get(b.id)
  if (place) return place
  if (b.name && namedWhenNear(b.kind)) return { id: b.id, name: b.name, category: KIND_CATEGORY[b.kind ?? ''] ?? 'other', x: b.x, y: b.y, building_id: b.id }
  return undefined
}

/**
 * A place's name is written on each of its building's walls (no floating tags). On the two-block map every
 * place shows; in a generated city only the selected building, the selected person's destination, home and
 * duty place, and public buildings (medical, emergency, education, religious, civic, hospitality) within
 * about 120 m of the camera (nameVisibility.ts), so names do not pile up over a thousand buildings.
 */
export function BuildingNames({
  buildings,
  places,
  highlight,
  selectedBuildingId = null,
}: {
  buildings: BuildingData[]
  places: PlaceData[]
  highlight: Highlight
  selectedBuildingId?: string | null
}) {
  const byBuilding = useMemo(() => new Map(places.filter((p) => p.building_id).map((p) => [p.building_id as string, p])), [places])
  // only buildings that can have a sign are looked at each time the camera moves
  const named = useMemo(() => buildings.filter((b) => placeFor(b, byBuilding)), [buildings, byBuilding])
  const highlighted = useMemo(() => {
    const ids = new Set<string>()
    for (const p of places) if (p.building_id && roleOf(p, highlight) !== 'plain') ids.add(p.building_id)
    return ids
  }, [places, highlight])
  const [shown, setShown] = useState<string[]>([])
  const key = useRef('')
  const frames = useRef(0)

  useFrame(({ camera }) => {
    frames.current = (frames.current + 1) % CHECK_EVERY_FRAMES
    if (frames.current !== 1) return
    const ids = visibleNameIds(named, camera.position, selectedBuildingId, highlighted)
    const k = ids.join(',')
    if (k === key.current) return
    key.current = k
    setShown(ids)
  })

  const visible = useMemo(() => new Set(shown), [shown])
  return (
    <>
      {named.map((b) => {
        const place = placeFor(b, byBuilding)
        return place && visible.has(b.id) ? <BuildingName key={b.id} building={b} place={place} role={roleOf(place, highlight)} /> : null
      })}
    </>
  )
}
