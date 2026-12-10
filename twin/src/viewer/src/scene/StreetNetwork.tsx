import { useEffect, useMemo } from 'react'
import type { CityMap } from '../recording/types'
import { ASPHALT_OFFSET, PAINT_OFFSET, SIDEWALK_OFFSET } from './layers'
import { streetNetwork } from './streetNetwork'
import { ASPHALT_MAJOR, ASPHALT_MINOR, KERB_LIGHT, PAINT, SIDEWALK } from './surfaces'

/**
 * The streets of a generated city, each with its own widths, joined at junctions of any angle, merged into
 * a few meshes (streetNetwork.ts): light sidewalks, asphalt over them (lighter grey for major streets, dark for
 * the rest), paint over that (centrelines, crosswalks, stop lines, parking bays), and light kerbs. The layers
 * are centimetres apart (layers.ts) and pushed apart in depth too (polygon offset), so they do not flicker
 * when the whole city is in view.
 */
export function StreetNetwork({ map }: { map: CityMap }) {
  const g = useMemo(() => streetNetwork(map), [map])
  useEffect(
    () => () => {
      for (const geometry of Object.values(g)) geometry.dispose()
    },
    [g],
  )
  return (
    <group>
      <mesh geometry={g.sidewalks} receiveShadow>
        <meshStandardMaterial color={SIDEWALK} roughness={1} polygonOffset polygonOffsetFactor={SIDEWALK_OFFSET} polygonOffsetUnits={SIDEWALK_OFFSET} />
      </mesh>
      <mesh geometry={g.asphalt} receiveShadow>
        <meshStandardMaterial color={ASPHALT_MINOR} roughness={1} polygonOffset polygonOffsetFactor={ASPHALT_OFFSET} polygonOffsetUnits={ASPHALT_OFFSET} />
      </mesh>
      <mesh geometry={g.asphaltMajor} receiveShadow>
        <meshStandardMaterial color={ASPHALT_MAJOR} roughness={1} polygonOffset polygonOffsetFactor={ASPHALT_OFFSET} polygonOffsetUnits={ASPHALT_OFFSET} />
      </mesh>
      <mesh geometry={g.paint} receiveShadow>
        <meshStandardMaterial color={PAINT} roughness={0.9} polygonOffset polygonOffsetFactor={PAINT_OFFSET} polygonOffsetUnits={PAINT_OFFSET} />
      </mesh>
      <mesh geometry={g.kerbs} castShadow receiveShadow>
        <meshStandardMaterial color={KERB_LIGHT} roughness={1} />
      </mesh>
    </group>
  )
}
