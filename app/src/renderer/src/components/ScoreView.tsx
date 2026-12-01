import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react'
import * as alphaTab from '@coderline/alphatab'
import { Api } from '../lib/api'

export interface ScoreHandle {
  /** move the playback cursor (score ticks) without playing the synth */
  setTick(tick: number): void
  scrollToCursor(): void
  synthPlayPause(): void
  synthStop(): void
  synthTick(): number
  synthPlaying(): boolean
  synthReady(): boolean
  setSynthVolume(v: number): void
  setTrackMute(index: number, mute: boolean): void
}

interface Props {
  api: Api
  projectId: string
  revision: number
  visible: number[] // track indexes to render
  zoom: number
  onSeek: (tick: number) => void
  onSynthState: (playing: boolean) => void
  onSynthPosition: (tick: number, seconds: number) => void
  onReady: (ready: boolean) => void
}

const ScoreView = forwardRef<ScoreHandle, Props>(function ScoreView(props, ref) {
  const host = useRef<HTMLDivElement>(null)
  const scroller = useRef<HTMLDivElement>(null)
  const at = useRef<alphaTab.AlphaTabApi | null>(null)
  const score = useRef<alphaTab.model.Score | null>(null)
  const lastTick = useRef(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const cb = useRef(props)
  cb.current = props

  // create the alphaTab instance once
  useEffect(() => {
    const base = new URL('.', window.location.href).href
    const api = new alphaTab.AlphaTabApi(host.current!, {
      core: { fontDirectory: base + 'font/', logLevel: 'warning' },
      // our GP5 files store text as UTF-8 (GP3-5 files default to a Windows code page)
      importer: { encoding: 'utf-8', gp3To5encoding: 'utf-8' },
      display: { layoutMode: 'page', scale: props.zoom, staveProfile: 'default' },
      player: {
        playerMode: 'EnabledSynthesizer',
        soundFont: base + 'soundfont/sonivox.sf2',
        scrollElement: scroller.current!,
        scrollMode: 'continuous',
        enableCursor: true,
        enableAnimatedBeatCursor: true,
        enableUserInteraction: true
      }
    } as alphaTab.json.SettingsJson)
    at.current = api
    api.scoreLoaded.on((s) => {
      score.current = s
    })
    api.renderFinished.on(() => {
      setLoading(false)
      if (lastTick.current > 0) api.tickPosition = lastTick.current
    })
    api.playerReady.on(() => cb.current.onReady(true))
    api.playerStateChanged.on((e) => cb.current.onSynthState(e.state === alphaTab.synth.PlayerState.Playing))
    api.playerPositionChanged.on((e) => cb.current.onSynthPosition(e.currentTick, e.currentTime / 1000))
    api.beatMouseDown.on((beat) => cb.current.onSeek(beat.absolutePlaybackStart))
    api.error.on((e) => setError(String(e?.message ?? e)))
    return () => {
      api.destroy()
      at.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // (re)load the preview whenever the arrangement revision changes
  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    props.api
      .previewBytes(props.projectId, props.revision)
      .then((buf) => {
        if (cancelled || !at.current) return
        lastTick.current = at.current.tickPosition || lastTick.current
        at.current.load(new Uint8Array(buf), props.visible.length ? props.visible : undefined)
      })
      .catch((e) => !cancelled && setError((e as Error).message))
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.projectId, props.revision])

  // visible tracks
  useEffect(() => {
    const api = at.current
    const s = score.current
    if (!api || !s) return
    const tracks = props.visible.map((i) => s.tracks[i]).filter(Boolean)
    if (tracks.length) api.renderTracks(tracks)
  }, [props.visible.join(',')]) // eslint-disable-line react-hooks/exhaustive-deps

  // zoom
  useEffect(() => {
    const api = at.current
    if (!api) return
    api.settings.display.scale = props.zoom
    api.updateSettings()
    api.render()
  }, [props.zoom])

  useImperativeHandle(ref, () => ({
    setTick(tick: number) {
      if (at.current) at.current.tickPosition = tick
      lastTick.current = tick
    },
    scrollToCursor() {
      at.current?.scrollToCursor()
    },
    synthPlayPause() {
      at.current?.playPause()
    },
    synthStop() {
      at.current?.stop()
    },
    synthTick() {
      return at.current?.tickPosition ?? 0
    },
    synthPlaying() {
      return at.current?.playerState === alphaTab.synth.PlayerState.Playing
    },
    synthReady() {
      return !!at.current?.isReadyForPlayback
    },
    setSynthVolume(v: number) {
      if (at.current) at.current.masterVolume = v
    },
    setTrackMute(index: number, mute: boolean) {
      const t = score.current?.tracks[index]
      if (t && at.current) at.current.changeTrackMute([t], mute)
    }
  }))

  return (
    <div className="score-scroller" ref={scroller}>
      {loading && <div className="score-overlay">Rendering tabs…</div>}
      {error && <div className="score-overlay error-text">{error}</div>}
      <div className="score-host" ref={host} />
    </div>
  )
})

export default ScoreView
