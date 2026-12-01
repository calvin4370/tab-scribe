import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Api, ProjectSummary, Settings } from '../lib/api'
import { AudioEngine } from '../lib/audioEngine'
import { TimeMap } from '../lib/timeMap'
import { STEM_LABELS, fmtTime, keyName } from '../lib/presets'
import Processing from './Processing'
import ScoreView, { ScoreHandle } from './ScoreView'
import TrackPanel from './TrackPanel'
import EditPanel from './EditPanel'
import ExportDialog from './ExportDialog'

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
  if (jobId) return <Processing api={api} jobId={jobId} title={project.title} onFinished={onFinished} />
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
  const engine = useRef<AudioEngine | null>(null)
  const [mode, setMode] = useState<Mode>('stems')
  const [playing, setPlaying] = useState(false)
  const [time, setTime] = useState(0)
  const [stemsLoaded, setStemsLoaded] = useState(0)
  const [stemError, setStemError] = useState<string | null>(null)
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

  const timeMap = useMemo(
    () => (arranged.grid ? new TimeMap(arranged.grid.times, arranged.grid.ticks) : TimeMap.empty()),
    [arranged.grid]
  )
  const stemNames = Object.keys(project.stems)
  const duration = project.durationSec || engine.current?.duration || 0

  // load stems for playback
  useEffect(() => {
    const eng = new AudioEngine()
    engine.current = eng
    eng.onEnded = () => setPlaying(false)
    let cancelled = false
    ;(async () => {
      for (const name of stemNames) {
        try {
          const buf = await api.audioBytes(project.id, name)
          if (cancelled) return
          await eng.load(name, buf)
          setStemsLoaded((n) => n + 1)
        } catch (e) {
          if (!cancelled) setStemError((e as Error).message)
        }
      }
    })()
    return () => {
      cancelled = true
      eng.dispose()
      engine.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [project.id])

  // drive the score cursor from the stem playback clock
  useEffect(() => {
    if (!playing || mode !== 'stems') return
    let raf = 0
    const step = () => {
      const eng = engine.current
      if (eng) {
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

  const switchMode = (m: Mode) => {
    if (m === mode) return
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
      } catch (e) {
        setEditError((e as Error).message)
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
          onChange={(e) => {
            const t = +e.target.value
            engine.current?.seek(t)
            setTime(t)
            score.current?.setTick(timeMap.tickAt(t))
            score.current?.scrollToCursor()
          }}
        />
        <span className="muted small">bar {currentMeasure}</span>
        <div className="segmented small">
          <button className={mode === 'stems' ? 'on' : ''} onClick={() => switchMode('stems')} title="Play the separated recording">
            Recording
          </button>
          <button className={mode === 'synth' ? 'on' : ''} onClick={() => switchMode('synth')} title="Play the tabs with a synthesizer">
            Tab playback
          </button>
        </div>
        {mode === 'stems' && (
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
        <div className="zoom">
          <button className="icon-btn" onClick={() => setZoom((z) => Math.max(0.5, +(z - 0.1).toFixed(2)))}>
            −
          </button>
          <span className="small muted">{Math.round(zoom * 100)}%</span>
          <button className="icon-btn" onClick={() => setZoom((z) => Math.min(1.6, +(z + 0.1).toFixed(2)))}>
            +
          </button>
        </div>
      </div>
      {stemError && <div className="banner warn">Could not load all audio stems: {stemError}</div>}
      {editError && <div className="banner error">{editError}</div>}

      <div className="ws-body">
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
          />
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
