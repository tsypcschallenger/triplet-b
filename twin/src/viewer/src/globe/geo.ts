/** Points on a sphere: longitude and latitude in degrees to a position on a globe of radius r, and back.
 * The axes of three.js's SphereGeometry, so an equirectangular texture lands where it should: the north pole is
 * +y, longitude 0 on the equator is +x, longitude 90 west is +z and longitude 90 east is -z. */
export type Vec3 = { x: number; y: number; z: number }

const RAD = Math.PI / 180

export function lonLatToVec3(lon: number, lat: number, r = 1): Vec3 {
  const phi = lat * RAD
  const lambda = lon * RAD
  return { x: r * Math.cos(phi) * Math.cos(lambda), y: r * Math.sin(phi), z: -r * Math.cos(phi) * Math.sin(lambda) }
}

export function vec3ToLonLat(v: Vec3): { lon: number; lat: number } {
  const r = Math.hypot(v.x, v.y, v.z) || 1
  return { lon: Math.atan2(-v.z, v.x) / RAD, lat: Math.asin(Math.max(-1, Math.min(1, v.y / r))) / RAD }
}

/** The angle at the centre of the globe between two places, in degrees. */
export function angleBetween(a: { lon: number; lat: number }, b: { lon: number; lat: number }): number {
  const p = lonLatToVec3(a.lon, a.lat)
  const q = lonLatToVec3(b.lon, b.lat)
  const dot = p.x * q.x + p.y * q.y + p.z * q.z
  return Math.acos(Math.max(-1, Math.min(1, dot))) / RAD
}

/** True when a point of the globe faces a camera at `camera` (the far side is hidden behind the globe). */
export function facesCamera(point: Vec3, camera: Vec3): boolean {
  return point.x * camera.x + point.y * camera.y + point.z * camera.z > point.x * point.x + point.y * point.y + point.z * point.z
}
