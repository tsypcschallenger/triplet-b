import { Globe2 } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { CITIES, DEFAULT_WINDOW_KM2 } from './cities'
import { CityInfoCard } from './CityInfoCard'
import { PrepareError, loadDemo, prepareCity, type Progress } from './cityBuild'
import { Globe } from './Globe'
import { LoadingScreen } from './LoadingScreen'
import './picker.css'

interface Props {
  /** The Twin runs the chosen city: show it. */
  onPrepared: (cityName: string) => void
}

type Phase =
  | { kind: 'pick' }
  | { kind: 'preparing'; name: string; progress: Progress }
  | { kind: 'failed'; name: string; progress: Progress; step: string; message: string }

const START: Progress = { stage: 'build', step: null, overall: 0, reused: false }

/** The first screen: an Earth to turn and zoom, cities that light up under the pointer, their facts when clicked, a
 * Proceed button, then the loading screen while the Twin gets the city ready. */
export function CityPicker({ onPrepared }: Props) {
  const [hoveredId, setHoveredId] = useState<string | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [windowKm2, setWindowKm2] = useState<number>(DEFAULT_WINDOW_KM2)
  const [phase, setPhase] = useState<Phase>({ kind: 'pick' })
  const abort = useRef<AbortController | null>(null)
  const city = CITIES.find((c) => c.id === selectedId) ?? null

  useEffect(() => () => abort.current?.abort(), [])

  const run = useCallback(
    async (name: string, work: (signal: AbortSignal, set: (p: Progress) => void) => Promise<void>) => {
      abort.current?.abort()
      const controller = new AbortController()
      abort.current = controller
      let last = START
      const set = (progress: Progress) => {
        last = progress
        setPhase({ kind: 'preparing', name, progress })
      }
      set(START)
      try {
        await work(controller.signal, set)
        onPrepared(name)
      } catch (err) {
        if ((err as { name?: string }).name === 'AbortError') return
        const failure = err instanceof PrepareError ? err : new PrepareError('area', String((err as Error).message ?? err))
        setPhase({ kind: 'failed', name, progress: last, step: failure.step, message: failure.message })
      }
    },
    [onPrepared],
  )

  const proceed = () => {
    if (city) void run(city.name, (signal, set) => prepareCity(city, windowKm2, set, signal).then(() => undefined))
  }
  const demo = () =>
    void run('Two blocks (demo)', async (signal, set) => {
      set({ stage: 'load', step: null, overall: 0.9, reused: true })
      await loadDemo(signal)
    })
  const back = () => {
    abort.current?.abort()
    setPhase({ kind: 'pick' })
  }

  if (phase.kind !== 'pick') {
    return (
      <LoadingScreen
        cityName={phase.name}
        progress={phase.progress}
        failure={phase.kind === 'failed' ? { step: phase.step, message: phase.message } : null}
        onRetry={phase.kind === 'failed' ? (phase.name.startsWith('Two blocks') ? demo : proceed) : undefined}
        onBack={back}
      />
    )
  }

  return (
    <div className="picker">
      <Globe hoveredId={hoveredId} selectedId={selectedId} onHover={setHoveredId} onSelect={setSelectedId} />

      <header className="picker-title">
        <Globe2 size={22} />
        <div>
          <h1>Choose a city</h1>
          <p>Drag to turn the Earth, scroll to zoom, click a city.</p>
        </div>
      </header>

      <label className="picker-jump">
        <span>Jump to</span>
        <select value={selectedId ?? ''} onChange={(e) => setSelectedId(e.target.value || null)}>
          <option value="">a city...</option>
          {[...CITIES].sort((a, b) => a.name.localeCompare(b.name)).map((c) => (
            <option key={c.id} value={c.id}>{c.name}, {c.country}</option>
          ))}
        </select>
      </label>

      {city && <CityInfoCard city={city} windowKm2={windowKm2} onWindow={setWindowKm2} onProceed={proceed} onClose={() => setSelectedId(null)} />}

      <footer className="picker-foot">
        <button type="button" className="quiet" onClick={demo}>Skip: the two-block demo city</button>
        <span>Coastlines: Natural Earth, public domain</span>
      </footer>
    </div>
  )
}
