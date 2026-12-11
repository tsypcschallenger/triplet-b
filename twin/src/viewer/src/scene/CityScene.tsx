import { Canvas } from '@react-three/fiber'
import { Suspense, useMemo } from 'react'
import { Traffic } from '../actors/Traffic'
import { ClockDriver } from '../playback/ClockDriver'
import { PlaybackProvider } from '../playback/ClockContext'
import type { PlaybackClock } from '../playback/clock'
import type { Recording } from '../recording/types'
import { AccidentMarkers } from './AccidentMarkers'
import { FloodWater } from './FloodWater'
import { Rain } from './Rain'
import { CallMarkers } from './CallMarkers'
import { CameraRig, type CameraFocus } from './CameraRig'
import type { CctvView } from './cctv'
import { FireEffects } from './FireEffects'
import { atmosphere, HORIZON_COLOUR } from './atmosphere'
import { bounds, extent, isGridMap } from './cityLayout'
import { Sky } from './Sky'
import { Lighting } from './Lighting'
import { getRenderQuality } from './renderQuality'
import { BuildingNames } from './BuildingNames'
import { type Highlight, NO_HIGHLIGHT } from './placeLabels'
import { StaticCity } from './StaticCity'

const MIN_FAR_M = 2000

/** How far the camera sees: the two-block map's 2 km, or three times across a generated city (a few km),
 * so it stays whole when zoomed out over it. */
function farPlane(recording: Recording): number {
  if (!isGridMap(recording.map)) return atmosphere(extent(recording.map)).far
  const e = extent(recording.map)
  return Math.max(MIN_FAR_M, 3 * Math.hypot(e.maxX - e.minX, e.maxY - e.minY))
}

export function CityScene({
  recording,
  clock,
  followId,
  followDistance,
  cctv,
  selectedBuildingId,
  onSelectBuilding,
  selectedDrainId,
  onSelectDrain,
  focus,
  highlight = NO_HIGHLIGHT,
}: {
  recording: Recording
  clock: PlaybackClock
  followId: string | null
  /** metres from whoever is followed: closer for a person than for a car */
  followDistance: number
  cctv: CctvView | null
  selectedBuildingId: string | null
  onSelectBuilding: (id: string | null) => void
  selectedDrainId: string | null
  onSelectDrain: (id: string | null) => void
  focus: CameraFocus | null
  /** places that matter to the selected person (destination, home, duty), drawn emphasised */
  highlight?: Highlight
}) {
  const quality = getRenderQuality()
  const area = useMemo(() => bounds(recording.map), [recording.map])
  const center: [number, number, number] = [(area.minX + area.maxX) / 2, 0, -(area.minY + area.maxY) / 2]
  const far = useMemo(() => farPlane(recording), [recording])
  // a generated city gets a sky, haze that hides the ground's edge, and a limit on zooming out; the grid map keeps its flat blue
  const air = useMemo(() => (isGridMap(recording.map) ? null : atmosphere(extent(recording.map))), [recording.map])

  return (
    <Canvas
      shadows={quality.shadows}
      dpr={quality.dpr}
      gl={{ antialias: quality.antialias, powerPreference: 'high-performance' }}
      camera={{ position: [center[0] - 60, 90, center[2] + 120], fov: 45, near: air ? 1 : 0.5, far }}
      onPointerMissed={() => {
        onSelectBuilding(null)
        onSelectDrain(null)
      }}
    >
      <color attach="background" args={[air ? HORIZON_COLOUR : '#bcd7ea']} />
      {air && <fog attach="fog" args={[HORIZON_COLOUR, air.fogNear, air.fogFar]} />}
      {air && <Sky radius={air.far * 0.9} />}
      <PlaybackProvider value={{ clock, recording }}>
        <ClockDriver />
        <Lighting center={center} shadows={quality.shadows} shadowMapSize={quality.shadowMapSize} follow={!!air} />
        <StaticCity
          map={recording.map}
          selectedBuildingId={selectedBuildingId}
          onSelectBuilding={onSelectBuilding}
          selectedDrainId={selectedDrainId}
          onSelectDrain={onSelectDrain}
        />
        <FireEffects />
        <BuildingNames buildings={recording.map.buildings ?? []} places={recording.map.places ?? []} highlight={highlight} selectedBuildingId={selectedBuildingId} />
        <FloodWater />
        <Rain />
        <AccidentMarkers />
        <CallMarkers />
        <Suspense fallback={null}>
          <Traffic />
        </Suspense>
        <CameraRig center={center} followId={followId} followDistance={followDistance} cctv={cctv} focus={focus} maxDistance={air?.maxDistance} />
      </PlaybackProvider>
    </Canvas>
  )
}
