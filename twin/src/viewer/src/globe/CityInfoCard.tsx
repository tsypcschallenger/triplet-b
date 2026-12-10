import { ArrowRight, X } from 'lucide-react'
import { WINDOW_CHOICES_KM2, populationText, type City } from './cities'

export function coordinateText(lat: number, lon: number): string {
  return `${Math.abs(lat).toFixed(2)}° ${lat >= 0 ? 'N' : 'S'}, ${Math.abs(lon).toFixed(2)}° ${lon >= 0 ? 'E' : 'W'}`
}

interface Props {
  city: City
  windowKm2: number
  onWindow: (km2: number) => void
  onProceed: () => void
  onClose: () => void
}

/** What is known about the chosen city, how much of it to rebuild, and the button that starts the preparation. */
export function CityInfoCard({ city, windowKm2, onWindow, onProceed, onClose }: Props) {
  return (
    <aside className="picker-card" aria-label={`${city.name}, selected`}>
      <button type="button" className="picker-close" aria-label="Close" onClick={onClose}>
        <X size={18} />
      </button>
      <p className="picker-kicker">{city.country}</p>
      <h2>{city.name}</h2>
      <dl className="picker-facts">
        <div>
          <dt>Population</dt>
          <dd>{populationText(city.population)}</dd>
        </div>
        <div>
          <dt>Centre</dt>
          <dd>{coordinateText(city.lat, city.lon)}</dd>
        </div>
      </dl>

      <fieldset className="picker-window">
        <legend>Area to rebuild around the centre</legend>
        <div role="radiogroup">
          {WINDOW_CHOICES_KM2.map((km2) => (
            <button key={km2} type="button" role="radio" aria-checked={windowKm2 === km2} className={windowKm2 === km2 ? 'on' : ''} onClick={() => onWindow(km2)}>
              {km2} km²
            </button>
          ))}
        </div>
        <p>A smaller area is prepared faster.</p>
      </fieldset>

      <p className="picker-what">
        The Twin rebuilds its streets, junctions and traffic lights, its buildings, and its hospitals, police and fire stations from
        OpenStreetMap and Overture Maps, then fills them with cars and pedestrians.
      </p>

      <button type="button" className="picker-proceed" onClick={onProceed}>
        Proceed
        <ArrowRight size={18} />
      </button>
    </aside>
  )
}
