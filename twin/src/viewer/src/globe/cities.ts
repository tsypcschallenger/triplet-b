/** The cities the globe offers. Each is one place the Twin can rebuild from open data: a window around its centre.
 * Populations are rough metropolitan figures in millions, for orientation only (the city's own data decides what
 * the Twin builds). Any other place can still be built through POST /cities/builds. */
export interface City {
  id: string
  name: string
  country: string
  lon: number
  lat: number
  /** rough metropolitan population, millions */
  population: number
}

const c = (id: string, name: string, country: string, lat: number, lon: number, population: number): City => ({
  id, name, country, lat, lon, population,
})

export const CITIES: City[] = [
  c('tunis', 'Tunis', 'Tunisia', 36.8008, 10.18, 2.7),
  c('algiers', 'Algiers', 'Algeria', 36.7538, 3.0588, 3.5),
  c('casablanca', 'Casablanca', 'Morocco', 33.5731, -7.5898, 3.8),
  c('cairo', 'Cairo', 'Egypt', 30.0444, 31.2357, 22),
  c('lagos', 'Lagos', 'Nigeria', 6.5244, 3.3792, 15),
  c('nairobi', 'Nairobi', 'Kenya', -1.2921, 36.8219, 5),
  c('johannesburg', 'Johannesburg', 'South Africa', -26.2041, 28.0473, 6),
  c('cape-town', 'Cape Town', 'South Africa', -33.9249, 18.4241, 4.8),
  c('paris', 'Paris', 'France', 48.8566, 2.3522, 11),
  c('lyon', 'Lyon', 'France', 45.764, 4.8357, 2.3),
  c('london', 'London', 'United Kingdom', 51.5074, -0.1278, 9.8),
  c('amsterdam', 'Amsterdam', 'Netherlands', 52.3676, 4.9041, 1.2),
  c('berlin', 'Berlin', 'Germany', 52.52, 13.405, 3.7),
  c('madrid', 'Madrid', 'Spain', 40.4168, -3.7038, 6.7),
  c('rome', 'Rome', 'Italy', 41.9028, 12.4964, 4.3),
  c('istanbul', 'Istanbul', 'Turkey', 41.0082, 28.9784, 15.6),
  c('moscow', 'Moscow', 'Russia', 55.7558, 37.6173, 13),
  c('dubai', 'Dubai', 'United Arab Emirates', 25.2048, 55.2708, 3.6),
  c('delhi', 'Delhi', 'India', 28.6139, 77.209, 32),
  c('mumbai', 'Mumbai', 'India', 19.076, 72.8777, 21),
  c('bangkok', 'Bangkok', 'Thailand', 13.7563, 100.5018, 11),
  c('singapore', 'Singapore', 'Singapore', 1.3521, 103.8198, 5.9),
  c('jakarta', 'Jakarta', 'Indonesia', -6.2088, 106.8456, 11),
  c('hong-kong', 'Hong Kong', 'China', 22.3193, 114.1694, 7.5),
  c('shanghai', 'Shanghai', 'China', 31.2304, 121.4737, 29),
  c('beijing', 'Beijing', 'China', 39.9042, 116.4074, 21),
  c('seoul', 'Seoul', 'South Korea', 37.5665, 126.978, 26),
  c('tokyo', 'Tokyo', 'Japan', 35.6762, 139.6503, 37),
  c('sydney', 'Sydney', 'Australia', -33.8688, 151.2093, 5.3),
  c('auckland', 'Auckland', 'New Zealand', -36.8485, 174.7633, 1.7),
  c('new-york', 'New York', 'United States', 40.7128, -74.006, 19),
  c('chicago', 'Chicago', 'United States', 41.8781, -87.6298, 9),
  c('los-angeles', 'Los Angeles', 'United States', 34.0522, -118.2437, 13),
  c('toronto', 'Toronto', 'Canada', 43.6532, -79.3832, 6.7),
  c('mexico-city', 'Mexico City', 'Mexico', 19.4326, -99.1332, 22),
  c('bogota', 'Bogota', 'Colombia', 4.711, -74.0721, 11),
  c('lima', 'Lima', 'Peru', -12.0464, -77.0428, 11),
  c('sao-paulo', 'Sao Paulo', 'Brazil', -23.5505, -46.6333, 22),
  c('buenos-aires', 'Buenos Aires', 'Argentina', -34.6037, -58.3816, 15),
  c('santiago', 'Santiago', 'Chile', -33.4489, -70.6693, 6.9),
]

/** What a build request names for a city: its name and country geocode to its border, the centre is the middle of the window. */
export function buildRequestOf(city: City, windowKm2: number) {
  return { query: `${city.name}, ${city.country}`, centre: [city.lon, city.lat] as [number, number], window_km2: windowKm2, border: 'admin' }
}

export const WINDOW_CHOICES_KM2 = [0.25, 0.5, 1, 2] as const
export const DEFAULT_WINDOW_KM2 = 1

export function populationText(millions: number): string {
  return millions >= 10 ? `about ${Math.round(millions)} million` : `about ${millions.toFixed(1).replace(/\.0$/, '')} million`
}
