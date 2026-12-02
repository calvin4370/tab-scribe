import { useState } from 'react'
import { Api } from '../lib/api'

const AUDIO = /\.(mp3|wav|flac|m4a|aac|ogg|opus|webm|mp4|aiff?)$/i
const YT = /^(https?:\/\/)?(www\.|m\.|music\.)?(youtube\.com|youtu\.be)\//i

export default function Home({ api, onCreated }: { api: Api; onCreated: (id: string) => void }) {
  const [url, setUrl] = useState('')
  const [file, setFile] = useState<string | null>(null)
  const [preset, setPreset] = useState<'quality' | 'fast'>('quality')
  const [mode, setMode] = useState<'tabs' | 'stems'>('tabs')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [drag, setDrag] = useState(false)

  const source = file
    ? { kind: 'file' as const, path: file }
    : YT.test(url.trim())
      ? { kind: 'youtube' as const, url: url.trim() }
      : null

  async function start() {
    if (!source) return
    setBusy(true)
    setError(null)
    try {
      const r = await api.createProject(source, preset, mode)
      onCreated(r.project.id)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  function onDrop(e: React.DragEvent) {
    e.preventDefault()
    setDrag(false)
    const f = e.dataTransfer.files[0]
    if (!f) return
    const path = window.tabscribe.pathForFile(f)
    if (!AUDIO.test(path)) {
      setError('That does not look like an audio file.')
      return
    }
    setFile(path)
    setUrl('')
    setError(null)
  }

  return (
    <div className="home">
      <h1>New song</h1>
      <p className="muted lead">
        Drop a song or paste a YouTube link. Tab Scribe separates the instruments, identifies them and
        writes a multi-track Guitar Pro file you can open in Songsterr or MuseScore.
      </p>

      <div
        className={`dropzone ${drag ? 'drag' : ''} ${file ? 'has-file' : ''}`}
        onDragOver={(e) => {
          e.preventDefault()
          setDrag(true)
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={onDrop}
        onClick={async () => {
          const p = await window.tabscribe.openAudio()
          if (p) {
            setFile(p)
            setUrl('')
            setError(null)
          }
        }}
      >
        {file ? (
          <>
            <div className="dz-icon">🎵</div>
            <div className="dz-file">{file.split(/[\\/]/).pop()}</div>
            <button
              className="btn ghost small"
              onClick={(e) => {
                e.stopPropagation()
                setFile(null)
              }}
            >
              Remove
            </button>
          </>
        ) : (
          <>
            <div className="dz-icon">⬇</div>
            <div>
              <strong>Drop an audio file here</strong> or click to browse
            </div>
            <div className="muted small">mp3, wav, flac, m4a, ogg…</div>
          </>
        )}
      </div>

      <div className="or">or</div>

      <input
        className="input big"
        placeholder="https://www.youtube.com/watch?v=…"
        value={url}
        disabled={!!file}
        onChange={(e) => {
          setUrl(e.target.value)
          setError(null)
        }}
        onKeyDown={(e) => e.key === 'Enter' && start()}
      />
      {url && !YT.test(url.trim()) && <div className="hint">Paste a youtube.com or youtu.be link.</div>}

      <div className="preset-row">
        <div className="segmented">
          <button className={mode === 'tabs' ? 'on' : ''} onClick={() => setMode('tabs')}>
            Tabs + tracks
          </button>
          <button className={mode === 'stems' ? 'on' : ''} onClick={() => setMode('stems')}>
            Only separate tracks
          </button>
        </div>
        <span className="muted small">
          {mode === 'tabs' ? 'Separates the instruments and writes tabs.' : 'Faster. You can make the tabs later.'}
        </span>
      </div>

      <div className="preset-row">
        <div className="segmented">
          <button className={preset === 'quality' ? 'on' : ''} onClick={() => setPreset('quality')}>
            Quality
          </button>
          <button className={preset === 'fast' ? 'on' : ''} onClick={() => setPreset('fast')}>
            Fast
          </button>
        </div>
        <span className="muted small">
          {preset === 'quality'
            ? 'Best separation (RoFormer).'
            : 'Quicker separation (Demucs), more instrument bleed.'}
        </span>
      </div>

      {error && <div className="error-box">{error}</div>}

      <button className="btn primary big" disabled={!source || busy} onClick={start}>
        {busy ? 'Starting…' : mode === 'tabs' ? 'Transcribe' : 'Separate'}
      </button>
      <p className="muted small fine">
        Only process music you have the right to use. Downloads from YouTube are for personal practice.
      </p>
    </div>
  )
}
