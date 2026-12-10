import { AlertTriangle, Check, Loader2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { BUILD_STEPS, stepStates, type Progress, type Stage } from './cityBuild'

const STAGE_TEXT: Record<Stage, string> = {
  build: 'Preparing the city',
  load: 'Loading it into the Twin',
  start: 'Starting the simulation',
}

function useElapsed(running: boolean): number {
  const [seconds, setSeconds] = useState(0)
  useEffect(() => {
    if (!running) return
    const started = Date.now()
    const id = window.setInterval(() => setSeconds(Math.floor((Date.now() - started) / 1000)), 500)
    return () => window.clearInterval(id)
  }, [running])
  return seconds
}

interface Props {
  cityName: string
  progress: Progress
  failure?: { step: string; message: string } | null
  onRetry?: () => void
  onBack?: () => void
}

/** Full screen while a city is prepared: the steps, a bar, and when a step fails, what failed and the way back. */
export function LoadingScreen({ cityName, progress, failure, onRetry, onBack }: Props) {
  const seconds = useElapsed(!failure)
  const steps = stepStates(progress.step, progress.stage, progress.reused)
  const failedLabel = failure ? (BUILD_STEPS.find((s) => s.id === failure.step)?.label ?? failure.step) : null
  return (
    <div className="loading-screen" role="status" aria-live="polite">
      <div className="loading-box">
        <p className="picker-kicker">{progress.reused && progress.stage === 'build' ? 'Built before' : STAGE_TEXT[progress.stage]}</p>
        <h2>{cityName}</h2>

        <div className="loading-bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(progress.overall * 100)}>
          <div className={failure ? 'failed' : ''} style={{ width: `${Math.max(3, progress.overall * 100)}%` }} />
        </div>
        <p className="loading-time">{failure ? 'Stopped' : `${Math.round(progress.overall * 100)}%  ·  ${seconds} s`}</p>

        <ol className="loading-steps">
          {steps.map((s) => (
            <li key={s.id} className={failure?.step === s.id ? 'failed' : s.state}>
              {failure?.step === s.id ? <AlertTriangle size={16} /> : s.state === 'done' ? <Check size={16} /> : s.state === 'running' ? <Loader2 size={16} className="spin" /> : <span className="dot" />}
              {s.label}
            </li>
          ))}
          <li className={progress.stage === 'build' ? 'waiting' : progress.stage === 'load' ? 'running' : 'done'}>
            {progress.stage === 'build' ? <span className="dot" /> : progress.stage === 'load' ? <Loader2 size={16} className="spin" /> : <Check size={16} />}
            Loading it into the Twin
          </li>
          <li className={progress.stage === 'start' ? 'running' : 'waiting'}>
            {progress.stage === 'start' ? <Loader2 size={16} className="spin" /> : <span className="dot" />}
            Starting the simulation
          </li>
        </ol>

        {failure && (
          <div className="loading-failure">
            <strong>{failedLabel ?? 'The city could not be prepared'}</strong>
            <p>{failure.message}</p>
            <div className="loading-actions">
              {onRetry && <button type="button" onClick={onRetry}>Try again</button>}
              {onBack && <button type="button" className="quiet" onClick={onBack}>Back to the globe</button>}
            </div>
          </div>
        )}
        {!failure && onBack && (
          <div className="loading-actions">
            <button type="button" className="quiet" onClick={onBack}>Cancel</button>
          </div>
        )}
      </div>
    </div>
  )
}
