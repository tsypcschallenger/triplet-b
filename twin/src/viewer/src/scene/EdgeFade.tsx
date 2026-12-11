import { useEffect, useMemo } from 'react'
import { CanvasTexture, LinearFilter, SRGBColorSpace } from 'three'
import type { BlockRect } from './cityLayout'
import { edgeFade, fadeAlpha } from './edgeFade'
import { COVER_Y } from './layers'
import { GROUND_BASE } from './surfaces'

const SIZE_PX = 256

/** A square texture: clear in the middle, the ground colour at the border (the larger of the two sides' fade). */
function fadeTexture(clearShare: number): CanvasTexture {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = SIZE_PX
  const ctx = canvas.getContext('2d')
  if (ctx) {
    const image = ctx.createImageData(SIZE_PX, SIZE_PX)
    const r = parseInt(GROUND_BASE.slice(1, 3), 16)
    const g = parseInt(GROUND_BASE.slice(3, 5), 16)
    const b = parseInt(GROUND_BASE.slice(5, 7), 16)
    for (let y = 0; y < SIZE_PX; y++) {
      for (let x = 0; x < SIZE_PX; x++) {
        const t = Math.max(Math.abs((x + 0.5) / SIZE_PX - 0.5), Math.abs((y + 0.5) / SIZE_PX - 0.5)) * 2
        const i = (y * SIZE_PX + x) * 4
        image.data[i] = r
        image.data[i + 1] = g
        image.data[i + 2] = b
        image.data[i + 3] = Math.round(fadeAlpha(t, clearShare) * 255)
      }
    }
    ctx.putImageData(image, 0, 0)
  }
  const texture = new CanvasTexture(canvas)
  texture.colorSpace = SRGBColorSpace
  texture.minFilter = texture.magFilter = LinearFilter
  texture.generateMipmaps = false
  return texture
}

/** The ground of a generated city melting into the plain ground at its edge, over the ground cover and under the streets. */
export function EdgeFade({ area }: { area: BlockRect }) {
  const size = Math.max(area.maxX - area.minX, area.maxY - area.minY)
  const { half, clearShare } = useMemo(() => edgeFade(size), [size])
  const texture = useMemo(() => fadeTexture(clearShare), [clearShare])
  useEffect(() => () => texture.dispose(), [texture])
  const cx = (area.minX + area.maxX) / 2
  const cy = (area.minY + area.maxY) / 2
  return (
    <mesh rotation-x={-Math.PI / 2} position={[cx, COVER_Y + 0.01, -cy]} renderOrder={-1}>
      <planeGeometry args={[half * 2, half * 2]} />
      <meshBasicMaterial map={texture} transparent depthWrite={false} toneMapped={false} fog={false} />
    </mesh>
  )
}
