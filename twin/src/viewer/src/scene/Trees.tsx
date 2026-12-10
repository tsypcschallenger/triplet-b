import { useLayoutEffect, useMemo, useRef } from 'react'
import { Color, type InstancedMesh, Object3D } from 'three'
import type { CityMap } from '../recording/types'
import { treeSpots, type TreeSpot } from './trees'

const TRUNK_H = 2.6
const BROADLEAF = ['#5fae56', '#4f9a4a', '#72b85d']
const CONIFER = ['#2f7a4a', '#276b40', '#3a8750']
const dummy = new Object3D()
const colour = new Color()

/** Places one instance per spot: `place` sets its position and size, `tintOf` its colour (if given). */
function useInstances(spots: TreeSpot[], place: (spot: TreeSpot, o: Object3D) => void, palette?: string[]) {
  const ref = useRef<InstancedMesh>(null)
  useLayoutEffect(() => {
    const mesh = ref.current
    if (!mesh) return
    spots.forEach((s, i) => {
      dummy.rotation.set(0, s.tint * Math.PI * 2, 0)
      place(s, dummy)
      dummy.updateMatrix()
      mesh.setMatrixAt(i, dummy.matrix)
      if (palette) mesh.setColorAt(i, colour.set(palette[Math.min(palette.length - 1, Math.floor(s.tint * palette.length))]))
    })
    mesh.instanceMatrix.needsUpdate = true
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true
    mesh.computeBoundingSphere()
  }, [spots, place, palette])
  return ref
}

const placeTrunk = (s: TreeSpot, o: Object3D) => {
  o.position.set(s.x, (TRUNK_H / 2) * s.scale, -s.y)
  o.scale.setScalar(s.scale)
}
const placeBroadleaf = (s: TreeSpot, o: Object3D) => {
  o.position.set(s.x, (TRUNK_H + 1.6) * s.scale, -s.y)
  o.scale.set(s.scale, s.scale * 0.9, s.scale)
}
const placeConifer = (s: TreeSpot, o: Object3D) => {
  o.position.set(s.x, (TRUNK_H + 3) * s.scale, -s.y)
  o.scale.setScalar(s.scale)
}

/** Trees of a generated city: one instanced mesh each for trunks, round crowns and cones (cones for woods). */
export function Trees({ map }: { map: CityMap }) {
  const spots = useMemo(() => treeSpots(map), [map])
  const broad = useMemo(() => spots.filter((s) => s.kind === 'broadleaf'), [spots])
  const cones = useMemo(() => spots.filter((s) => s.kind === 'conifer'), [spots])
  const trunkRef = useInstances(spots, placeTrunk)
  const broadRef = useInstances(broad, placeBroadleaf, BROADLEAF)
  const coneRef = useInstances(cones, placeConifer, CONIFER)
  if (spots.length === 0) return null
  return (
    <group>
      <instancedMesh key={`t${spots.length}`} ref={trunkRef} args={[undefined, undefined, spots.length]} castShadow>
        <cylinderGeometry args={[0.22, 0.32, TRUNK_H, 6]} />
        <meshStandardMaterial color="#6b4f35" roughness={1} />
      </instancedMesh>
      {broad.length > 0 && (
      <instancedMesh key={`b${broad.length}`} ref={broadRef} args={[undefined, undefined, broad.length]} castShadow>
        <icosahedronGeometry args={[2.8, 1]} />
        <meshStandardMaterial roughness={1} flatShading />
      </instancedMesh>
      )}
      {cones.length > 0 && (
      <instancedMesh key={`c${cones.length}`} ref={coneRef} args={[undefined, undefined, cones.length]} castShadow>
        <coneGeometry args={[2.1, 6, 8]} />
        <meshStandardMaterial roughness={1} flatShading />
      </instancedMesh>
      )}
    </group>
  )
}
