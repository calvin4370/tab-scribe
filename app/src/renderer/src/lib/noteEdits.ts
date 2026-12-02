// Hand-made note edits: what is selected in the tab, and the changes each action makes.
import type { Arranged, NoteEdit, Settings } from './api'
import type { TimeMap } from './timeMap'

/** A place in a guitar or bass tab. `string` is null when an empty beat (rest) is selected. */
export interface Picked {
  trackIndex: number
  tick: number
  string: number | null // 1 = highest
  fret: number | null
  length: number // quarter notes
}

export interface TabInfo {
  id: string
  tuning: number[] // low..high
  capo: number
  transpose: number
}

export const MAX_FRET = 24
export const STEP = 240 // a 16th note in ticks
const EDITABLE = ['guitar', 'lead_guitar', 'rhythm_guitar', 'bass']

export function tabInfo(arranged: Arranged, settings: Settings, trackIndex: number): TabInfo | null {
  const t = arranged.tracks[trackIndex]
  const tuning = t && EDITABLE.includes(t.role) ? arranged.detected.tuning[t.id] : undefined
  if (!t || !tuning) return null
  return { id: t.id, tuning, capo: arranged.detected.capo[t.id] ?? 0, transpose: settings.transpose }
}

/** MIDI pitch before transposing. */
export function pitchOf(info: TabInfo, string: number, fret: number): number {
  return info.tuning[info.tuning.length - string] + info.capo + fret - info.transpose
}

export function fretOn(info: TabInfo, string: number, pitch: number): number | null {
  const open = info.tuning[info.tuning.length - string]
  if (open === undefined) return null
  const f = pitch + info.transpose - open - info.capo
  return f >= 0 && f <= MAX_FRET ? f : null
}

/** Strings (1 = highest) where this pitch can be played. */
export function stringsFor(info: TabInfo, pitch: number): number[] {
  return info.tuning.map((_, i) => i + 1).filter((s) => fretOn(info, s, pitch) !== null)
}

const NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
export function noteName(midi: number): string {
  return `${NAMES[((midi % 12) + 12) % 12]}${Math.floor(midi / 12) - 1}`
}

const at = (map: TimeMap, tick: number) => Math.max(0, map.timeAt(tick))

export function removeEdit(info: TabInfo, map: TimeMap, p: Picked): NoteEdit {
  return { op: 'remove', time: at(map, p.tick), pitch: pitchOf(info, p.string!, p.fret!), string: p.string }
}

export function putEdit(map: TimeMap, tick: number, pitch: number, string: number | null, length: number): NoteEdit {
  return { op: 'put', time: at(map, tick), pitch, string, length: Math.min(16, Math.max(0.0625, length)) }
}

export function withEdits(settings: Settings, edits: Record<string, NoteEdit[]>): Settings {
  const s: Settings = JSON.parse(JSON.stringify(settings))
  s.noteEdits = s.noteEdits ?? {}
  for (const [id, list] of Object.entries(edits)) s.noteEdits[id] = [...(s.noteEdits[id] ?? []), ...list]
  return s
}
