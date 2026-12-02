// Typed client for the Python backend.
import type { BackendInfo } from '../../../preload/index.d'

export type Role =
  | 'vocals' | 'guitar' | 'lead_guitar' | 'rhythm_guitar' | 'bass' | 'drums' | 'keys' | 'other'

export interface GridOp {
  op: 'shift_downbeat' | 'double' | 'halve' | 'set_timesig' | 'constant_tempo' | 'nudge'
  fromMeasure?: number | null
  toMeasure?: number | null
  value?: unknown
}

export interface FretPrefs {
  maxFret: number
  position: number | null
  maxSpan: number
  preferOpen: boolean
}

export interface RoleOverride { fromMeasure: number; toMeasure: number; role: Role }

/** One hand-made change to a guitar or bass tab. */
export interface NoteEdit {
  op: 'remove' | 'put'
  time: number // seconds in the song
  pitch: number // MIDI, before transposing
  string?: number | null // 1 = highest; null = let the app choose
  length?: number // quarter notes
}

export interface TrackSettings {
  name?: string | null
  role?: Role | null
  tuning?: number[] | null
  capo?: number | null
  fret?: FretPrefs
  visible?: boolean
  export?: boolean
  deleted?: boolean
  mergedInto?: string | null
  showTab?: boolean
  showStd?: boolean
  gmProgram?: number | null
  roleOverrides?: RoleOverride[]
  guitarCopy?: boolean
  octave?: number | null
}

export interface Settings {
  revision: number
  gridOps: GridOp[]
  transpose: number
  tempoMode: 'auto' | 'constant' | 'follow'
  maxSubdivision: 4 | 8
  tracks: Record<string, TrackSettings>
  noteEdits?: Record<string, NoteEdit[]>
}

export interface TrackInfo {
  id: string
  name: string
  role: Role
  instrument: string
  confidence: number
  tuningName: string | null
  tuningConfidence: number | null
  capo: number
  noteCount: number
  warnings: string[]
  stem: string
}

export interface Arranged {
  revision: number
  seconds: number
  tracks: TrackInfo[]
  detected: {
    tuning: Record<string, number[]>
    capo: Record<string, number>
    key: [number, string]
    keyConfidence: number
    timeSig: [number, number]
  }
  measures: { number: number; startSec: number; startTick: number; timeSig: [number, number]; tempoBpm: number }[]
  grid: { times: number[]; ticks: number[] } | null
  tuningOffsetCents: number
  bpm: number
}

export interface ProjectSummary {
  id: string
  title: string
  artist: string | null
  source: { kind: 'file' | 'youtube'; path?: string | null; url?: string | null }
  preset: 'quality' | 'fast'
  mode: 'tabs' | 'stems'
  createdAt: number
  updatedAt: number
  status: 'new' | 'running' | 'ready' | 'failed'
  error: string | null
  durationSec: number
  settings: Settings
  stages: Record<string, { seconds: number; finishedAt: number }>
  arranged: Arranged | null
  stems: Record<string, string>
  activeJob: string | null
}

export type ProjectListItem = Omit<ProjectSummary, 'settings' | 'stages' | 'arranged' | 'stems' | 'activeJob'>

export interface StageInfo { stage: string; label: string }

export interface JobEvent {
  type: 'progress' | 'job'
  stage?: string
  status: string
  progress?: number
  message?: string
  error?: string
  trace?: string
  jobId: string
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message)
  }
}

export class Api {
  constructor(private info: BackendInfo) {}

  get baseUrl(): string {
    return this.info.baseUrl ?? ''
  }

  get token(): string {
    return this.info.token
  }

  private async req<T>(method: string, path: string, body?: unknown): Promise<T> {
    const r = await fetch(this.baseUrl + path, {
      method,
      headers: { 'X-Token': this.token, ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}) },
      body: body !== undefined ? JSON.stringify(body) : undefined
    })
    if (!r.ok) {
      let msg = r.statusText
      try {
        const j = await r.json()
        msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail)
      } catch {
        /* keep statusText */
      }
      throw new ApiError(r.status, msg)
    }
    return (await r.json()) as T
  }

  stages = (mode: 'tabs' | 'stems' = 'tabs') => this.req<StageInfo[]>('GET', `/stages?mode=${mode}`)
  projects = () => this.req<ProjectListItem[]>('GET', '/projects')
  project = (id: string) => this.req<ProjectSummary>('GET', `/projects/${id}`)
  deleteProject = (id: string) => this.req<{ ok: boolean }>('DELETE', `/projects/${id}`)
  createProject = (source: ProjectSummary['source'], preset: 'quality' | 'fast', mode: 'tabs' | 'stems' = 'tabs') =>
    this.req<{ project: ProjectSummary; jobId: string }>('POST', '/projects', { source, preset, mode })
  makeTabs = (id: string) => this.req<{ jobId: string }>('POST', `/projects/${id}/make-tabs`)
  run = (id: string, fromStage?: string) =>
    this.req<{ jobId: string }>('POST', `/projects/${id}/run`, { fromStage: fromStage ?? null })
  setPreset = (id: string, preset: 'quality' | 'fast') =>
    this.req<{ jobId: string }>('PATCH', `/projects/${id}/preset`, { preset })
  cancelJob = (jobId: string) => this.req<{ ok: boolean }>('POST', `/jobs/${jobId}/cancel`)
  job = (jobId: string) => this.req<{ status: string; events: JobEvent[]; error: string | null }>('GET', `/jobs/${jobId}`)
  putSettings = (id: string, s: Settings) => this.req<ProjectSummary>('PUT', `/projects/${id}/settings`, s)
  exportTo = (id: string, format: 'gp5' | 'midi' | 'stems', path: string, tracks?: string[]) =>
    this.req<{ written: string[] }>('POST', `/projects/${id}/export`, { format, path, tracks: tracks ?? null })

  async previewBytes(id: string, rev: number): Promise<ArrayBuffer> {
    const r = await fetch(`${this.baseUrl}/projects/${id}/preview.gp5?rev=${rev}`, { headers: { 'X-Token': this.token } })
    if (!r.ok) throw new ApiError(r.status, 'preview not available')
    return r.arrayBuffer()
  }

  async scoreGp5(id: string, tracks: string[]): Promise<ArrayBuffer> {
    const r = await fetch(`${this.baseUrl}/projects/${id}/score.gp5`, {
      method: 'POST',
      headers: { 'X-Token': this.token, 'Content-Type': 'application/json' },
      body: JSON.stringify({ tracks })
    })
    if (!r.ok) throw new ApiError(r.status, 'could not build the score')
    return r.arrayBuffer()
  }

  async audioBytes(id: string, stem: string): Promise<ArrayBuffer> {
    const r = await fetch(`${this.baseUrl}/projects/${id}/audio/${stem}`, { headers: { 'X-Token': this.token } })
    if (!r.ok) throw new ApiError(r.status, `audio ${stem} not available`)
    return r.arrayBuffer()
  }

  jobSocket(jobId: string): WebSocket {
    const ws = this.baseUrl.replace(/^http/, 'ws')
    return new WebSocket(`${ws}/ws/jobs/${jobId}?token=${encodeURIComponent(this.token)}`)
  }
}
