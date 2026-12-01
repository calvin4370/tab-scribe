import { useCallback, useEffect, useMemo, useState } from 'react'
import type { BackendInfo } from '../../preload/index.d'
import { Api, ProjectListItem } from './lib/api'
import Home from './components/Home'
import ProjectView from './components/ProjectView'

type View = { kind: 'home' } | { kind: 'project'; id: string }

export default function App() {
  const [info, setInfo] = useState<BackendInfo | null>(null)
  const [view, setView] = useState<View>({ kind: 'home' })
  const [projects, setProjects] = useState<ProjectListItem[]>([])

  useEffect(() => {
    void window.tabscribe.backendInfo().then(setInfo)
    return window.tabscribe.onBackendStatus(setInfo)
  }, [])

  const api = useMemo(() => (info?.status === 'ready' ? new Api(info) : null), [info])

  const refresh = useCallback(async () => {
    if (!api) return
    try {
      setProjects(await api.projects())
    } catch {
      /* backend restarting */
    }
  }, [api])

  useEffect(() => {
    void refresh()
    const t = setInterval(refresh, 4000)
    return () => clearInterval(t)
  }, [refresh])

  if (!info || info.status !== 'ready' || !api) return <BackendScreen info={info} />

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark">♪</span> Tab Scribe
        </div>
        <button className="btn primary block" onClick={() => setView({ kind: 'home' })}>
          + New transcription
        </button>
        <div className="sidebar-label">Songs</div>
        <nav className="project-list">
          {projects.length === 0 && <div className="muted small pad">No songs yet.</div>}
          {projects.map((p) => (
            <button
              key={p.id}
              className={`project-item ${view.kind === 'project' && view.id === p.id ? 'active' : ''}`}
              onClick={() => setView({ kind: 'project', id: p.id })}
              title={p.title}
            >
              <span className={`dot ${p.status}`} />
              <span className="project-title">{p.title}</span>
              {p.artist && <span className="project-artist">{p.artist}</span>}
            </button>
          ))}
        </nav>
        <div className="sidebar-foot muted small">
          {info.device === 'cuda' ? 'GPU acceleration on' : 'Running on CPU (slow)'}
        </div>
      </aside>
      <main className="main">
        {view.kind === 'home' ? (
          <Home
            api={api}
            onCreated={(id) => {
              void refresh()
              setView({ kind: 'project', id })
            }}
          />
        ) : (
          <ProjectView
            key={view.id}
            api={api}
            projectId={view.id}
            onDeleted={() => {
              void refresh()
              setView({ kind: 'home' })
            }}
            onChanged={refresh}
          />
        )}
      </main>
    </div>
  )
}

function BackendScreen({ info }: { info: BackendInfo | null }) {
  const failed = info?.status === 'failed'
  return (
    <div className="splash">
      <div className="splash-card">
        <div className="brand big">
          <span className="brand-mark">♪</span> Tab Scribe
        </div>
        {!failed ? (
          <>
            <div className="spinner" />
            <p className="muted">Starting the transcription engine (loading the GPU, this takes a few seconds)…</p>
          </>
        ) : (
          <>
            <p className="error-text">{info?.error ?? 'The backend failed to start.'}</p>
            <button className="btn primary" onClick={() => window.tabscribe.restartBackend()}>
              Try again
            </button>
            <details className="log">
              <summary>Backend log</summary>
              <pre>{info?.logTail.join('\n')}</pre>
            </details>
          </>
        )}
      </div>
    </div>
  )
}
