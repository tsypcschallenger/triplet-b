import { Html } from '@react-three/drei'
import { useFrame } from '@react-three/fiber'
import { type ReactNode, useMemo, useRef } from 'react'
import { Vector3 } from 'three'
import { markerDetail } from './markerLayout'
import './sceneMarker.css'

/**
 * A small badge over a spot in the scene: an icon, a short id and (close up) a few words. It says less the
 * farther the camera is, down to a dot, and a marker stacked on others is lifted up the screen. The detail
 * is set on the element straight from the frame loop (no re-render), only when it changes.
 */
export function SceneMarker({
  position,
  tone,
  icon,
  id,
  text,
  stack = 0,
  stackStepPx,
  shiftPx = 0,
  title,
}: {
  position: [number, number, number]
  tone: 'accident' | 'call'
  icon: ReactNode
  id: string
  text?: string
  /** place in a stack of markers at the same spot (0 is the bottom) */
  stack?: number
  stackStepPx: number
  /** sideways shift, so a call badge does not cover the accident beside it */
  shiftPx?: number
  title?: string
}) {
  const el = useRef<HTMLDivElement>(null)
  const at = useMemo(() => new Vector3(...position), [position])
  useFrame(({ camera }) => {
    const node = el.current
    if (!node) return
    const detail = markerDetail(camera.position.distanceTo(at))
    if (node.dataset.detail !== detail) node.dataset.detail = detail
  })
  return (
    <Html position={position} center zIndexRange={[10, 0]}>
      <div
        ref={el}
        className={`scene-marker scene-marker-${tone}`}
        data-detail="near"
        title={title}
        style={{ transform: `translate(${shiftPx}px, ${-stack * stackStepPx}px)` }}
      >
        <span className="scene-marker-icon">{icon}</span>
        <span className="scene-marker-id">{id}</span>
        {text && <span className="scene-marker-text">{text}</span>}
      </div>
    </Html>
  )
}
