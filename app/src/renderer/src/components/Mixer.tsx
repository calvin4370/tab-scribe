import { useEffect, useRef, useState } from 'react'
import { Api } from '../lib/api'
import { AudioEngine } from '../lib/audioEngine'
import { STEM_LABELS } from '../lib/presets'

const ORDER = ['vocals', 'guitar', 'bass', 'drums', 'piano', 'other']
const QUIET_PEAK = 0.004 // about -48 dB: nothing to hear

interface Props {
  api: Api
  projectId: string
  engine: AudioEngine | null
  stemNames: string[]
  time: number
  duration: number
  onSeek: (t: number) => void
  onChange: () => void // a mute, solo or volume changed
  actions?: (stem: string) => React.ReactNode
}

/** One row per separated instrument: mute, solo, volume, waveform and save. */
export default function Mixer(p: Props) {
  const [saved, setSaved] = useState<{ stem: string; path: string } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState<string | null>(null)
  const stems = [...p.stemNames].sort((a, b) => ORDER.indexOf(a) - ORDER.indexOf(b))
  const anySolo = p.engine?.stems.some((s) => s.solo) ?? false

  const save = async (stem: string) => {
    const dir = await window.tabscribe.chooseFolder()
    if (!dir) return
    setSaving(stem)
    setError(null)
    try {
      const r = await p.api.exportTo(p.projectId, 'stems', dir, [stem])
      setSaved({ stem, path: r.written[0] })
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setSaving(null)
    }
  }

  return (
    <div className="mixer">
      <div className="mixer-head">
        <span className="muted small">Click a waveform to jump there. Solo plays only the tracks you pick.</span>
        <button
          className="btn small ghost right"
          onClick={() => {
            p.engine?.stems.forEach((s) => p.engine!.setStem(s.name, { muted: false, solo: false, volume: 1 }))
            p.onChange()
          }}
        >
          Reset mix
        </button>
      </div>
      {stems.map((name) => {
        const st = p.engine?.stems.find((s) => s.name === name)
        const peaks = p.engine?.peaks(name) ?? null
        const quiet = !!peaks && Math.max(...peaks) < QUIET_PEAK
        const audible = !!st && (anySolo ? st.solo : !st.muted)
        const label = STEM_LABELS[name] ?? name
        return (
          <div key={name} className={`mix-row stem-${name} ${audible ? '' : 'off'} ${quiet ? 'quiet' : ''}`}>
            <div className="mix-controls">
              <div className="mix-name">
                <span className={`role-dot role-${name === 'piano' ? 'keys' : name}`} />
                <strong>{label}</strong>
                {quiet && <span className="muted small">not in this song</span>}
              </div>
              <div className="mix-buttons">
                <button
                  className={`icon-btn ${st?.muted ? 'on' : ''}`}
                  title={`Mute ${label}`}
                  disabled={!st}
                  onClick={() => {
                    p.engine!.setStem(name, { muted: !st!.muted })
                    p.onChange()
                  }}
                >
                  M
                </button>
                <button
                  className={`icon-btn ${st?.solo ? 'on solo' : ''}`}
                  title={`Solo ${label}`}
                  disabled={!st}
                  onClick={() => {
                    p.engine!.setStem(name, { solo: !st!.solo })
                    p.onChange()
                  }}
                >
                  S
                </button>
                <input
                  className="vol"
                  type="range"
                  min={0}
                  max={1.5}
                  step={0.01}
                  value={st?.volume ?? 1}
                  disabled={!st}
                  title={`${label} volume: ${Math.round((st?.volume ?? 1) * 100)}%`}
                  aria-label={`${label} volume`}
                  onDoubleClick={() => {
                    p.engine!.setStem(name, { volume: 1 })
                    p.onChange()
                  }}
                  onChange={(e) => {
                    p.engine!.setStem(name, { volume: +e.target.value })
                    p.onChange()
                  }}
                />
                <span className="vol-num muted small">{Math.round((st?.volume ?? 1) * 100)}%</span>
              </div>
              <div className="mix-actions">
                <button className="btn small ghost" disabled={!st || saving === name} onClick={() => void save(name)}>
                  {saving === name ? 'Saving…' : 'Save'}
                </button>
                {p.actions?.(name)}
              </div>
              {saved?.stem === name && (
                <button className="btn small ghost" onClick={() => void window.tabscribe.reveal(saved.path)}>
                  Saved. Show in folder
                </button>
              )}
            </div>
            <Waveform peaks={peaks} time={p.time} duration={p.duration} onSeek={p.onSeek} loading={!st} />
          </div>
        )
      })}
      {error && <div className="error-box">{error}</div>}
    </div>
  )
}

function Waveform({
  peaks,
  time,
  duration,
  onSeek,
  loading
}: {
  peaks: Float32Array | null
  time: number
  duration: number
  onSeek: (t: number) => void
  loading: boolean
}) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [size, setSize] = useState({ w: 0, h: 0 })

  useEffect(() => {
    const el = canvas.current
    if (!el) return
    const ro = new ResizeObserver(() => setSize({ w: el.clientWidth, h: el.clientHeight }))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  useEffect(() => {
    const el = canvas.current
    if (!el || !size.w || !size.h) return
    const dpr = window.devicePixelRatio || 1
    el.width = Math.round(size.w * dpr)
    el.height = Math.round(size.h * dpr)
    const g = el.getContext('2d')
    if (!g) return
    g.scale(dpr, dpr)
    g.clearRect(0, 0, size.w, size.h)
    if (!peaks) return
    g.fillStyle = getComputedStyle(el).color
    const mid = size.h / 2
    const bars = Math.floor(size.w / 3)
    for (let i = 0; i < bars; i++) {
      const a = Math.floor((i / bars) * peaks.length)
      const b = Math.max(a + 1, Math.floor(((i + 1) / bars) * peaks.length))
      let m = 0
      for (let k = a; k < b; k++) m = Math.max(m, peaks[k])
      const h = Math.max(1, Math.min(1, m) * (size.h - 6))
      g.fillRect(i * 3, mid - h / 2, 2, h)
    }
  }, [peaks, size])

  const x = duration > 0 ? Math.min(100, (time / duration) * 100) : 0
  return (
    <div
      className="wave"
      onClick={(e) => {
        const r = e.currentTarget.getBoundingClientRect()
        onSeek(((e.clientX - r.left) / r.width) * duration)
      }}
    >
      <canvas ref={canvas} />
      {loading && <span className="wave-msg muted small">Loading…</span>}
      <div className="playhead" style={{ left: `${x}%` }} />
    </div>
  )
}
