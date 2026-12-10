/** Who the map data comes from (a generated city: OpenStreetMap and others), as their licences ask: small,
 * in the bottom right corner of the city view, always visible. */
export function Attribution({ text }: { text: string }) {
  return <div className="map-attribution">{text}</div>
}
