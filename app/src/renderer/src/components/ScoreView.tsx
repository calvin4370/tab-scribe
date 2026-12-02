import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react'
import * as alphaTab from '@coderline/alphatab'
import { Api } from '../lib/api'
import type { Picked } from '../lib/noteEdits'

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
  editing: boolean
  picked: Picked | null
  onPick: (p: Picked | null) => void
}

const ScoreView = forwardRef<ScoreHandle, Props>(function ScoreView(props, ref) {
  const host = useRef<HTMLDivElement>(null)
  const scroller = useRef<HTMLDivElement>(null)
  const at = useRef<alphaTab.AlphaTabApi | null>(null)
  const score = useRef<alphaTab.model.Score | null>(null)
  const lastTick = useRef(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [marks, setMarks] = useState<{ x: number; y: number; w: number; h: number }[]>([])
  const keepScroll = useRef<number | null>(null)
  const cb = useRef(props)
  cb.current = props

  // create the alphaTab instance once
  useEffect(() => {
    const base = new URL('.', window.location.href).href
    const api = new alphaTab.AlphaTabApi(host.current!, {
      core: { fontDirectory: base + 'font/', logLevel: 'warning', includeNoteBounds: true },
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
    api.postRenderFinished.on(() => {
      if (keepScroll.current !== null && scroller.current) scroller.current.scrollTop = keepScroll.current
      keepScroll.current = null
      const p = cb.current.editing ? cb.current.picked : null
      const beat = findBeat(score.current, p)
      setMarks(findMarks(api, beat, p))
      // a moved note can land a little off (e.g. in a triplet): follow it
      if (p && beat && beat.absolutePlaybackStart !== p.tick) cb.current.onPick({ ...p, tick: beat.absolutePlaybackStart })
    })
    api.playerReady.on(() => cb.current.onReady(true))
    api.playerStateChanged.on((e) => cb.current.onSynthState(e.state === alphaTab.synth.PlayerState.Playing))
    api.playerPositionChanged.on((e) => cb.current.onSynthPosition(e.currentTick, e.currentTime / 1000))
    api.beatMouseDown.on((beat) => {
      cb.current.onSeek(beat.absolutePlaybackStart)
      if (cb.current.editing) cb.current.onPick(pickBeat(beat))
    })
    // fires after beatMouseDown when the click is on a note
    api.noteMouseDown.on((note) => cb.current.editing && cb.current.onPick(pickNote(note)))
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
        keepScroll.current = score.current ? (scroller.current?.scrollTop ?? null) : null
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

  // outline of the selected note
  useEffect(() => {
    const p = props.editing ? props.picked : null
    setMarks(at.current ? findMarks(at.current, findBeat(score.current, p), p) : [])
  }, [props.picked, props.editing])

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
      <div className="score-wrap">
        <div className="score-host" ref={host} />
        {marks.map((m, i) => (
          <div key={i} className="note-mark" style={{ left: m.x, top: m.y, width: m.w, height: m.h }} />
        ))}
      </div>
    </div>
  )
})

function pickBeat(beat: alphaTab.model.Beat): Picked {
  return {
    trackIndex: beat.voice.bar.staff.track.index,
    tick: beat.absolutePlaybackStart,
    string: null,
    fret: null,
    length: beat.playbackDuration / 960
  }
}

function pickNote(note: alphaTab.model.Note): Picked {
  let n = note // a tied note belongs to the one that started it
  while (n.isTieDestination && n.tieOrigin) n = n.tieOrigin
  if (!n.isStringed) return pickBeat(n.beat)
  let length = 0
  for (let t: alphaTab.model.Note | null = n; t; t = t.tieDestination) length += t.beat.playbackDuration / 960
  return { ...pickBeat(n.beat), string: n.beat.voice.bar.staff.tuning.length - n.string + 1, fret: n.fret, length }
}

const stringOf = (n: alphaTab.model.Note) => n.beat.voice.bar.staff.tuning.length - n.string + 1

/** The drawn beat that holds the selection: the nearest one with that note, else the nearest. */
function findBeat(score: alphaTab.model.Score | null, p: Picked | null): alphaTab.model.Beat | null {
  const track = p && score?.tracks[p.trackIndex]
  if (!p || !track) return null
  let best: alphaTab.model.Beat | null = null
  let bestCost = 170 // ticks
  for (const bar of track.staves[0].bars)
    for (const beat of bar.voices[0].beats) {
      const has = p.string === null || beat.notes.some((n) => !n.isTieDestination && stringOf(n) === p.string && n.fret === p.fret)
      const cost = Math.abs(beat.absolutePlaybackStart - p.tick) + (has ? 0 : 1000)
      if (cost < bestCost) {
        best = beat
        bestCost = cost
      }
    }
  return best
}

/** Where the selected note (or empty beat) is drawn. */
function findMarks(api: alphaTab.AlphaTabApi, best: alphaTab.model.Beat | null, p: Picked | null) {
  const lookup = api.boundsLookup
  if (!p || !lookup) return []
  const found = best ? (lookup.findBeats(best) ?? []) : []
  const out: { x: number; y: number; w: number; h: number }[] = []
  for (const b of found) {
    const notes = (b.notes ?? []).filter((n) => p.string !== null && stringOf(n.note) === p.string)
    for (const n of notes) out.push(pad(n.noteHeadBounds, 4))
    if (p.string === null) out.push(pad(b.visualBounds, 2))
  }
  return out
}

function pad(b: { x: number; y: number; w: number; h: number }, by: number) {
  return { x: b.x - by, y: b.y - by, w: b.w + 2 * by, h: b.h + 2 * by }
}

export default ScoreView
