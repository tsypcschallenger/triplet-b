import { useFrame, type ThreeEvent } from '@react-three/fiber'
import { Html } from '@react-three/drei'
import { useLayoutEffect, useMemo, useRef } from 'react'
import { Vector3, type Group, type Mesh } from 'three'
import type { City } from './cities'
import { lonLatToVec3 } from './geo'

export const GLOBE_RADIUS = 1
const LIFT = 1.004            // markers float just above the surface
const HIT_RADIUS = 0.042      // a generous target: cities are small on a globe
const IDLE = '#ffd166'
const HOVER = '#ff7a1a'
const SELECTED = '#7cf0c9'

/** Markers keep a readable size from far away and shrink as the camera comes close. */
export function markerScale(cameraDistance: number): number {
  return Math.max(0.35, Math.min(1.7, (cameraDistance - GLOBE_RADIUS) / 1.6))
}

interface Props {
  city: City
  hovered: boolean
  selected: boolean
  onHover: (id: string | null) => void
  onSelect: (id: string) => void
}

/** One city on the globe: a dot, a ring when hovered or selected, its name when hovered, and a target to hit. */
export function CityMarker({ city, hovered, selected, onHover, onSelect }: Props) {
  const group = useRef<Group>(null)
  const ring = useRef<Mesh>(null)
  const position = useMemo(() => {
    const p = lonLatToVec3(city.lon, city.lat, GLOBE_RADIUS * LIFT)
    return new Vector3(p.x, p.y, p.z)
  }, [city])

  // local +z points away from the globe, so flat shapes lie on its surface
  useLayoutEffect(() => {
    group.current?.lookAt(position.clone().multiplyScalar(2))
  }, [position])

  useFrame(({ camera, clock }) => {
    const g = group.current
    if (!g) return
    const base = markerScale(camera.position.length())
    const lift = hovered ? 1.5 : selected ? 1.25 : 1
    g.scale.setScalar(base * lift)
    if (ring.current) ring.current.scale.setScalar(selected ? 1 + 0.18 * Math.sin(clock.elapsedTime * 3.2) : 1)
  })

  const colour = selected ? SELECTED : hovered ? HOVER : IDLE
  const over = (e: ThreeEvent<PointerEvent>) => {
    e.stopPropagation()
    document.body.style.cursor = 'pointer'
    onHover(city.id)
  }
  const out = () => {
    document.body.style.cursor = ''
    onHover(null)
  }
  const click = (e: ThreeEvent<MouseEvent>) => {
    if (e.delta > 5) return   // the pointer was dragging the globe, not clicking a city
    e.stopPropagation()
    onSelect(city.id)
  }

  return (
    <group ref={group} position={position}>
      <mesh>
        <circleGeometry args={[0.011, 20]} />
        <meshBasicMaterial color={colour} />
      </mesh>
      {(hovered || selected) && (
        <mesh ref={ring}>
          <ringGeometry args={[0.02, 0.026, 40]} />
          <meshBasicMaterial color={colour} transparent opacity={0.95} depthWrite={false} />
        </mesh>
      )}
      <mesh onPointerOver={over} onPointerOut={out} onClick={click}>
        <sphereGeometry args={[HIT_RADIUS, 12, 8]} />
        <meshBasicMaterial transparent opacity={0} depthWrite={false} />
      </mesh>
      {hovered && (
        <Html center zIndexRange={[20, 0]} style={{ pointerEvents: 'none' }}>
          <div className="globe-label">
            {city.name}
            <span>{city.country}</span>
          </div>
        </Html>
      )}
    </group>
  )
}
