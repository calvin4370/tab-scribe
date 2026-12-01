// Mirrors backend/src/tabscribe/arrange/tuning_detect.py
export const GUITAR_TUNINGS: Record<string, number[]> = {
  'E Standard': [40, 45, 50, 55, 59, 64],
  'Eb Standard': [39, 44, 49, 54, 58, 63],
  'Drop D': [38, 45, 50, 55, 59, 64],
  'D Standard': [38, 43, 48, 53, 57, 62],
  'Drop C#': [37, 44, 49, 54, 58, 63],
  'Drop C': [36, 43, 48, 53, 57, 62],
  DADGAD: [38, 45, 50, 55, 57, 62],
  'Open G': [38, 43, 50, 55, 59, 62],
  'Open D': [38, 45, 50, 54, 57, 62],
  '7-string B Standard': [35, 40, 45, 50, 55, 59, 64],
  '7-string Drop A': [33, 40, 45, 50, 55, 59, 64]
}

export const BASS_TUNINGS: Record<string, number[]> = {
  'E Standard': [28, 33, 38, 43],
  'Eb Standard': [27, 32, 37, 42],
  'Drop D': [26, 33, 38, 43],
  'D Standard': [26, 31, 36, 41],
  '5-string B': [23, 28, 33, 38, 43]
}

export const ROLE_LABELS: Record<string, string> = {
  vocals: 'Vocals',
  guitar: 'Guitar',
  lead_guitar: 'Lead guitar',
  rhythm_guitar: 'Rhythm guitar',
  bass: 'Bass',
  drums: 'Drums',
  keys: 'Keys',
  other: 'Other'
}

export const STEM_LABELS: Record<string, string> = {
  vocals: 'Vocals',
  guitar: 'Guitar',
  bass: 'Bass',
  drums: 'Drums',
  piano: 'Keys',
  other: 'Other'
}

const NAMES = ['C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B']

export function noteName(midi: number): string {
  return NAMES[((midi % 12) + 12) % 12] + (Math.floor(midi / 12) - 1)
}

export function keyName(key: [number, string] | undefined): string {
  if (!key) return '—'
  return `${NAMES[key[0]]} ${key[1]}`
}

export function tuningLabel(t: number[]): string {
  return t.map((p) => NAMES[p % 12]).join(' ')
}

export function isFretted(role: string): boolean {
  return ['guitar', 'lead_guitar', 'rhythm_guitar', 'bass'].includes(role)
}

export function fmtTime(sec: number): string {
  if (!isFinite(sec) || sec < 0) sec = 0
  const m = Math.floor(sec / 60)
  const s = Math.floor(sec % 60)
  return `${m}:${s.toString().padStart(2, '0')}`
}
