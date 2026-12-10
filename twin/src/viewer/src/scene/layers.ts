// The heights (metres) and depth offsets of the flat layers of a generated city, lowest first. A layer is a
// few centimetres above the one below, and each is also pushed towards the camera by a polygon offset that
// grows with the layer, because at a kilometre the depth buffer cannot tell two centimetres apart.

/** the plain ground under everything, far past the city */
export const BASE_Y = -0.08
/** land use and water (groundCover.ts), over the plain ground; it does not write depth, so it never fights the streets */
export const COVER_Y = -0.04
export const SIDEWALK_Y = 0.0
export const ASPHALT_Y = 0.02
/** markings: centrelines, crosswalks, stop lines, parking bays */
export const PAINT_Y = 0.04
/** street names, over the markings */
export const NAME_Y = 0.07

/** polygonOffsetFactor and Units per layer (negative: nearer the camera) */
export const COVER_OFFSET = -2
export const SIDEWALK_OFFSET = -4
export const ASPHALT_OFFSET = -8
export const PAINT_OFFSET = -12
export const NAME_OFFSET = -16
