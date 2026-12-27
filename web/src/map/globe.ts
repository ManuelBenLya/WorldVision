/** Where the globe opens, shared with its preview, which is drawn before MapLibre loads. */

/** Longitude and latitude at the middle of the first view (also in scripts/globe-land.mjs). */
export const GLOBE_CENTER: [number, number] = [12, 22]
const GLOBE_AT_ZOOM_0 = 512 / Math.PI
/** From the camera to the ground, in heights of the map: MapLibre's field of view. */
const CAMERA_HEIGHT = 1.5

/** The whole globe on a phone, a bit closer where there is room. */
export function startZoom(width: number): number {
  return Math.min(1.9, Math.log2((width * 1.02) / GLOBE_AT_ZOOM_0))
}

/** How wide MapLibre draws the globe at the start, in pixels. */
export function globeDiameter(width: number, height: number): number {
  // A zoom has the scale of a flat map at the middle latitude, and the globe grows with it.
  const latitude = (GLOBE_CENTER[1] * Math.PI) / 180
  const radius = (GLOBE_AT_ZOOM_0 * 2 ** startZoom(width)) / 2 / Math.cos(latitude)
  // The horizon seen from the camera, not the middle of the sphere.
  const camera = height * CAMERA_HEIGHT
  return (2 * radius * camera) / Math.sqrt(camera * (camera + 2 * radius))
}
