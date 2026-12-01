import { useState } from 'react'
import { Api, ProjectSummary } from '../lib/api'
import { gp5ToGp7 } from '../lib/gp7'

type Format = 'gp' | 'gp5' | 'midi' | 'stems'

const EXT: Record<Format, { ext: string; label: string }> = {
  gp: { ext: 'gp', label: 'Guitar Pro 7/8' },
  gp5: { ext: 'gp5', label: 'Guitar Pro 5' },
  midi: { ext: 'mid', label: 'MIDI' },
  stems: { ext: '', label: 'Folder' }
}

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
  const [format, setFormat] = useState<Format>('gp')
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
        defaultName: `${safeTitle}.${EXT[format].ext}`,
        ext: EXT[format].ext,
        label: EXT[format].label
      })
    if (!path) return
    setBusy(true)
    try {
      if (format === 'gp') {
        const gp = gp5ToGp7(await api.scoreGp5(project.id, selected))
        setResult([await window.tabscribe.writeFile(path, gp)])
      } else {
        const r = await api.exportTo(project.id, format, path, format === 'stems' ? undefined : selected)
        setResult(r.written)
      }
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
          {(['gp', 'gp5', 'midi', 'stems'] as Format[]).map((f) => (
            <button key={f} className={format === f ? 'on' : ''} onClick={() => setFormat(f)}>
              {f === 'gp' ? '.gp' : f === 'gp5' ? '.gp5' : f === 'midi' ? 'MIDI' : 'Stems'}
            </button>
          ))}
        </div>
        <p className="muted small">
          {format === 'gp'
            ? 'Modern Guitar Pro 7/8 format. Opens in Songsterr, MuseScore and Guitar Pro 7+.'
            : format === 'gp5'
            ? 'Classic Guitar Pro 5. Opens everywhere: Songsterr, MuseScore, Guitar Pro 5+ and TuxGuitar.'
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
