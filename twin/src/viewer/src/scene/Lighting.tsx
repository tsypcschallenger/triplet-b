import { useFrame } from '@react-three/fiber'
import { useRef } from 'react'
import type { DirectionalLight, Object3D, Vector3 } from 'three'

/** Half the side of the sun's shadow box in a generated city, metres: wide enough for the street the camera looks at. */
const FOLLOW_HALF_M = 220

/**
 * Soft sky light plus one shadow-casting sun. On the two-block map the sun covers the whole map. With `follow`
 * (a generated city, far bigger than a shadow map can cover sharply) the sun's shadow box moves with what the
 * orbit camera looks at, so the shadows near the camera are crisp and the rest of the city has none.
 */
export function Lighting({
  center,
  shadows,
  shadowMapSize,
  follow = false,
}: {
  center: [number, number, number]
  shadows: boolean
  shadowMapSize: number
  follow?: boolean
}) {
  const [cx, , cz] = center
  const sun = useRef<DirectionalLight>(null)
  const aim = useRef<Object3D>(null)
  const last = useRef({ x: NaN, z: NaN })

  useFrame(({ controls }) => {
    const light = sun.current
    const target = (controls as { target?: Vector3 } | null)?.target
    if (!follow || !light || !aim.current || !target) return
    // the box moves in steps of a few metres, so the shadows do not shimmer as the camera glides
    const x = Math.round(target.x / 8) * 8
    const z = Math.round(target.z / 8) * 8
    if (x === last.current.x && z === last.current.z) return
    last.current = { x, z }
    light.position.set(x + 120, 220, z + 80)
    aim.current.position.set(x, 0, z)
    aim.current.updateMatrixWorld()
  })

  const half = follow ? FOLLOW_HALF_M : 130
  return (
    <>
      <hemisphereLight args={['#ffffff', '#6b7a5a', 0.9]} />
      <directionalLight
        ref={sun}
        position={[cx + 60, 120, cz + 40]}
        intensity={2.2}
        castShadow={shadows}
        shadow-mapSize={[shadowMapSize, shadowMapSize]}
        shadow-camera-left={-half}
        shadow-camera-right={half}
        shadow-camera-top={half}
        shadow-camera-bottom={-half}
        shadow-camera-far={follow ? 700 : 400}
        shadow-bias={-0.0005}
      >
        <object3D ref={aim} attach="target" position={[cx, 0, cz]} />
      </directionalLight>
    </>
  )
}
