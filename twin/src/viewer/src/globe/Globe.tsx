import { Canvas, useFrame, useThree, type ThreeEvent } from '@react-three/fiber'
import { OrbitControls, Stars } from '@react-three/drei'
import { useEffect, useMemo, useRef } from 'react'
import { BackSide, CanvasTexture, SRGBColorSpace, Vector3 } from 'three'
import { CITIES, type City } from './cities'
import { CityMarker, GLOBE_RADIUS } from './CityMarker'
import { lonLatToVec3 } from './geo'
import { makeEarthCanvas } from './landTexture'

const MIN_DISTANCE = 1.18
const MAX_DISTANCE = 6
const START_DISTANCE = 3.4
const FLY_DISTANCE = 2.1   // how close the camera comes to a chosen city

/** The Earth: the land outline painted once on a sphere. Pointer events stop here, so a city on the far side is never hit. */
function Earth() {
  const gl = useThree((s) => s.gl)
  const texture = useMemo(() => {
    const t = new CanvasTexture(makeEarthCanvas())
    t.colorSpace = SRGBColorSpace
    t.anisotropy = gl.capabilities.getMaxAnisotropy()
    return t
  }, [gl])
  useEffect(() => () => texture.dispose(), [texture])
  const stop = (e: ThreeEvent<PointerEvent | MouseEvent>) => e.stopPropagation()
  return (
    <>
      <mesh onPointerOver={stop} onPointerMove={stop} onClick={stop}>
        <sphereGeometry args={[GLOBE_RADIUS, 96, 64]} />
        <meshBasicMaterial map={texture} />
      </mesh>
      {/* a soft halo: a slightly larger sphere seen from inside */}
      <mesh scale={1.06}>
        <sphereGeometry args={[GLOBE_RADIUS, 48, 32]} />
        <meshBasicMaterial color="#5aa8ff" transparent opacity={0.16} side={BackSide} depthWrite={false} />
      </mesh>
    </>
  )
}

/** Rotates more slowly the closer you are, turns on its own while nobody is choosing, and flies to a chosen city. */
function Rig({ target, idle }: { target: City | null; idle: boolean }) {
  const controls = useRef<{ autoRotate: boolean; autoRotateSpeed: number; rotateSpeed: number; zoomSpeed: number } | null>(null)
  const goal = useMemo(() => {
    if (!target) return null
    const p = lonLatToVec3(target.lon, target.lat, 1)
    return new Vector3(p.x, p.y, p.z)
  }, [target])
  const flying = useRef(false)
  useEffect(() => {
    flying.current = goal !== null
  }, [goal])

  useFrame(({ camera }, dt) => {
    const c = controls.current
    const distance = camera.position.length()
    if (c) {
      c.rotateSpeed = Math.max(0.12, Math.min(0.9, (distance - GLOBE_RADIUS) * 0.4))
      c.zoomSpeed = 0.8
      c.autoRotate = idle && !goal
      c.autoRotateSpeed = 0.5
    }
    if (!goal || !flying.current) return
    const k = 1 - Math.exp(-dt * 3.5)
    const direction = camera.position.clone().normalize().lerp(goal, k).normalize()
    const towards = Math.min(distance, FLY_DISTANCE)
    camera.position.copy(direction.multiplyScalar(distance + (towards - distance) * k))
    if (camera.position.clone().normalize().distanceTo(goal) < 0.004 && Math.abs(camera.position.length() - towards) < 0.01) flying.current = false
  })

  return (
    <OrbitControls
      ref={controls as never}
      enablePan={false}
      enableDamping
      dampingFactor={0.08}
      minDistance={MIN_DISTANCE}
      maxDistance={MAX_DISTANCE}
      onStart={() => { flying.current = false }}   // a drag by hand ends the flight
    />
  )
}

interface Props {
  hoveredId: string | null
  selectedId: string | null
  onHover: (id: string | null) => void
  onSelect: (id: string) => void
}

/** The globe you choose a city on: drag to turn it, scroll or pinch to zoom, hover a city to see it, click to choose it. */
export function Globe({ hoveredId, selectedId, onHover, onSelect }: Props) {
  const selected = CITIES.find((c) => c.id === selectedId) ?? null
  return (
    <Canvas camera={{ position: [START_DISTANCE * 0.9, 0.9, START_DISTANCE * 0.5], fov: 42, near: 0.05, far: 60 }} dpr={[1, 2]}>
      <color attach="background" args={['#050914']} />
      <Stars radius={30} depth={18} count={3500} factor={3} saturation={0} fade speed={0.4} />
      <Earth />
      {CITIES.map((city) => (
        <CityMarker key={city.id} city={city} hovered={hoveredId === city.id} selected={selectedId === city.id} onHover={onHover} onSelect={onSelect} />
      ))}
      <Rig target={selected} idle={hoveredId === null} />
    </Canvas>
  )
}
