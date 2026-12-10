import type { BlockRect } from './cityLayout'
import { BASE_Y } from './layers'
import { CONCRETE, GRASS, GROUND_BASE } from './surfaces'

/** Grass everywhere, with a concrete apron under the street grid (sidewalks show through). Without the apron
 * (`concrete` off: a generated city draws its own sidewalks) only the grass, reaching past the whole map.
 * With `half` (a generated city) it is a neutral warm grey-green square `half` metres each way from the
 * middle of the map, drawn before the ground cover, reaching well past where the haze hides it. */
export function Ground({ area, apron, concrete = true, half }: { area: BlockRect; apron: number; concrete?: boolean; half?: number }) {
  const cx = (area.minX + area.maxX) / 2
  const cy = (area.minY + area.maxY) / 2
  if (half !== undefined) {
    return (
      <mesh rotation-x={-Math.PI / 2} position={[cx, BASE_Y, -cy]} renderOrder={-2} receiveShadow>
        <planeGeometry args={[half * 2, half * 2]} />
        <meshStandardMaterial color={GROUND_BASE} roughness={1} />
      </mesh>
    )
  }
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
