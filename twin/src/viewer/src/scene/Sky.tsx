import { useFrame } from '@react-three/fiber'
import { useMemo, useRef } from 'react'
import { BackSide, Color, type Mesh, ShaderMaterial } from 'three'
import { HORIZON_COLOUR, ZENITH_COLOUR } from './atmosphere'

const vertex = /* glsl */ `
varying vec3 vDir;
void main() {
  vDir = position;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}
`
// from the horizon colour (at and below the horizon: it is the haze) up to the zenith colour
const fragment = /* glsl */ `
uniform vec3 horizon;
uniform vec3 zenith;
varying vec3 vDir;
void main() {
  float h = clamp(normalize(vDir).y, 0.0, 1.0);
  gl_FragColor = vec4(mix(horizon, zenith, pow(h, 0.55)), 1.0);
  #include <colorspace_fragment>
}
`

/** A vertical gradient sky: a big inside-out sphere that follows the camera, drawn first, ignoring depth and fog. */
export function Sky({ radius }: { radius: number }) {
  const mesh = useRef<Mesh>(null)
  const material = useMemo(
    () =>
      new ShaderMaterial({
        uniforms: { horizon: { value: new Color(HORIZON_COLOUR) }, zenith: { value: new Color(ZENITH_COLOUR) } },
        vertexShader: vertex,
        fragmentShader: fragment,
        side: BackSide,
        depthWrite: false,
        depthTest: false,
        fog: false,
      }),
    [],
  )
  useFrame(({ camera }) => {
    mesh.current?.position.copy(camera.position)
  })
  return (
    <mesh ref={mesh} material={material} renderOrder={-100} frustumCulled={false}>
      <sphereGeometry args={[radius, 32, 16]} />
    </mesh>
  )
}
