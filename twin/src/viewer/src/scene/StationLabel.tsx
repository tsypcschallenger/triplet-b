import { Html } from '@react-three/drei'
import { useFrame } from '@react-three/fiber'
import { useMemo, useRef } from 'react'
import { Vector3, type Group } from 'three'
import type { StationKind } from '../recording/types'
import { markerDetail } from './markerLayout'
import './sceneMarker.css'

/** The dot colour of each kind of station: the one thing on the tag that says what it is. */
export const STATION_TONE: Record<StationKind, string> = {
  hospital: '#e5484d',
  police_station: '#3b6fd4',
  fire_station: '#f08a24',
}

/**
 * A station's name as a small dark tag with a dot in the colour of its kind. Up close it is the name,
 * from 70 m on the name is smaller, and from 200 m it is just the dot, so a city seen whole is not covered
 * in labels. The detail is set on the element from the frame loop, only when it changes.
 */
export function StationLabel({ position, kind, text }: { position: [number, number, number]; kind: StationKind; text: string }) {
  const el = useRef<HTMLDivElement>(null)
  const anchor = useRef<Group>(null)
  const world = useMemo(() => new Vector3(), [])
  useFrame(({ camera }) => {
    const node = el.current
    if (!node || !anchor.current) return
    anchor.current.getWorldPosition(world) // the tag sits in its building's frame, so the distance is taken in the world
    const detail = markerDetail(camera.position.distanceTo(world))
    if (node.dataset.detail !== detail) node.dataset.detail = detail
  })
  return (
    <group ref={anchor} position={position}>
      <Html center zIndexRange={[8, 0]}>
        <div ref={el} className="station-tag" data-detail="near" title={text}>
          <span className="station-tag-dot" style={{ background: STATION_TONE[kind] }} />
          <span className="station-tag-text">{text}</span>
        </div>
      </Html>
    </group>
  )
}
