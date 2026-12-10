import type { BlockRect } from './cityLayout'
import { CONCRETE, GRASS } from './surfaces'

/** Grass everywhere, with a concrete apron under the street grid (sidewalks show through). Without the apron
 * (`concrete` off: a generated city draws its own sidewalks) only the grass, reaching past the whole map. */
export function Ground({ area, apron, concrete = true }: { area: BlockRect; apron: number; concrete?: boolean }) {
  const cx = (area.minX + area.maxX) / 2
  const cy = (area.minY + area.maxY) / 2
  const w = area.maxX - area.minX + apron * 2
  const h = area.maxY - area.minY + apron * 2
  // around a big generated city the grass reaches a city's width further, to the edge of a zoomed out view
  const margin = concrete ? 400 : Math.max(400, w, h)
  return (
    <group>
      <mesh rotation-x={-Math.PI / 2} position={[cx, -0.02, -cy]} receiveShadow>
        <planeGeometry args={[w + margin, h + margin]} />
        <meshStandardMaterial color={GRASS} />
      </mesh>
      {concrete && (
        <mesh rotation-x={-Math.PI / 2} position={[cx, 0, -cy]} receiveShadow>
          <planeGeometry args={[w, h]} />
          <meshStandardMaterial color={CONCRETE} />
        </mesh>
      )}
    </group>
  )
}
