import { useEffect, useRef, useState } from 'react'
import { Arranged, NoteEdit, Settings } from '../lib/api'
import { TimeMap } from '../lib/timeMap'
import {
  MAX_FRET, Picked, STEP, fretOn, noteName, pitchOf, putEdit, removeEdit, stringsFor, tabInfo, withEdits
} from '../lib/noteEdits'

/** Bar under the tab: change, add, move or delete the selected note. */
export default function NoteEditor({
  arranged,
  settings,
  timeMap,
  picked,
  busy,
  listening,
  onPick,
  onChange,
  onListen
}: {
  arranged: Arranged
  settings: Settings
  timeMap: TimeMap
  picked: Picked | null
  busy: boolean
  listening: boolean
  onPick: (p: Picked | null) => void
  onChange: (s: Settings) => Promise<boolean>
  onListen: () => void
}) {
  const [addString, setAddString] = useState(1)
  const [addFret, setAddFret] = useState('0')
  const [later, setLater] = useState(0)
  const typed = useRef({ text: '', timer: 0 })
  const info = picked ? tabInfo(arranged, settings, picked.trackIndex) : null
  const note = info && picked && picked.string !== null && picked.fret !== null ? picked : null
  const pitch = info && note ? pitchOf(info, note.string!, note.fret!) : null
  const track = picked ? arranged.tracks[picked.trackIndex] : null
  const other = track
    ? arranged.tracks.find((t) => t.id !== track.id && t.stem === track.stem && ['lead_guitar', 'rhythm_guitar'].includes(t.role) && !t.id.includes('@'))
    : undefined
  const canMove = !!other && !!track && ['lead_guitar', 'rhythm_guitar'].includes(track.role) && !track.id.includes('@')
  const count = track ? (settings.noteEdits?.[track.id]?.length ?? 0) : 0

  useEffect(() => setLater(0), [picked?.tick, picked?.trackIndex])
  useEffect(() => {
    if (info && addString > info.tuning.length) setAddString(1)
  }, [info, addString])

  const send = async (edits: Record<string, NoteEdit[]>, next: Picked | null) => {
    if (busy) return
    if (await onChange(withEdits(settings, edits))) onPick(next)
  }
  const place = (string: number, fret: number) => {
    if (!info || !note || fret < 0 || fret > MAX_FRET) return
    const put = putEdit(timeMap, note.tick, pitchOf(info, string, fret), string, note.length)
    void send({ [info.id]: [removeEdit(info, timeMap, note), put] }, { ...note, string, fret })
  }
  const setFret = (f: number) => note && place(note.string!, f)
  const shiftString = (dir: 1 | -1) => {
    if (!info || !note || pitch === null) return
    const options = stringsFor(info, pitch)
    const s = note.string! + dir
    if (options.includes(s)) place(s, fretOn(info, s, pitch)!)
  }
  const shiftTime = (dir: 1 | -1) => {
    if (!info || !note || pitch === null) return
    const tick = note.tick + dir * STEP
    if (tick < 0) return
    void send(
      { [info.id]: [removeEdit(info, timeMap, note), putEdit(timeMap, tick, pitch, note.string, note.length)] },
      { ...note, tick }
    )
  }
  const remove = () => info && note && void send({ [info.id]: [removeEdit(info, timeMap, note)] }, { ...note, string: null, fret: null })
  const toOther = () => {
    if (!info || !note || pitch === null || !other) return
    void send(
      { [info.id]: [removeEdit(info, timeMap, note)], [other.id]: [putEdit(timeMap, note.tick, pitch, null, note.length)] },
      null
    )
  }
  const add = () => {
    const fret = parseInt(addFret, 10)
    if (!info || !picked || !(fret >= 0 && fret <= MAX_FRET)) return
    const tick = picked.tick + later * STEP
    void send(
      { [info.id]: [putEdit(timeMap, tick, pitchOf(info, addString, fret), addString, 0.5)] },
      { ...picked, tick, string: addString, fret, length: 0.5 }
    )
  }

  // keys: numbers = fret, arrows = string or time, +/- = one fret, Delete, Escape
  const keys = useRef<(e: KeyboardEvent) => void>(() => {})
  keys.current = (e) => {
    const tag = (e.target as HTMLElement).tagName
    if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA' || e.ctrlKey || e.metaKey || e.altKey) return
    if (e.key === 'Escape') return onPick(null)
    if (!note) return
    if (/^\d$/.test(e.key)) {
      window.clearTimeout(typed.current.timer)
      typed.current.text = (typed.current.text + e.key).slice(-2)
      typed.current.timer = window.setTimeout(() => {
        const f = parseInt(typed.current.text, 10)
        typed.current.text = ''
        setFretRef.current(f)
      }, 450)
    } else if (e.key === 'Delete' || e.key === 'Backspace') remove()
    else if (e.key === 'ArrowUp') shiftString(-1)
    else if (e.key === 'ArrowDown') shiftString(1)
    else if (e.key === 'ArrowLeft') shiftTime(-1)
    else if (e.key === 'ArrowRight') shiftTime(1)
    else if (e.key === '+' || e.key === '=') setFret(note.fret! + 1)
    else if (e.key === '-') setFret(note.fret! - 1)
    else return
    e.preventDefault()
  }
  const setFretRef = useRef<(f: number) => void>(() => {})
  setFretRef.current = (f) => void setFret(f)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => keys.current(e)
    window.addEventListener('keydown', onKey)
    const t = typed.current
    return () => {
      window.removeEventListener('keydown', onKey)
      window.clearTimeout(t.timer)
    }
  }, [])
  useEffect(() => {
    // a fret typed for one note must not land on the next one
    window.clearTimeout(typed.current.timer)
    typed.current.text = ''
  }, [picked])

  if (!picked || !info)
    return (
      <div className="note-editor">
        <span className="muted">
          {picked ? 'Only guitar and bass tabs can be edited.' : 'Click a note in a guitar or bass tab to change it. Click a rest to add a note there.'}
        </span>
      </div>
    )
  const strings = info.tuning.map((open, i) => ({ s: info.tuning.length - i, open }))
  return (
    <div className={`note-editor ${busy ? 'busy' : ''}`}>
      <div className="ne-group">
        <b className="ne-title">{track?.name}</b>
        {note ? (
          <span className="ne-note">
            {noteName(pitch! + info.transpose)} · string {note.string} · fret {note.fret}
          </span>
        ) : (
          <span className="muted">empty spot</span>
        )}
      </div>
      {note && (
        <div className="ne-group">
          <span className="muted">Fret</span>
          <button className="icon-btn" title="One fret lower (-)" disabled={busy || note.fret === 0} onClick={() => setFret(note.fret! - 1)}>−</button>
          <button className="icon-btn" title="One fret higher (+)" disabled={busy || note.fret === MAX_FRET} onClick={() => setFret(note.fret! + 1)}>+</button>
          <span className="muted">Same note on</span>
          <select
            value={note.string!}
            disabled={busy}
            onChange={(e) => place(+e.target.value, fretOn(info, +e.target.value, pitch!)!)}
          >
            {stringsFor(info, pitch!).map((s) => (
              <option key={s} value={s}>
                string {s}, fret {fretOn(info, s, pitch!)}
              </option>
            ))}
          </select>
          <button className="btn small ghost" title="A 16th note earlier (←)" disabled={busy || note.tick < STEP} onClick={() => shiftTime(-1)}>◀ Earlier</button>
          <button className="btn small ghost" title="A 16th note later (→)" disabled={busy} onClick={() => shiftTime(1)}>Later ▶</button>
          {canMove && (
            <button className="btn small ghost" disabled={busy} onClick={toOther} title={`Move this note to ${other!.name}`}>
              To {other!.name}
            </button>
          )}
          <button className="btn small ghost danger" disabled={busy} onClick={remove} title="Delete">Delete</button>
        </div>
      )}
      <div className="ne-group">
        <span className="muted">Add note</span>
        <select value={addString} disabled={busy} onChange={(e) => setAddString(+e.target.value)} aria-label="String">
          {strings.slice().reverse().map(({ s, open }) => (
            <option key={s} value={s}>
              string {s} ({noteName(open + info.capo)})
            </option>
          ))}
        </select>
        <input type="number" min={0} max={MAX_FRET} value={addFret} aria-label="Fret" disabled={busy} onChange={(e) => setAddFret(e.target.value)} />
        <select value={later} disabled={busy} onChange={(e) => setLater(+e.target.value)} aria-label="When">
          <option value={0}>here</option>
          {[1, 2, 3, 4, 6, 8, 12].map((n) => (
            <option key={n} value={n}>
              {n === 4 ? '1 beat' : n === 8 ? '2 beats' : n === 12 ? '3 beats' : `${n}/16`} later
            </option>
          ))}
        </select>
        <button className="btn small" disabled={busy} onClick={add}>Add</button>
      </div>
      <div className="ne-group">
        <button className={`btn small ${listening ? 'primary' : 'ghost'}`} onClick={onListen} title="Repeat this bar with only this instrument">
          {listening ? 'Stop' : 'Hear this bar'}
        </button>
        {count > 0 && (
          <button
            className="btn small ghost"
            disabled={busy}
            title="Throw away every note edit in this tab (Undo brings them back)"
            onClick={() => {
              const s: Settings = JSON.parse(JSON.stringify(settings))
              if (s.noteEdits) delete s.noteEdits[info.id]
              void onChange(s)
              onPick(null)
            }}
          >
            Reset this tab
          </button>
        )}
        <span className="muted small">Keys: 0–24 fret · ↑↓ string · ←→ time · Del</span>
      </div>
    </div>
  )
}
