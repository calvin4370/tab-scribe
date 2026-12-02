import { useEffect, useState } from 'react'
import { Arranged, GridOp, Role, Settings, TrackInfo, TrackSettings } from '../lib/api'
import { BASS_TUNINGS, GUITAR_TUNINGS, ROLE_LABELS, isFretted, keyName, tuningLabel } from '../lib/presets'

interface Props {
  settings: Settings
  arranged: Arranged
  track: TrackInfo | null
  busy: boolean
  onChange: (s: Settings) => void
  currentMeasure: number
}

const clone = (s: Settings): Settings => JSON.parse(JSON.stringify(s))

export default function EditPanel({ settings, arranged, track, busy, onChange, currentMeasure }: Props) {
  const [tab, setTab] = useState<'song' | 'track'>(track ? 'track' : 'song')
  useEffect(() => {
    if (track) setTab('track')
  }, [track?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className={`edit-panel ${busy ? 'busy' : ''}`}>
      <div className="segmented full">
        <button className={tab === 'song' ? 'on' : ''} onClick={() => setTab('song')}>
          Song
        </button>
        <button className={tab === 'track' ? 'on' : ''} onClick={() => setTab('track')} disabled={!track}>
          {track ? track.name : 'Track'}
        </button>
      </div>
      {tab === 'song' ? (
        <SongEdits settings={settings} arranged={arranged} onChange={onChange} currentMeasure={currentMeasure} />
      ) : track ? (
        <TrackEdits settings={settings} arranged={arranged} track={track} onChange={onChange} />
      ) : null}
      {busy && <div className="busy-note muted small">Updating tabs…</div>}
    </div>
  )
}

function SongEdits({
  settings,
  arranged,
  onChange,
  currentMeasure
}: {
  settings: Settings
  arranged: Arranged
  onChange: (s: Settings) => void
  currentMeasure: number
}) {
  const [from, setFrom] = useState(1)
  const [to, setTo] = useState(arranged.measures.length)
  const [num, setNum] = useState(4)
  useEffect(() => setTo(arranged.measures.length), [arranged.measures.length])

  const addOp = (op: GridOp) => {
    const s = clone(settings)
    s.gridOps.push(op)
    onChange(s)
  }
  const tempos = Array.from(new Set(arranged.measures.map((m) => m.tempoBpm)))
  const ops = settings.gridOps

  return (
    <div className="edit-body">
      <section>
        <h4>Tempo & beats</h4>
        <div className="kv">
          <span>Detected</span>
          <span>
            {Math.round(arranged.bpm)} BPM{tempos.length > 1 ? ` (${tempos.length} tempo sections)` : ''}
          </span>
        </div>
        <div className="btn-row">
          <button className="btn small" onClick={() => addOp({ op: 'double' })} title="Twice as many beats (the tempo was detected too slow)">
            Tempo ×2
          </button>
          <button className="btn small" onClick={() => addOp({ op: 'halve' })} title="Half as many beats (the tempo was detected too fast)">
            Tempo ÷2
          </button>
        </div>
        <div className="btn-row">
          <button className="btn small" onClick={() => addOp({ op: 'shift_downbeat', value: -1 })} title="Bar lines one beat earlier">
            ◀ Bar lines
          </button>
          <button className="btn small" onClick={() => addOp({ op: 'shift_downbeat', value: 1 })} title="Bar lines one beat later">
            Bar lines ▶
          </button>
        </div>
        <div className="btn-row">
          <button className="btn small" onClick={() => addOp({ op: 'nudge', value: -15 })}>
            Nudge −15 ms
          </button>
          <button className="btn small" onClick={() => addOp({ op: 'nudge', value: 15 })}>
            Nudge +15 ms
          </button>
        </div>
        <label className="field">
          <span>Tempo in file</span>
          <select
            value={settings.tempoMode}
            onChange={(e) => onChange({ ...clone(settings), tempoMode: e.target.value as Settings['tempoMode'] })}
          >
            <option value="auto">Sections (recommended)</option>
            <option value="constant">One constant tempo</option>
            <option value="follow">Follow every bar</option>
          </select>
        </label>
        <button className="btn small ghost" onClick={() => addOp({ op: 'constant_tempo' })}>
          Straighten beat grid
        </button>
        {ops.length > 0 && (
          <div className="ops">
            {ops.map((o, i) => (
              <span key={i} className="chip">
                {opLabel(o)}
                <button
                  onClick={() => {
                    const s = clone(settings)
                    s.gridOps.splice(i, 1)
                    onChange(s)
                  }}
                >
                  ×
                </button>
              </span>
            ))}
          </div>
        )}
      </section>

      <section>
        <h4>Time signature</h4>
        <div className="inline-fields">
          <label>
            bars
            <input type="number" min={1} value={from} onChange={(e) => setFrom(+e.target.value)} />
          </label>
          <label>
            to
            <input type="number" min={from} value={to} onChange={(e) => setTo(+e.target.value)} />
          </label>
          <label>
            beats
            <input type="number" min={1} max={12} value={num} onChange={(e) => setNum(+e.target.value)} />
          </label>
        </div>
        <div className="btn-row">
          <button className="btn small" onClick={() => addOp({ op: 'set_timesig', fromMeasure: from, toMeasure: to, value: [num, 4] })}>
            Apply {num}/4
          </button>
          <button className="btn small ghost" onClick={() => setFrom(currentMeasure)}>
            From bar {currentMeasure}
          </button>
        </div>
      </section>

      <section>
        <h4>Key & pitch</h4>
        <div className="kv">
          <span>Detected key</span>
          <span>{keyName(arranged.detected.key)}</span>
        </div>
        {Math.abs(arranged.tuningOffsetCents) > 15 && (
          <div className="kv">
            <span>Recording tuning</span>
            <span>{arranged.tuningOffsetCents > 0 ? '+' : ''}{Math.round(arranged.tuningOffsetCents)} cents (corrected)</span>
          </div>
        )}
        <div className="stepper">
          <span>Transpose</span>
          <button className="btn small" onClick={() => onChange({ ...clone(settings), transpose: settings.transpose - 1 })}>
            −
          </button>
          <span className="value">{settings.transpose > 0 ? `+${settings.transpose}` : settings.transpose}</span>
          <button className="btn small" onClick={() => onChange({ ...clone(settings), transpose: settings.transpose + 1 })}>
            +
          </button>
        </div>
        <label className="field">
          <span>Shortest note</span>
          <select
            value={settings.maxSubdivision}
            onChange={(e) => onChange({ ...clone(settings), maxSubdivision: +e.target.value as 4 | 8 })}
          >
            <option value={4}>16th notes</option>
            <option value={8}>32nd notes</option>
          </select>
        </label>
      </section>
    </div>
  )
}

function opLabel(o: GridOp): string {
  switch (o.op) {
    case 'double':
      return 'tempo ×2'
    case 'halve':
      return 'tempo ÷2'
    case 'shift_downbeat':
      return `bar lines ${Number(o.value) > 0 ? '+' : ''}${o.value}`
    case 'nudge':
      return `nudge ${o.value} ms`
    case 'constant_tempo':
      return 'straight grid'
    case 'set_timesig':
      return `${(o.value as number[])[0]}/4 bars ${o.fromMeasure}–${o.toMeasure}`
  }
}

function TrackEdits({
  settings,
  arranged,
  track,
  onChange
}: {
  settings: Settings
  arranged: Arranged
  track: TrackInfo
  onChange: (s: Settings) => void
}) {
  const ts: TrackSettings = settings.tracks[track.id] ?? {}
  const fret = ts.fret ?? { maxFret: 22, position: null, maxSpan: 4, preferOpen: true }
  const set = (patch: TrackSettings) => {
    const s = clone(settings)
    s.tracks[track.id] = { ...(s.tracks[track.id] ?? {}), ...patch }
    onChange(s)
  }
  const [name, setName] = useState(track.name)
  const [ovFrom, setOvFrom] = useState(1)
  const [ovTo, setOvTo] = useState(8)
  useEffect(() => setName(track.name), [track.name])

  const fretted = isFretted(track.role)
  const isBass = track.role === 'bass'
  const presets = isBass ? BASS_TUNINGS : GUITAR_TUNINGS
  const tuning = ts.tuning ?? arranged.detected.tuning[track.id]
  const presetName = Object.entries(presets).find(([, v]) => tuning && v.join() === tuning.join())?.[0] ?? 'custom'
  const baseId = track.id.split(':')[0]
  const isSplitGuitar = track.id.includes(':')
  const isCopy = track.id.endsWith('@guitar')
  const canCopy = ['vocals', 'keys', 'other', 'bass'].includes(track.role) && !isCopy
  const others = arranged.tracks.filter((t) => t.id !== track.id)

  return (
    <div className="edit-body">
      <section>
        <h4>Track</h4>
        <label className="field">
          <span>Name</span>
          <input
            className="input"
            value={name}
            onChange={(e) => setName(e.target.value)}
            onBlur={() => name !== track.name && set({ name })}
            onKeyDown={(e) => e.key === 'Enter' && (e.target as HTMLInputElement).blur()}
          />
        </label>
        {!isSplitGuitar && !isCopy && (
          <label className="field">
            <span>Instrument role</span>
            <select value={ts.role ?? track.role} onChange={(e) => set({ role: e.target.value as Role })}>
              {Object.entries(ROLE_LABELS)
                .filter(([k]) => k !== 'lead_guitar' && k !== 'rhythm_guitar')
                .map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
            </select>
          </label>
        )}
        <div className="row gap wrap">
          <label className="check">
            <input type="checkbox" checked={ts.showTab ?? true} onChange={(e) => set({ showTab: e.target.checked })} /> Tablature
          </label>
          <label className="check">
            <input type="checkbox" checked={ts.showStd ?? true} onChange={(e) => set({ showStd: e.target.checked })} /> Standard notation
          </label>
        </div>
      </section>

      {canCopy && (
        <section>
          <h4>Play it on guitar</h4>
          <p className="muted small">Adds these notes as an extra guitar tab. This track stays as it is.</p>
          <button
            className="btn small"
            onClick={() => {
              const s = clone(settings)
              s.tracks[track.id] = { ...(s.tracks[track.id] ?? {}), guitarCopy: !ts.guitarCopy }
              delete s.tracks[track.id + '@guitar']
              onChange(s)
            }}
          >
            {ts.guitarCopy ? 'Remove guitar tab' : 'Make guitar tab'}
          </button>
        </section>
      )}

      {isCopy && (
        <section>
          <h4>Octave</h4>
          <div className="stepper">
            <span>Move by</span>
            <button className="btn small" disabled={(ts.octave ?? 0) <= -3} onClick={() => set({ octave: (ts.octave ?? 0) - 1 })}>
              −
            </button>
            <span className="value">{ts.octave == null ? 'auto' : ts.octave > 0 ? `+${ts.octave}` : ts.octave}</span>
            <button className="btn small" disabled={(ts.octave ?? 0) >= 3} onClick={() => set({ octave: (ts.octave ?? 0) + 1 })}>
              +
            </button>
            {ts.octave != null && (
              <button className="btn small ghost" onClick={() => set({ octave: null })}>
                auto
              </button>
            )}
          </div>
        </section>
      )}

      {fretted && (
        <section>
          <h4>Tuning & frets</h4>
          <label className="field">
            <span>Tuning</span>
            <select
              value={presetName}
              onChange={(e) => {
                const v = e.target.value
                if (v === 'auto') set({ tuning: null })
                else if (presets[v]) set({ tuning: presets[v] })
              }}
            >
              <option value="auto">Auto-detect ({track.tuningName})</option>
              {Object.keys(presets).map((k) => (
                <option key={k} value={k}>
                  {k}
                </option>
              ))}
              {presetName === 'custom' && <option value="custom">Custom ({tuning ? tuningLabel(tuning) : ''})</option>}
            </select>
          </label>
          <div className="stepper">
            <span>Capo</span>
            <button className="btn small" disabled={(ts.capo ?? track.capo) <= 0} onClick={() => set({ capo: Math.max(0, (ts.capo ?? track.capo) - 1) })}>
              −
            </button>
            <span className="value">{ts.capo ?? track.capo}</span>
            <button className="btn small" onClick={() => set({ capo: Math.min(12, (ts.capo ?? track.capo) + 1) })}>
              +
            </button>
            {ts.capo != null && (
              <button className="btn small ghost" onClick={() => set({ capo: null })}>
                auto
              </button>
            )}
          </div>
          <label className="field">
            <span>Preferred position</span>
            <select
              value={fret.position ?? ''}
              onChange={(e) => set({ fret: { ...fret, position: e.target.value === '' ? null : +e.target.value } })}
            >
              <option value="">Anywhere (easiest)</option>
              {[1, 3, 5, 7, 9, 12, 15].map((p) => (
                <option key={p} value={p}>
                  Around fret {p}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Highest fret</span>
            <input
              type="number"
              min={5}
              max={24}
              value={fret.maxFret}
              onChange={(e) => set({ fret: { ...fret, maxFret: Math.max(5, Math.min(24, +e.target.value)) } })}
            />
          </label>
          <label className="check">
            <input type="checkbox" checked={fret.preferOpen} onChange={(e) => set({ fret: { ...fret, preferOpen: e.target.checked } })} /> Prefer open strings
          </label>
        </section>
      )}

      {!isCopy && (track.role === 'lead_guitar' || track.role === 'rhythm_guitar' || track.role === 'guitar') && (
        <section>
          <h4>Lead / rhythm</h4>
          {isSplitGuitar ? (
            <>
              <p className="muted small">
                Move bars to the {track.role === 'lead_guitar' ? 'rhythm' : 'lead'} track, or merge both guitars into one.
              </p>
              <div className="inline-fields">
                <label>
                  bars
                  <input type="number" min={1} value={ovFrom} onChange={(e) => setOvFrom(+e.target.value)} />
                </label>
                <label>
                  to
                  <input type="number" min={ovFrom} value={ovTo} onChange={(e) => setOvTo(+e.target.value)} />
                </label>
              </div>
              <div className="btn-row">
                <button
                  className="btn small"
                  onClick={() =>
                    set({
                      roleOverrides: [
                        ...(ts.roleOverrides ?? []),
                        { fromMeasure: ovFrom, toMeasure: ovTo, role: track.role === 'lead_guitar' ? 'rhythm_guitar' : 'lead_guitar' }
                      ]
                    })
                  }
                >
                  Move to {track.role === 'lead_guitar' ? 'rhythm' : 'lead'}
                </button>
                <button
                  className="btn small ghost"
                  onClick={() => {
                    const s = clone(settings)
                    s.tracks[baseId] = { ...(s.tracks[baseId] ?? {}), role: 'guitar' }
                    onChange(s)
                  }}
                >
                  Merge guitars
                </button>
              </div>
            </>
          ) : (
            <button
              className="btn small"
              onClick={() => {
                const s = clone(settings)
                s.tracks[baseId] = { ...(s.tracks[baseId] ?? {}), role: null }
                onChange(s)
              }}
            >
              Try lead / rhythm split
            </button>
          )}
        </section>
      )}

      <section>
        <h4>Remove</h4>
        {others.length > 0 && (
          <label className="field">
            <span>Merge into</span>
            <select value="" onChange={(e) => e.target.value && set({ mergedInto: e.target.value })}>
              <option value="">Choose a track…</option>
              {others.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name}
                </option>
              ))}
            </select>
          </label>
        )}
        <button
          className="btn small danger"
          onClick={() => {
            if (!isCopy) return set({ deleted: true })
            const s = clone(settings)
            const source = track.id.replace('@guitar', '')
            s.tracks[source] = { ...(s.tracks[source] ?? {}), guitarCopy: false }
            delete s.tracks[track.id]
            onChange(s)
          }}
        >
          Delete track
        </button>
      </section>
    </div>
  )
}
