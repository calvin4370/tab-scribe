import { useEffect, useRef, useState } from 'react'
import { Api, JobEvent, StageInfo } from '../lib/api'

interface StageState {
  status: string
  progress: number
  message: string
}

export default function Processing({
  api,
  jobId,
  title,
  mode = 'tabs',
  onFinished
}: {
  api: Api
  jobId: string
  title: string
  mode?: 'tabs' | 'stems'
  onFinished: (ok: boolean) => void
}) {
  const [stages, setStages] = useState<StageInfo[]>([])
  const [state, setState] = useState<Record<string, StageState>>({})
  const [jobStatus, setJobStatus] = useState('queued')
  const [error, setError] = useState<{ message: string; trace?: string } | null>(null)
  const started = useRef(Date.now())
  const [, tick] = useState(0)

  useEffect(() => {
    void api.stages(mode).then(setStages)
    const t = setInterval(() => tick((x) => x + 1), 1000)
    return () => clearInterval(t)
  }, [api, mode])

  useEffect(() => {
    const ws = api.jobSocket(jobId)
    ws.onmessage = (m) => {
      const ev = JSON.parse(m.data) as JobEvent
      if (ev.type === 'progress' && ev.stage) {
        setState((s) => ({
          ...s,
          [ev.stage!]: {
            status: ev.status,
            progress: ev.progress ?? 0,
            message: ev.status === 'failed' ? '' : ev.message ?? ''
          }
        }))
        if (ev.status === 'failed') setError({ message: ev.message ?? 'failed', trace: ev.trace })
      } else if (ev.type === 'job') {
        setJobStatus(ev.status)
        if (ev.status === 'failed') setError((e) => e ?? { message: ev.error ?? 'failed', trace: ev.trace })
        if (ev.status === 'done') onFinished(true)
        if (ev.status === 'cancelled') onFinished(false)
      }
    }
    return () => ws.close()
  }, [api, jobId, onFinished])

  const done = stages.filter((s) => ['done', 'cached', 'skipped'].includes(state[s.stage]?.status)).length
  const running = stages.find((s) => state[s.stage]?.status === 'running')
  const overall = stages.length
    ? (done + (running ? state[running.stage].progress : 0)) / stages.length
    : 0
  const elapsed = Math.round((Date.now() - started.current) / 1000)

  return (
    <div className="processing">
      <h1 className="ellipsis">{title}</h1>
      <p className="muted">
        {jobStatus === 'failed'
          ? 'Processing failed.'
          : jobStatus === 'queued'
            ? 'Waiting for the GPU…'
            : `Working… ${elapsed}s`}
      </p>
      <div className="progress big">
        <div style={{ width: `${Math.round(overall * 100)}%` }} />
      </div>
      <ol className="stages">
        {stages.map((s) => {
          const st = state[s.stage]
          const status = st?.status ?? 'pending'
          return (
            <li key={s.stage} className={`stage ${status}`}>
              <span className="stage-icon">
                {status === 'done' || status === 'cached' ? '✓' : status === 'failed' ? '✕' : status === 'running' ? '' : '·'}
                {status === 'running' && <span className="spinner tiny" />}
              </span>
              <span className="stage-label">{s.label}</span>
              <span className="stage-msg muted small">
                {status === 'cached' ? 'reused' : st?.message}
              </span>
              {status === 'running' && st.progress > 0 && (
                <span className="progress small inline">
                  <div style={{ width: `${Math.round(st.progress * 100)}%` }} />
                </span>
              )}
            </li>
          )
        })}
      </ol>
      {error && (
        <div className="error-box">
          <strong>{error.message}</strong>
          {error.trace && (
            <details>
              <summary>Details</summary>
              <pre>{error.trace}</pre>
            </details>
          )}
        </div>
      )}
      <div className="row gap">
        {jobStatus === 'running' || jobStatus === 'queued' ? (
          <button className="btn ghost" onClick={() => api.cancelJob(jobId)}>
            Cancel
          </button>
        ) : null}
      </div>
    </div>
  )
}
