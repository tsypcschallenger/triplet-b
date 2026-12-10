import { describe, expect, it } from 'vitest'
import { CITIES, buildRequestOf, populationText } from './cities'
import { angleBetween, facesCamera, lonLatToVec3, vec3ToLonLat } from './geo'

describe('lon/lat on the globe', () => {
  it('puts longitude 0 on +x, the pole on +y and longitude 90 west on +z (three.js SphereGeometry)', () => {
    expect(lonLatToVec3(0, 0)).toEqual({ x: 1, y: 0, z: -0 })
    expect(lonLatToVec3(0, 90).y).toBeCloseTo(1)
    expect(lonLatToVec3(-90, 0).z).toBeCloseTo(1)
    expect(lonLatToVec3(90, 0).z).toBeCloseTo(-1)
  })

  it('round trips every city', () => {
    for (const city of CITIES) {
      const back = vec3ToLonLat(lonLatToVec3(city.lon, city.lat, 3))
      expect(back.lon).toBeCloseTo(city.lon, 6)
      expect(back.lat).toBeCloseTo(city.lat, 6)
    }
  })

  it('measures the angle between two places', () => {
    expect(angleBetween({ lon: 0, lat: 0 }, { lon: 90, lat: 0 })).toBeCloseTo(90)
    expect(angleBetween({ lon: 10, lat: 36 }, { lon: 10, lat: 36 })).toBeCloseTo(0)
    expect(angleBetween({ lon: 0, lat: 90 }, { lon: 0, lat: -90 })).toBeCloseTo(180)
  })

  it('hides what is on the far side of the globe', () => {
    const near = lonLatToVec3(0, 0)
    expect(facesCamera(near, { x: 5, y: 0, z: 0 })).toBe(true)
    expect(facesCamera(near, { x: -5, y: 0, z: 0 })).toBe(false)
    expect(facesCamera(lonLatToVec3(0, 70), { x: 5, y: 0, z: 0 })).toBe(true)
    expect(facesCamera(lonLatToVec3(0, 80), { x: 5, y: 0, z: 0 })).toBe(false) // past the horizon (78.5 degrees at distance 5)
  })
})

describe('the cities', () => {
  it('have unique ids and real coordinates', () => {
    expect(new Set(CITIES.map((c) => c.id)).size).toBe(CITIES.length)
    for (const c of CITIES) {
      expect(Math.abs(c.lat)).toBeLessThanOrEqual(90)
      expect(Math.abs(c.lon)).toBeLessThanOrEqual(180)
    }
  })

  it('make a build request the Twin accepts: a place name, a [lon, lat] centre and a window', () => {
    const tunis = CITIES.find((c) => c.id === 'tunis')!
    expect(buildRequestOf(tunis, 0.5)).toEqual({ query: 'Tunis, Tunisia', centre: [10.18, 36.8008], window_km2: 0.5, border: 'admin' })
  })

  it('say populations in words', () => {
    expect(populationText(2.7)).toBe('about 2.7 million')
    expect(populationText(1)).toBe('about 1 million')
    expect(populationText(37)).toBe('about 37 million')
  })
})
