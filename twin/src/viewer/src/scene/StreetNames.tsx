import { useFrame } from '@react-three/fiber'
import { useEffect, useMemo, useRef, useState } from 'react'
import { CanvasTexture, SRGBColorSpace, Vector3 } from 'three'
import type { CityMap } from '../recording/types'
import { NAME_OFFSET, NAME_Y } from './layers'
import { fitScale, type StreetLabel, streetLabels, visibleLabels } from './streetNames'

const LETTER_M = 2.4 // height of the painted text on the ground
const PX = 64
const CHECK_EVERY_S = 0.3
const tmp = new Vector3()

/** The name as white road paint on a transparent canvas, with the plane size in metres that keeps its shape. */
function nameTexture(name: string): { texture: CanvasTexture; width: number; height: number } {
  const canvas = document.createElement('canvas')
  const ctx = canvas.getContext('2d')!
  const font = `600 ${PX * 0.7}px system-ui, sans-serif`
  ctx.font = font
  canvas.width = Math.ceil(ctx.measureText(name).width) + PX
  canvas.height = PX
  ctx.font = font // resizing a canvas resets its state
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillStyle = 'rgba(244,242,234,0.92)'
  ctx.fillText(name, canvas.width / 2, canvas.height / 2 + 2)
  const texture = new CanvasTexture(canvas)
  texture.colorSpace = SRGBColorSpace
  texture.anisotropy = 8
  return { texture, width: (canvas.width / PX) * LETTER_M, height: LETTER_M }
}

/** One street's name painted along it, flat on the ground. */
function StreetName({ label }: { label: StreetLabel }) {
  const painted = useMemo(() => nameTexture(label.name), [label.name])
  useEffect(() => () => painted.texture.dispose(), [painted])
  const k = fitScale(painted.width, label.segment)
  return (
    <group position={[label.x, NAME_Y, -label.y]} rotation-y={label.heading}>
      <mesh rotation-x={-Math.PI / 2} renderOrder={3}>
        <planeGeometry args={[painted.width * k, painted.height * k]} />
        <meshBasicMaterial map={painted.texture} transparent depthWrite={false} toneMapped={false} polygonOffset polygonOffsetFactor={NAME_OFFSET} polygonOffsetUnits={NAME_OFFSET} />
      </mesh>
    </group>
  )
}

/**
 * The names of the streets of a generated city, written on the ground. Only the nearest few that the camera
 * is close to and looking down on are mounted (streetNames.ts), checked a few times a second.
 */
export function StreetNames({ map }: { map: CityMap }) {
  const labels = useMemo(() => streetLabels(map), [map])
  const [shown, setShown] = useState<StreetLabel[]>([])
  const key = useRef('')
  const since = useRef(0)
  useFrame(({ camera }, delta) => {
    since.current += delta
    if (labels.length === 0 || since.current < CHECK_EVERY_S) return
    since.current = 0
    camera.getWorldDirection(tmp)
    const next = visibleLabels(labels, { x: camera.position.x, y: -camera.position.z, height: camera.position.y, pitch: Math.asin(Math.max(-1, Math.min(1, -tmp.y))) })
    const nextKey = next.map((l) => l.id).join(',')
    if (nextKey !== key.current) {
      key.current = nextKey
      setShown(next)
    }
  })
  return (
    <>
      {shown.map((l) => (
        <StreetName key={l.id} label={l} />
      ))}
    </>
  )
}
