import { useEffect, useMemo } from 'react'
import type { CityMap } from '../recording/types'
import { groundCover } from './groundCover'
import { COVER_OFFSET } from './layers'

/** Water, parks, woods and land use of a generated city, flat on the ground under the streets (one draw call). */
export function GroundCover({ map }: { map: CityMap }) {
  const geometry = useMemo(() => groundCover(map), [map])
  useEffect(() => () => geometry?.dispose(), [geometry])
  if (!geometry) return null
  return (
    <mesh geometry={geometry} renderOrder={-1} receiveShadow>
      <meshStandardMaterial vertexColors roughness={1} depthWrite={false} polygonOffset polygonOffsetFactor={COVER_OFFSET} polygonOffsetUnits={COVER_OFFSET} />
    </mesh>
  )
}
