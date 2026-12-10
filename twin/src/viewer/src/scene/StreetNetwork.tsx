import { useEffect, useMemo } from 'react'
import type { CityMap } from '../recording/types'
import { streetNetwork } from './streetNetwork'
import { ASPHALT, CONCRETE, KERB, PAINT } from './surfaces'

/**
 * The streets of a generated city, each with its own widths, joined at junctions of any angle, merged into
 * four meshes (streetNetwork.ts): sidewalks, asphalt over them, paint over that (centrelines, crosswalks,
 * stop lines, parking bays), and the kerbs. The layers are a centimetre apart and pushed apart in depth
 * too (polygon offset), so they do not flicker when the whole city is in view.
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
        <meshStandardMaterial color={CONCRETE} polygonOffset polygonOffsetFactor={-1} polygonOffsetUnits={-1} />
      </mesh>
      <mesh geometry={g.asphalt} receiveShadow>
        <meshStandardMaterial color={ASPHALT} polygonOffset polygonOffsetFactor={-2} polygonOffsetUnits={-2} />
      </mesh>
      <mesh geometry={g.paint} receiveShadow>
        <meshStandardMaterial color={PAINT} polygonOffset polygonOffsetFactor={-3} polygonOffsetUnits={-3} />
      </mesh>
      <mesh geometry={g.kerbs} castShadow receiveShadow>
        <meshStandardMaterial color={KERB} />
      </mesh>
    </group>
  )
}
