// Small colour helpers for building looks: parse "#rrggbb", move through HSL, clamp to what stays readable.
// All values are sRGB, as written in the data and in CSS.

export type Hsl = [number, number, number] // hue 0..360, saturation 0..1, lightness 0..1

const HEX = /^#?([0-9a-f]{6})$/i
const SHORT_HEX = /^#?([0-9a-f]{3})$/i

/** "#rrggbb" (or "#rgb") as [r, g, b] 0..255, or null for anything else. */
export function parseHex(text: string | undefined | null): [number, number, number] | null {
  if (!text) return null
  const t = text.trim()
  let six = HEX.exec(t)?.[1]
  const short = SHORT_HEX.exec(t)?.[1]
  if (!six && short) six = [...short].map((c) => c + c).join('')
  if (!six) return null
  return [parseInt(six.slice(0, 2), 16), parseInt(six.slice(2, 4), 16), parseInt(six.slice(4, 6), 16)]
}

export function hexToHsl(hex: string): Hsl | null {
  const rgb = parseHex(hex)
  if (!rgb) return null
  const [r, g, b] = rgb.map((v) => v / 255)
  const max = Math.max(r, g, b)
  const min = Math.min(r, g, b)
  const l = (max + min) / 2
  const d = max - min
  if (d === 0) return [0, 0, l]
  const s = d / (1 - Math.abs(2 * l - 1))
  let h: number
  if (max === r) h = ((g - b) / d) % 6
  else if (max === g) h = (b - r) / d + 2
  else h = (r - g) / d + 4
  return [(h * 60 + 360) % 360, s, l]
}

export function hslToHex([h, s, l]: Hsl): string {
  const hue = ((h % 360) + 360) % 360
  const c = (1 - Math.abs(2 * l - 1)) * s
  const x = c * (1 - Math.abs(((hue / 60) % 2) - 1))
  const m = l - c / 2
  const [r, g, b] = hue < 60 ? [c, x, 0] : hue < 120 ? [x, c, 0] : hue < 180 ? [0, c, x] : hue < 240 ? [0, x, c] : hue < 300 ? [x, 0, c] : [c, 0, x]
  const byte = (v: number) => Math.round(Math.min(1, Math.max(0, v + m)) * 255).toString(16).padStart(2, '0')
  return `#${byte(r)}${byte(g)}${byte(b)}`
}

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v))

/** A colour moved by hue degrees and lightness, kept in range; the colour itself when it cannot be parsed. */
export function shifted(hex: string, hue: number, lightness: number): string {
  const hsl = hexToHsl(hex)
  if (!hsl) return hex
  return hslToHex([hsl[0] + hue, hsl[1], clamp(hsl[2] + lightness, 0, 1)])
}

/** The nearest of `steps` evenly spaced values in lo..hi. */
function snap(v: number, lo: number, hi: number, steps: number): number {
  if (steps <= 1) return (lo + hi) / 2
  const i = Math.round(((clamp(v, lo, hi) - lo) / (hi - lo)) * (steps - 1))
  return lo + (i * (hi - lo)) / (steps - 1)
}

/**
 * A wall colour from the map data made readable and few: lightness kept in 0.5..0.86 (not black glass, not
 * glare), saturation at most 0.55, then snapped to a coarse grid (12 hues, 3 saturations, 3 lightnesses),
 * so a city of thousands needs only a few dozen facade textures. Null when the text is not a colour.
 */
export function readableWall(hex: string | undefined | null): string | null {
  const hsl = hexToHsl(hex ?? '')
  if (!hsl) return null
  const [h, s, l] = hsl
  const hue = (Math.round(h / 30) * 30) % 360
  return hslToHex([hue, snap(s, 0.12, 0.55, 3), snap(l, 0.5, 0.86, 3)])
}

/** A roof colour from the map data: lightness 0.18..0.78 so it reads against walls and sky, saturation at most 0.7. */
export function readableRoof(hex: string | undefined | null): string | null {
  const hsl = hexToHsl(hex ?? '')
  if (!hsl) return null
  return hslToHex([hsl[0], Math.min(hsl[1], 0.7), clamp(hsl[2], 0.18, 0.78)])
}

/** Whether a colour is light enough for dark trim to read against it. */
export function isLight(hex: string): boolean {
  return (hexToHsl(hex)?.[2] ?? 0.5) > 0.6
}
