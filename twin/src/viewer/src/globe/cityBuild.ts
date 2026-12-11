import { TWIN } from '../api/twinApi'
import { buildRequestOf, type City } from './cities'

/** Getting a city into the running Twin: look for one built already, else build it from open data (a background job
 * the Twin runs, polled here), then load it. The operator key is added by the /twin proxy, never by the browser. */

/** The steps of a build, in the order the Twin reports them (twin/citygen/builder.py), as the person sees them. */
export const BUILD_STEPS: { id: string; label: string }[] = [
  { id: 'area', label: 'Finding the place and its border' },
  { id: 'streets', label: 'Fetching the streets and traffic lights' },
  { id: 'buildings data', label: 'Fetching the buildings' },
  { id: 'places', label: 'Fetching shops, schools and emergency services' },
  { id: 'ground', label: 'Fetching parks, water and land use' },
  { id: 'population', label: 'Counting the people who live there' },
  { id: 'roads', label: 'Fitting the streets to the simulation' },
  { id: 'buildings', label: 'Placing the buildings' },
  { id: 'facilities', label: 'Placing hospitals, police and fire stations' },
  { id: 'zones and drains', label: 'Marking zones and storm drains' },
  { id: 'saving', label: 'Saving the city' },
]

export type Stage = 'build' | 'load' | 'start'

export interface Progress {
  stage: Stage
  /** the build step now running (a BUILD_STEPS id), while stage is 'build' */
  step: string | null
  /** 0 to 1 over the whole preparation */
  overall: number
  /** the city was built before and is reused */
  reused: boolean
}

export class PrepareError extends Error {
  step: string

  constructor(step: string, message: string) {
    super(message)
    this.name = 'PrepareError'
    this.step = step
  }
}

export interface Deps {
  fetch: typeof fetch
  sleep: (ms: number) => Promise<void>
}

const realDeps: Deps = { fetch: (...a) => fetch(...a), sleep: (ms) => new Promise((r) => setTimeout(r, ms)) }

export const POLL_MS = 1000
export const GIVE_UP_MS = 15 * 60 * 1000
const BUILD_SHARE = 0.85   // of the bar: the build, then loading it into the Twin, then the first frames
const LOAD_SHARE = 0.95

/** Where the bar stands: the build fills the first part, loading the next, starting the simulation the rest. */
export function overallProgress(stage: Stage, buildProgress: number): number {
  if (stage === 'build') return Math.max(0, Math.min(1, buildProgress)) * BUILD_SHARE
  return stage === 'load' ? LOAD_SHARE : 1
}

async function call(deps: Deps, step: string, path: string, init?: RequestInit): Promise<any> {
  let res: Response
  try {
    res = await deps.fetch(`${TWIN}${path}`, init)
  } catch (err) {
    if ((err as { name?: string }).name === 'AbortError') throw err
    throw new PrepareError(step, 'The Twin cannot be reached. Is it running?')
  }
  if (!res.ok) {
    let detail = `${res.status}`
    try {
      const body = await res.json()
      detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail ?? body)
    } catch { /* keep the status */ }
    throw new PrepareError(step, detail)
  }
  return res.json()
}

const post = (body?: unknown, signal?: AbortSignal): RequestInit => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body ?? {}),
  signal,
})

interface BuiltCity {
  slug: string
  /** which version of the builder made it; an older one lacks what newer builds add */
  builder_version?: number
  request?: { query?: string | null; centre?: [number, number] | null; window_km2?: number }
}

/** The slug of a city already built for this place and window, if there is one. */
export function findBuilt(cities: BuiltCity[], city: City, windowKm2: number, builderVersion?: number): string | null {
  const want = buildRequestOf(city, windowKm2)
  const same = cities.find((c) => {
    if (builderVersion !== undefined && (c.builder_version ?? 0) < builderVersion) return false   // built by an older builder: build again
    const r = c.request
    return r && r.query === want.query && r.window_km2 === windowKm2 && r.centre?.[0] === city.lon && r.centre?.[1] === city.lat
  })
  return same?.slug ?? null
}

/** Builds (or finds) the city and loads it into the Twin; resolves when the Twin runs it. Throws PrepareError
 * (with the step that failed) or an AbortError when `signal` aborts. */
export async function prepareCity(
  city: City,
  windowKm2: number,
  onProgress: (p: Progress) => void,
  signal?: AbortSignal,
  deps: Deps = realDeps,
): Promise<string> {
  const listing = await call(deps, 'area', '/cities', { signal })
  let slug = findBuilt(listing.cities ?? [], city, windowKm2, listing.builder_version)
  const reused = slug !== null
  if (!slug) {
    let job = await call(deps, 'area', '/cities/builds', post(buildRequestOf(city, windowKm2), signal))
    const startedAt = Date.now()
    while (job.status === 'queued' || job.status === 'running') {
      onProgress({ stage: 'build', step: job.step ?? null, overall: overallProgress('build', job.progress ?? 0), reused })
      if (Date.now() - startedAt > GIVE_UP_MS) throw new PrepareError(job.step ?? 'area', 'The build is taking too long. It keeps running in the Twin: try again in a minute.')
      await deps.sleep(POLL_MS)
      if (signal?.aborted) throw new DOMException('cancelled', 'AbortError')
      job = await call(deps, job.step ?? 'area', `/cities/builds/${job.id}`, { signal })
    }
    if (job.status === 'failed') throw new PrepareError(job.failed_step ?? 'area', job.error ?? 'The build failed.')
    slug = job.slug as string
  }
  onProgress({ stage: 'load', step: null, overall: overallProgress('load', 1), reused })
  await call(deps, 'load', `/cities/${slug}/load`, post({}, signal))
  return slug
}

/** The two-block demo city: nothing to build. */
export async function loadDemo(signal?: AbortSignal, deps: Deps = realDeps): Promise<void> {
  await call(deps, 'load', '/cities/two-blocks/load', post({}, signal))
}

/** Each build step as done, running or waiting, for the loading screen. */
export function stepStates(current: string | null, stage: Stage, reused: boolean): { id: string; label: string; state: 'done' | 'running' | 'waiting' }[] {
  const at = stage === 'build' ? BUILD_STEPS.findIndex((s) => s.id === current) : BUILD_STEPS.length
  return BUILD_STEPS.map((s, i) => ({ ...s, state: reused || i < at ? 'done' : i === at ? 'running' : 'waiting' }))
}
