import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Api, ProjectSummary, Settings } from '../lib/api'
import { AudioEngine } from '../lib/audioEngine'
import { TimeMap } from '../lib/timeMap'
import { Picked } from '../lib/noteEdits'
import { STEM_LABELS, fmtTime, keyName } from '../lib/presets'
import Processing from './Processing'
import ScoreView, { ScoreHandle } from './ScoreView'
import TrackPanel from './TrackPanel'
import EditPanel from './EditPanel'
import ExportDialog from './ExportDialog'
import Mixer from './Mixer'
import NoteEditor from './NoteEditor'

type Mode = 'stems' | 'synth'

export default function ProjectView({
  api,
  projectId,
  onDeleted,
  onChanged
}: {
  api: Api
  projectId: string
  onDeleted: () => void
  onChanged: () => void
}) {
  const [project, setProject] = useState<ProjectSummary | null>(null)
  const [jobId, setJobId] = useState<string | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      const p = await api.project(projectId)
      setProject(p)
      setJobId(p.activeJob)
      setLoadError(null)
    } catch (e) {
      setLoadError((e as Error).message)
    }
  }, [api, projectId])

  useEffect(() => {
    void load()
  }, [load])

  const onFinished = useCallback(() => {
    setJobId(null)
    void load()
    onChanged()
  }, [load, onChanged])

  if (loadError) return <div className="center-msg error-text">{loadError}</div>
  if (!project) return <div className="center-msg muted">Loading…</div>
  if (jobId) return <Processing api={api} jobId={jobId} title={project.title} mode={project.mode} onFinished={onFinished} />
  if (!project.arranged && project.mode === 'stems' && Object.keys(project.stems).length > 0 && project.status !== 'failed') {
    return (
      <StemsOnly
        api={api}
        project={project}
        onMakeTabs={async () => {
          const r = await api.makeTabs(project.id)
          setProject({ ...project, mode: 'tabs' })
          setJobId(r.jobId)
        }}
        onDeleted={onDeleted}
      />
    )
  }
  if (!project.arranged) {
    return (
      <div className="center-msg">
        <h2>{project.title}</h2>
        <p className="error-text">{project.error ?? 'This song has not been processed yet.'}</p>
        <div className="row gap">
          <button className="btn primary" onClick={async () => setJobId((await api.run(project.id)).jobId)}>
            {project.status === 'failed' ? 'Retry' : 'Process'}
          </button>
          <button
            className="btn ghost danger"
            onClick={async () => {
              if (confirm(`Delete "${project.title}"?`)) {
                await api.deleteProject(project.id)
                onDeleted()
              }
            }}
          >
            Delete
          </button>
        </div>
      </div>
    )
  }
  return (
    <Workspace
      api={api}
      project={project}
      setProject={setProject}
      onRerun={(id) => setJobId(id)}
      onDeleted={onDeleted}
    />
  )
}

/** Load the separated tracks of a song into a player. */
function useStems(api: Api, projectId: string, stemNames: string[], onEnded: () => void) {
  const engine = useRef<AudioEngine | null>(null)
  const [loaded, setLoaded] = useState(0)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    const eng = new AudioEngine()
    engine.current = eng
    eng.onEnded = onEnded
    let cancelled = false
    setLoaded(0)
    ;(async () => {
      for (const name of stemNames) {
        try {
          const buf = await api.audioBytes(projectId, name)
          if (cancelled) return
          await eng.load(name, buf)
          if (!cancelled) setLoaded((n) => n + 1)
        } catch (e) {
          if (!cancelled) setError((e as Error).message)
        }
      }
    })()
    return () => {
      cancelled = true
      eng.dispose()
      engine.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId])
  return { engine, loaded, error }
}

/** Repeat a part of the song. */
function LoopControls({ engine, time, onChange }: { engine: AudioEngine | null; time: number; onChange: () => void }) {
  const [from, setFrom] = useState<number | null>(null)
  const loop = engine?.loop ?? null
  const set = (l: AudioEngine['loop']) => {
    if (engine) engine.loop = l
    onChange()
  }
  if (loop)
    return (
      <button className="btn small ghost" title="Stop repeating" onClick={() => set(null)}>
        Loop {fmtTime(loop.from)}–{fmtTime(loop.to)} ✕
      </button>
    )
  if (from === null)
    return (
      <button className="btn small ghost" title="Start of the part to repeat" onClick={() => setFrom(time)}>
        Loop from here
      </button>
    )
  return (
    <button
      className="btn small"
      title="End of the part to repeat"
      onClick={() => {
        if (time > from + 0.5) set({ from, to: time })
        setFrom(null)
      }}
    >
      {time > from + 0.5 ? `Loop ${fmtTime(from)} to here` : 'Cancel loop'}
    </button>
  )
}

