import { describe, expect, it } from 'vitest'
import { CITIES } from './cities'
import { BUILD_STEPS, PrepareError, findBuilt, loadDemo, overallProgress, prepareCity, stepStates, type Deps, type Progress } from './cityBuild'

const tunis = CITIES.find((c) => c.id === 'tunis')!
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

/** A fake Twin: answers by path, in order for repeated paths. */
function fakeTwin(routes: Record<string, (Response | (() => Response))[]>) {
  const calls: string[] = []
  const deps: Deps = {
    sleep: async () => {},
    fetch: (async (url: string, init?: RequestInit) => {
      const key = `${init?.method ?? 'GET'} ${String(url).replace('/twin', '')}`
      calls.push(key)
      const queue = routes[key]
      if (!queue?.length) throw new Error(`unexpected call ${key}`)
      const next = queue.length > 1 ? queue.shift()! : queue[0]
      return typeof next === 'function' ? next() : next.clone()
    }) as typeof fetch,
  }
  return { deps, calls }
}

describe('building a city for the globe', () => {
  it('builds, follows the steps, then loads it', async () => {
    const { deps, calls } = fakeTwin({
      'GET /cities': [json({ cities: [{ slug: 'two-blocks' }] })],
      'POST /cities/builds': [json({ id: 'j1', status: 'queued', step: null, progress: 0 }, 202)],
      'GET /cities/builds/j1': [
        json({ id: 'j1', status: 'running', step: 'streets', progress: 0.3 }),
        json({ id: 'j1', status: 'done', step: 'done', progress: 1, slug: 'tunis-1km2' }),
      ],
      'POST /cities/tunis-1km2/load': [json({ world: 'Tunis' })],
    })
    const seen: Progress[] = []
    const slug = await prepareCity(tunis, 1, (p) => seen.push(p), undefined, deps)
    expect(slug).toBe('tunis-1km2')
    expect(calls).toEqual(['GET /cities', 'POST /cities/builds', 'GET /cities/builds/j1', 'GET /cities/builds/j1', 'POST /cities/tunis-1km2/load'])
    expect(seen.map((p) => p.step)).toEqual([null, 'streets', null])
    expect(seen.map((p) => p.overall)).toEqual([...seen.map((p) => p.overall)].sort((a, b) => a - b))
    expect(seen.at(-1)).toMatchObject({ stage: 'load', reused: false })
  })

  it('reuses a city built before for the same place and window', async () => {
    const built = { slug: 'tunis-1km2', request: { query: 'Tunis, Tunisia', centre: [10.18, 36.8008] as [number, number], window_km2: 1 } }
    expect(findBuilt([built], tunis, 1)).toBe('tunis-1km2')
    expect(findBuilt([built], tunis, 0.5)).toBeNull()
    expect(findBuilt([{ ...built, builder_version: 2 }], tunis, 1, 2)).toBe('tunis-1km2')
    expect(findBuilt([{ ...built, builder_version: 1 }], tunis, 1, 2)).toBeNull()   // built by an older builder
    expect(findBuilt([built], tunis, 1, 2)).toBeNull()                              // before versions existed
    const { deps, calls } = fakeTwin({
      'GET /cities': [json({ cities: [built] })],
      'POST /cities/tunis-1km2/load': [json({})],
    })
    await prepareCity(tunis, 1, () => {}, undefined, deps)
    expect(calls).toEqual(['GET /cities', 'POST /cities/tunis-1km2/load'])
  })

  it('names the step a failed build stopped at, with the Twin\'s own words', async () => {
    const { deps } = fakeTwin({
      'GET /cities': [json({ cities: [] })],
      'POST /cities/builds': [json({ id: 'j2', status: 'queued' }, 202)],
      'GET /cities/builds/j2': [json({ id: 'j2', status: 'failed', failed_step: 'streets', error: 'streets: Overpass timed out' })],
    })
    await expect(prepareCity(tunis, 1, () => {}, undefined, deps)).rejects.toMatchObject({ name: 'PrepareError', step: 'streets', message: 'streets: Overpass timed out' })
  })

  it('reports a Twin that is not running, and an API refusal, as such', async () => {
    const down: Deps = { sleep: async () => {}, fetch: (async () => { throw new TypeError('fetch failed') }) as typeof fetch }
    await expect(prepareCity(tunis, 1, () => {}, undefined, down)).rejects.toThrow(/cannot be reached/)
    const { deps } = fakeTwin({ 'POST /cities/two-blocks/load': [json({ detail: 'a scenario run is in progress' }, 409)] })
    await expect(loadDemo(undefined, deps)).rejects.toBeInstanceOf(PrepareError)
    await expect(loadDemo(undefined, deps)).rejects.toThrow('a scenario run is in progress')
  })

  it('stops when cancelled', async () => {
    const controller = new AbortController()
    const { deps } = fakeTwin({
      'GET /cities': [json({ cities: [] })],
      'POST /cities/builds': [json({ id: 'j3', status: 'running', step: 'area', progress: 0 }, 202)],
    })
    deps.sleep = async () => controller.abort()
    await expect(prepareCity(tunis, 1, () => {}, controller.signal, deps)).rejects.toMatchObject({ name: 'AbortError' })
  })
})

describe('the loading bar', () => {
  it('fills with the build, then the load, then the start', () => {
    expect(overallProgress('build', 0)).toBe(0)
    expect(overallProgress('build', 1)).toBeLessThan(overallProgress('load', 1))
    expect(overallProgress('load', 1)).toBeLessThan(overallProgress('start', 1))
    expect(overallProgress('start', 1)).toBe(1)
  })

  it('marks each step done, running or waiting', () => {
    const s = stepStates('roads', 'build', false)
    expect(s.map((x) => x.state)).toEqual(['done', 'done', 'done', 'done', 'done', 'done', 'running', 'waiting', 'waiting', 'waiting', 'waiting'])
    expect(stepStates(null, 'load', false).every((x) => x.state === 'done')).toBe(true)
    expect(stepStates(null, 'build', true).every((x) => x.state === 'done')).toBe(true)
    expect(s).toHaveLength(BUILD_STEPS.length)
  })
})
