import landRings from './landRings.json'

/** The land of the Earth (Natural Earth, public domain, 110 m scale) as flat rings of lon, lat, lon, lat... */
const RINGS = landRings as number[][]

export const SEA = '#12355b'
export const LAND = '#5f8f5a'
export const COAST = 'rgba(235, 245, 255, 0.55)'
export const GRID = 'rgba(190, 215, 245, 0.16)'

/** Draws the globe's surface as an equirectangular picture: sea, land, coast line and a 30 degree grid. */
export function paintEarth(ctx: CanvasRenderingContext2D, width: number, height: number): void {
  const x = (lon: number) => ((lon + 180) / 360) * width
  const y = (lat: number) => ((90 - lat) / 180) * height
  ctx.fillStyle = SEA
  ctx.fillRect(0, 0, width, height)

  ctx.fillStyle = LAND
  ctx.strokeStyle = COAST
  ctx.lineWidth = Math.max(1, width / 1800)
  ctx.lineJoin = 'round'
  for (const ring of RINGS) {
    ctx.beginPath()
    for (let i = 0; i < ring.length; i += 2) {
      if (i === 0) ctx.moveTo(x(ring[i]), y(ring[i + 1]))
      else ctx.lineTo(x(ring[i]), y(ring[i + 1]))
    }
    ctx.closePath()
    ctx.fill()
    ctx.stroke()
  }

  ctx.strokeStyle = GRID
  ctx.lineWidth = Math.max(1, width / 2400)
  ctx.beginPath()
  for (let lon = -180; lon <= 180; lon += 30) {
    ctx.moveTo(x(lon), 0)
    ctx.lineTo(x(lon), height)
  }
  for (let lat = -60; lat <= 60; lat += 30) {
    ctx.moveTo(0, y(lat))
    ctx.lineTo(width, y(lat))
  }
  ctx.stroke()
}

export function makeEarthCanvas(width = 4096, height = 2048): HTMLCanvasElement {
  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height
  const ctx = canvas.getContext('2d')
  if (!ctx) throw new Error('no 2d canvas')
  paintEarth(ctx, width, height)
  return canvas
}