/** A song that was only separated: player and mixer, without tabs. */
function StemsOnly({
  api,
  project,
  onMakeTabs,
  onDeleted
}: {
  api: Api
  project: ProjectSummary
  onMakeTabs: () => Promise<void>
  onDeleted: () => void
}) {
  const stemNames = Object.keys(project.stems)
  const [playing, setPlaying] = useState(false)
  const [time, setTime] = useState(0)
  const [busy, setBusy] = useState(false)
  const [, redraw] = useState(0)
  const { engine, loaded, error } = useStems(api, project.id, stemNames, () => setPlaying(false))
  const duration = project.durationSec || engine.current?.duration || 0

  useEffect(() => {
    if (!playing) return
    let raf = 0
    const step = () => {
      engine.current?.checkLoop()
      setTime(engine.current?.currentTime() ?? 0)
      raf = requestAnimationFrame(step)
    }
    raf = requestAnimationFrame(step)
    return () => cancelAnimationFrame(raf)
  }, [playing, engine])

  const toggle = useCallback(() => {
    const eng = engine.current
    if (!eng || loaded === 0) return
    if (eng.playing) eng.pause()
    else eng.play()
    setPlaying(eng.playing)
  }, [engine, loaded])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).tagName === 'INPUT' || e.code !== 'Space') return
      e.preventDefault()
      toggle()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [toggle])

  const seek = (t: number) => {
    engine.current?.seek(t)
    setTime(t)
  }
  return (
    <div className="workspace">
      <header className="ws-header">
        <div className="ws-title">
          <h2 className="ellipsis" title={project.title}>
            {project.title}
          </h2>
          <div className="muted small">
            {project.artist ? `${project.artist} · ` : ''}
            {fmtTime(duration)} · {project.preset} separation · tracks only
          </div>
        </div>
        <div className="row gap">
          <Menu
            items={[
              {
                label: 'Delete song',
                danger: true,
                onClick: async () => {
                  if (confirm(`Delete "${project.title}" and all its files?`)) {
                    await api.deleteProject(project.id)
                    onDeleted()
                  }
                }
              }
            ]}
          />
          <button
            className="btn primary"
            disabled={busy}
            onClick={async () => {
              setBusy(true)
              engine.current?.pause()
              try {
                await onMakeTabs()
              } finally {
                setBusy(false)
              }
            }}
          >
            Make tabs
          </button>
        </div>
      </header>
      <div className="transport">
        <button className="play-btn" onClick={toggle} disabled={loaded === 0}>
          {playing ? '❚❚' : '▶'}
        </button>
        <span className="time">
          {fmtTime(time)} / {fmtTime(duration)}
        </span>
        <input className="seek" type="range" min={0} max={duration || 1} step={0.1} value={Math.min(time, duration)} onChange={(e) => seek(+e.target.value)} />
        <LoopControls engine={engine.current} time={time} onChange={() => redraw((x) => x + 1)} />
      </div>
      {error && <div className="banner warn">Could not load all tracks: {error}</div>}
      <Mixer
        api={api}
        projectId={project.id}
        engine={engine.current}
        stemNames={stemNames}
        time={time}
        duration={duration}
        onSeek={seek}
        onChange={() => redraw((x) => x + 1)}
      />
    </div>
  )
}

