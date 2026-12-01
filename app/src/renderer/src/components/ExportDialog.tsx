import { useState } from 'react'
import { Api, ProjectSummary } from '../lib/api'

type Format = 'gp5' | 'midi' | 'stems'

export default function ExportDialog({
  api,
  project,
  onClose
}: {
  api: Api
  project: ProjectSummary
  onClose: () => void
}) {
  const tracks = project.arranged?.tracks ?? []
  const [format, setFormat] = useState<Format>('gp5')
  const [selected, setSelected] = useState<string[]>(
    tracks.filter((t) => project.settings.tracks[t.id]?.export ?? true).map((t) => t.id)
  )
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<string[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  const safeTitle = project.title.replace(/[\\/:*?"<>|]+/g, '').slice(0, 80) || 'song'

  async function go() {
    setError(null)
    let path: string | null
    if (format === 'stems') path = await window.tabscribe.chooseFolder()
    else
      path = await window.tabscribe.saveFile({
        defaultName: `${safeTitle}.${format === 'gp5' ? 'gp5' : 'mid'}`,
        ext: format === 'gp5' ? 'gp5' : 'mid',
        label: format === 'gp5' ? 'Guitar Pro 5' : 'MIDI'
      })
    if (!path) return
    setBusy(true)
    try {
      const r = await api.exportTo(project.id, format, path, format === 'stems' ? undefined : selected)
      setResult(r.written)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h3>Export</h3>
        <div className="segmented full">
          {(['gp5', 'midi', 'stems'] as Format[]).map((f) => (
            <button key={f} className={format === f ? 'on' : ''} onClick={() => setFormat(f)}>
              {f === 'gp5' ? 'Guitar Pro (.gp5)' : f === 'midi' ? 'MIDI' : 'Audio stems'}
            </button>
          ))}
        </div>
        <p className="muted small">
          {format === 'gp5'
            ? 'Opens in Songsterr (upload), MuseScore, Guitar Pro and TuxGuitar.'
            : format === 'midi'
              ? 'One MIDI track per instrument, for DAWs and notation apps.'
              : 'The separated instruments as FLAC files.'}
        </p>
        {format !== 'stems' && (
          <div className="export-tracks">
            {tracks.map((t) => (
              <label key={t.id} className="check">
                <input
                  type="checkbox"
                  checked={selected.includes(t.id)}
                  onChange={(e) =>
                    setSelected((s) => (e.target.checked ? [...s, t.id] : s.filter((x) => x !== t.id)))
                  }
                />{' '}
                {t.name}
              </label>
            ))}
          </div>
        )}
        {error && <div className="error-box">{error}</div>}
        {result && (
          <div className="ok-box">
            Saved {result.length === 1 ? result[0].split(/[\\/]/).pop() : `${result.length} files`}
            <button className="btn small ghost" onClick={() => window.tabscribe.reveal(result[0])}>
              Show in folder
            </button>
          </div>
        )}
        <div className="row gap end">
          <button className="btn ghost" onClick={onClose}>
            Close
          </button>
          <button className="btn primary" disabled={busy || (format !== 'stems' && selected.length === 0)} onClick={go}>
            {busy ? 'Exporting…' : 'Export…'}
          </button>
        </div>
      </div>
    </div>
  )
}