function Workspace({
  api,
  project,
  setProject,
  onRerun,
  onDeleted
}: {
  api: Api
  project: ProjectSummary
  setProject: (p: ProjectSummary) => void
  onRerun: (jobId: string) => void
  onDeleted: () => void
}) {
  const arranged = project.arranged!
  const score = useRef<ScoreHandle>(null)
  const [view, setView] = useState<'tabs' | 'mixer'>('tabs')
  const [mode, setMode] = useState<Mode>('stems')
  const [playing, setPlaying] = useState(false)
  const [time, setTime] = useState(0)
  const [, forceStems] = useState(0)
  const [selected, setSelected] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [editError, setEditError] = useState<string | null>(null)
  const [undo, setUndo] = useState<Settings[]>([])
  const [redo, setRedo] = useState<Settings[]>([])
  const [showExport, setShowExport] = useState(false)
  const [zoom, setZoom] = useState(0.9)
  const [synthReady, setSynthReady] = useState(false)
  const lastMeasure = useRef(0)
  const [editing, setEditing] = useState(false)
  const [picked, setPicked] = useState<Picked | null>(null)
  const [listening, setListening] = useState(false)
  const beforeListen = useRef<{ solo: Record<string, boolean>; muted: Record<string, boolean>; loop: AudioEngine['loop'] } | null>(null)

  const timeMap = useMemo(
    () => (arranged.grid ? new TimeMap(arranged.grid.times, arranged.grid.ticks) : TimeMap.empty()),
    [arranged.grid]
  )
  const stemNames = Object.keys(project.stems)
  const { engine, loaded: stemsLoaded, error: stemError } = useStems(api, project.id, stemNames, () => setPlaying(false))
  const duration = project.durationSec || engine.current?.duration || 0

  // drive the score cursor from the stem playback clock
  useEffect(() => {
    if (!playing || mode !== 'stems') return
    let raf = 0
    const step = () => {
      const eng = engine.current
      if (eng) {
        eng.checkLoop()
        const t = eng.currentTime()
        setTime(t)
        const tick = timeMap.tickAt(t)
        score.current?.setTick(tick)
        const m = measureAt(arranged, tick)
        if (m !== lastMeasure.current) {
          lastMeasure.current = m
          score.current?.scrollToCursor()
        }
      }
      raf = requestAnimationFrame(step)
    }
    raf = requestAnimationFrame(step)
    return () => cancelAnimationFrame(raf)
  }, [playing, mode, timeMap, arranged])

  // alphaTab's state events are unreliable before the synth is fully initialised: poll
  useEffect(() => {
    const t = setInterval(() => {
      setSynthReady(!!score.current?.synthReady())
      if (mode === 'synth') setPlaying(!!score.current?.synthPlaying())
    }, 250)
    return () => clearInterval(t)
  }, [mode])

  const togglePlay = useCallback(() => {
    if (mode === 'synth') {
      score.current?.synthPlayPause()
      return
    }
    const eng = engine.current
    if (!eng || stemsLoaded === 0) return
    if (eng.playing) {
      eng.pause()
      setPlaying(false)
    } else {
      eng.play()
      setPlaying(true)
    }
  }, [mode, stemsLoaded])

  const seekTick = useCallback(
    (tick: number) => {
      if (mode !== 'stems') return
      const t = Math.max(0, timeMap.timeAt(tick))
      engine.current?.seek(t)
      setTime(t)
      score.current?.setTick(tick)
    },
    [mode, timeMap]
  )

  /** Stop repeating a bar and put the mix back as it was. */
  const stopListening = () => {
    const eng = engine.current
    const old = beforeListen.current
    if (!eng || !old) return
    eng.pause()
    setPlaying(false)
    eng.loop = old.loop
    for (const s of eng.stems) eng.setStem(s.name, { solo: old.solo[s.name] ?? false, muted: old.muted[s.name] ?? false })
    beforeListen.current = null
    setListening(false)
  }
  /** Repeat the selected bar of the recording, with only this instrument. */
  const listen = () => {
    if (listening) return stopListening()
    const eng = engine.current
    const track = picked && arranged.tracks[picked.trackIndex]
    if (!eng || !track || !picked || stemsLoaded === 0) return
    switchMode('stems')
    const i = measureAt(arranged, picked.tick) - 1
    const from = Math.max(0, timeMap.timeAt(arranged.measures[i].startTick))
    const next = arranged.measures[i + 1]
    const to = next ? timeMap.timeAt(next.startTick) : duration
    beforeListen.current = {
      solo: Object.fromEntries(eng.stems.map((s) => [s.name, s.solo])),
      muted: Object.fromEntries(eng.stems.map((s) => [s.name, s.muted])),
      loop: eng.loop
    }
    if (eng.stems.some((s) => s.name === track.stem))
      for (const s of eng.stems) eng.setStem(s.name, { solo: s.name === track.stem, muted: false })
    eng.loop = { from, to }
    eng.play(from)
    setPlaying(true)
    setListening(true)
  }

  const switchMode = (m: Mode) => {
    if (m === mode) return
    stopListening()
    engine.current?.pause()
    score.current?.synthStop()
    setPlaying(false)
    setMode(m)
  }

  const applySettings = useCallback(
    async (next: Settings, record = true) => {
      setBusy(true)
      setEditError(null)
      const prev = project.settings
      try {
        const p = await api.putSettings(project.id, next)
        if (record) {
          setUndo((u) => [...u.slice(-49), prev])
          setRedo([])
        }
        setProject(p)
        return true
      } catch (e) {
        setEditError((e as Error).message)
        return false
      } finally {
        setBusy(false)
      }
    },
    [api, project.id, project.settings, setProject]
  )

  const doUndo = useCallback(async () => {
    const prev = undo[undo.length - 1]
    if (!prev || busy) return
    setUndo((u) => u.slice(0, -1))
    setRedo((r) => [...r, project.settings])
    await applySettings({ ...prev }, false)
  }, [undo, busy, project.settings, applySettings])

  const doRedo = useCallback(async () => {
    const next = redo[redo.length - 1]
    if (!next || busy) return
    setRedo((r) => r.slice(0, -1))
    setUndo((u) => [...u, project.settings])
    await applySettings({ ...next }, false)
  }, [redo, busy, project.settings, applySettings])

  // keyboard: space = play/pause, ctrl+z / ctrl+y = undo/redo
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement).tagName
      if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA') return
      if (e.code === 'Space') {
        e.preventDefault()
        togglePlay()
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') {
        e.preventDefault()
        void (e.shiftKey ? doRedo() : doUndo())
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'y') {
        e.preventDefault()
        void doRedo()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [togglePlay, doUndo, doRedo])

  const seekTime = (t: number) => {
    engine.current?.seek(t)
    setTime(t)
    score.current?.setTick(timeMap.tickAt(t))
    score.current?.scrollToCursor()
  }
  // the part a separated track became, for "make guitar tab"
  const trackOfStem = (stem: string) => arranged.tracks.find((t) => t.stem === stem && !t.id.endsWith('@guitar'))
  const toggleGuitarCopy = (id: string) => {
    const s: Settings = JSON.parse(JSON.stringify(project.settings))
    s.tracks[id] = { ...(s.tracks[id] ?? {}), guitarCopy: !s.tracks[id]?.guitarCopy }
    delete s.tracks[id + '@guitar']
    void applySettings(s)
  }
  const visible = arranged.tracks
    .map((t, i) => ((project.settings.tracks[t.id]?.visible ?? true) ? i : -1))
    .filter((i) => i >= 0)
  const selectedTrack = arranged.tracks.find((t) => t.id === selected) ?? null
  const currentTick = timeMap.tickAt(time)
  const currentMeasure = measureAt(arranged, currentTick)
  const eng = engine.current
  const tempos = Array.from(new Set(arranged.measures.map((m) => m.tempoBpm)))

  return (
    <div className="workspace">
      <header className="ws-header">
        <div className="ws-title">
          <h2 className="ellipsis" title={project.title}>
            {project.title}
          </h2>
          <div className="muted small">
            {project.artist ? `${project.artist} · ` : ''}
            {keyName(arranged.detected.key)} · {tempos.length === 1 ? `${tempos[0]} BPM` : `${Math.min(...tempos)}–${Math.max(...tempos)} BPM`} ·{' '}
            {arranged.measures.length} bars · {fmtTime(project.durationSec)} · {project.preset} separation
          </div>
        </div>
        <div className="segmented">
          <button className={view === 'tabs' ? 'on' : ''} onClick={() => setView('tabs')}>
            Tabs
          </button>
          <button
            className={view === 'mixer' ? 'on' : ''}
            onClick={() => {
              stopListening()
              switchMode('stems')
              setEditing(false)
              setPicked(null)
              setView('mixer')
            }}
          >
            Mixer
          </button>
        </div>
        <div className="row gap">
          <button className="btn small ghost" disabled={!undo.length || busy} onClick={doUndo} title="Undo (Ctrl+Z)">
            ↶ Undo
          </button>
          <button className="btn small ghost" disabled={!redo.length || busy} onClick={doRedo} title="Redo (Ctrl+Y)">
            ↷ Redo
          </button>
          <Menu
            items={[
              {
                label: project.preset === 'quality' ? 'Re-run with fast separation' : 'Re-run with quality separation',
                onClick: async () => onRerun((await api.setPreset(project.id, project.preset === 'quality' ? 'fast' : 'quality')).jobId)
              },
              { label: 'Re-transcribe from scratch', onClick: async () => onRerun((await api.run(project.id, 'tuning')).jobId) },
              {
                label: 'Delete song',
                danger: true,
                onClick: async () => {
                  if (confirm(`Delete "${project.title}" and all its files?`)) {
                    await api.deleteProject(project.id)
                    onDeleted()
                  }
                }
              }
            ]}
          />
          <button className="btn primary" onClick={() => setShowExport(true)}>
            Export
          </button>
        </div>
      </header>

      <div className="transport">
        <button className="play-btn" onClick={togglePlay} disabled={mode === 'stems' ? stemsLoaded === 0 : !synthReady}>
          {playing ? '❚❚' : '▶'}
        </button>
        <span className="time">
          {fmtTime(time)} / {fmtTime(duration)}
        </span>
        <input
          className="seek"
          type="range"
          min={0}
          max={duration || 1}
          step={0.1}
          value={Math.min(time, duration)}
          disabled={mode !== 'stems'}
          onChange={(e) => seekTime(+e.target.value)}
        />
        <span className="muted small">bar {currentMeasure}</span>
        {mode === 'stems' && <LoopControls engine={eng} time={time} onChange={() => forceStems((x) => x + 1)} />}
        {view === 'tabs' && <div className="segmented small">
          <button className={mode === 'stems' ? 'on' : ''} onClick={() => switchMode('stems')} title="Play the separated recording">
            Recording
          </button>
          <button className={mode === 'synth' ? 'on' : ''} onClick={() => switchMode('synth')} title="Play the tabs with a synthesizer">
            Tab playback
          </button>
        </div>}
        {mode === 'stems' && view === 'tabs' && (
          <div className="stem-mixer">
            {stemNames.map((s) => {
              const st = eng?.stems.find((x) => x.name === s)
              return (
                <button
                  key={s}
                  className={`stem-chip ${st?.solo ? 'solo' : ''} ${st?.muted ? 'muted' : ''} ${st ? '' : 'loading'}`}
                  title="Click: mute · Shift+click: solo"
                  onClick={(e) => {
                    if (!st) return
                    eng!.setStem(s, e.shiftKey ? { solo: !st.solo } : { muted: !st.muted })
                    forceStems((x) => x + 1)
                  }}
                >
                  {STEM_LABELS[s] ?? s}
                </button>
              )
            })}
          </div>
        )}
        {view === 'tabs' && (
          <button
            className={`btn small ${editing ? 'primary' : ''}`}
            title="Click notes in a guitar or bass tab to change them"
            onClick={() => {
              stopListening()
              setEditing((x) => !x)
              setPicked(null)
            }}
          >
            {editing ? 'Done editing' : 'Edit notes'}
          </button>
        )}
        {view === 'tabs' && <div className="zoom">
          <button className="icon-btn" onClick={() => setZoom((z) => Math.max(0.5, +(z - 0.1).toFixed(2)))}>
            −
          </button>
          <span className="small muted">{Math.round(zoom * 100)}%</span>
          <button className="icon-btn" onClick={() => setZoom((z) => Math.min(1.6, +(z + 0.1).toFixed(2)))}>
            +
          </button>
        </div>}
      </div>
      {stemError && <div className="banner warn">Could not load all audio stems: {stemError}</div>}
      {editError && <div className="banner error">{editError}</div>}

      {view === 'mixer' && (
        <Mixer
          api={api}
          projectId={project.id}
          engine={eng}
          stemNames={stemNames}
          time={time}
          duration={duration}
          onSeek={seekTime}
          onChange={() => forceStems((x) => x + 1)}
          actions={(stem) => {
            const t = trackOfStem(stem)
            if (!t || !['vocals', 'keys', 'other', 'bass'].includes(t.role)) return null
            const on = !!project.settings.tracks[t.id]?.guitarCopy
            return (
              <button
                className="btn small"
                disabled={busy}
                onClick={() => {
                  if (!on) {
                    setSelected(t.id + '@guitar')
                    setView('tabs')
                  }
                  toggleGuitarCopy(t.id)
                }}
              >
                {on ? 'Remove guitar tab' : 'Make guitar tab'}
              </button>
            )
          }}
        />
      )}
      <div className={`ws-body ${view === 'mixer' ? 'hidden' : ''}`}>
        <TrackPanel
          tracks={arranged.tracks}
          settings={project.settings}
          selected={selected}
          onSelect={setSelected}
          onToggle={(id, field) => {
            const s: Settings = JSON.parse(JSON.stringify(project.settings))
            const cur = s.tracks[id]?.[field] ?? true
            s.tracks[id] = { ...(s.tracks[id] ?? {}), [field]: !cur }
            void applySettings(s)
          }}
          stemMuted={(stem) => !!eng?.stems.find((x) => x.name === stem)?.muted}
          stemSolo={(stem) => !!eng?.stems.find((x) => x.name === stem)?.solo}
          onStemMute={(stem) => {
            const st = eng?.stems.find((x) => x.name === stem)
            if (st) eng!.setStem(stem, { muted: !st.muted })
            arranged.tracks.forEach((t, i) => {
              if (t.stem === stem || (stem === 'piano' && t.stem === 'piano')) score.current?.setTrackMute(i, !st?.muted)
            })
            forceStems((x) => x + 1)
          }}
          onStemSolo={(stem) => {
            const st = eng?.stems.find((x) => x.name === stem)
            if (st) eng!.setStem(stem, { solo: !st.solo })
            forceStems((x) => x + 1)
          }}
        />
        <div className="score-area">
          <div className="score-box">
          <ScoreView
            ref={score}
            api={api}
            projectId={project.id}
            revision={project.settings.revision}
            visible={visible}
            zoom={zoom}
            onSeek={seekTick}
            onReady={setSynthReady}
            onSynthState={(p) => mode === 'synth' && setPlaying(p)}
            onSynthPosition={(tick) => {
              if (mode === 'synth') setTime(Math.max(0, timeMap.timeAt(tick)))
            }}
            editing={editing}
            picked={picked}
            onPick={setPicked}
          />
          </div>
          {editing && (
            <NoteEditor
              arranged={arranged}
              settings={project.settings}
              timeMap={timeMap}
              picked={picked}
              busy={busy}
              listening={listening}
              onPick={setPicked}
              onChange={applySettings}
              onListen={listen}
            />
          )}
        </div>
        <EditPanel
          settings={project.settings}
          arranged={arranged}
          track={selectedTrack}
          busy={busy}
          onChange={(s) => void applySettings(s)}
          currentMeasure={currentMeasure}
        />
      </div>
      {showExport && <ExportDialog api={api} project={project} onClose={() => setShowExport(false)} />}
    </div>
  )
}

function measureAt(arranged: { measures: { number: number; startTick: number }[] }, tick: number): number {
  const ms = arranged.measures
  let lo = 0
  let hi = ms.length - 1
  if (hi < 0) return 1
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1
    if (ms[mid].startTick <= tick) lo = mid
    else hi = mid - 1
  }
  return ms[lo].number
}

function Menu({ items }: { items: { label: string; onClick: () => void; danger?: boolean }[] }) {
  const [open, setOpen] = useState(false)
  useEffect(() => {
    if (!open) return
    const close = () => setOpen(false)
    window.addEventListener('click', close)
    return () => window.removeEventListener('click', close)
  }, [open])
  return (
    <div className="menu" onClick={(e) => e.stopPropagation()}>
      <button className="btn small ghost" onClick={() => setOpen((o) => !o)}>
        ⋯
      </button>
      {open && (
        <div className="menu-list">
          {items.map((it) => (
            <button
              key={it.label}
              className={it.danger ? 'danger' : ''}
              onClick={() => {
                setOpen(false)
                it.onClick()
              }}
            >
              {it.label}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
