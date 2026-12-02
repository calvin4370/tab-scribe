// Plays the separated stems in sync (WebAudio), with per-stem mute/solo/volume.
export interface StemState {
  name: string
  muted: boolean
  solo: boolean
  volume: number
  loaded: boolean
}

export class AudioEngine {
  private ctx = new AudioContext()
  private buffers = new Map<string, AudioBuffer>()
  private gains = new Map<string, GainNode>()
  private sources: AudioBufferSourceNode[] = []
  private startCtxTime = 0
  private startOffset = 0
  private _playing = false
  private master: GainNode
  private peakCache = new Map<string, Float32Array>()
  loop: { from: number; to: number } | null = null
  stems: StemState[] = []
  duration = 0
  onEnded: (() => void) | null = null

  constructor() {
    this.master = this.ctx.createGain()
    this.master.connect(this.ctx.destination)
  }

  get playing(): boolean {
    return this._playing
  }

  async load(name: string, data: ArrayBuffer): Promise<void> {
    const buf = await this.ctx.decodeAudioData(data)
    this.buffers.set(name, buf)
    this.peakCache.set(name, peaksOf(buf))
    const g = this.ctx.createGain()
    g.connect(this.master)
    this.gains.set(name, g)
    this.duration = Math.max(this.duration, buf.duration)
    const existing = this.stems.find((s) => s.name === name)
    if (existing) existing.loaded = true
    else this.stems.push({ name, muted: false, solo: false, volume: 1, loaded: true })
    this.applyGains()
  }

  /** Loudest sample per slice, for drawing the waveform. */
  peaks(name: string): Float32Array | null {
    return this.peakCache.get(name) ?? null
  }

  currentTime(): number {
    if (!this._playing) return this.startOffset
    return this.startOffset + Math.max(0, this.ctx.currentTime - this.startCtxTime)
  }

  /** Jump back to the loop start when playback passes its end. Call this while playing. */
  checkLoop(): void {
    if (this._playing && this.loop && this.currentTime() >= this.loop.to) this.play(this.loop.from)
  }

  play(from?: number): void {
    if (this.ctx.state === 'suspended') void this.ctx.resume()
    this.stopSources()
    const offset = Math.max(0, Math.min(from ?? this.startOffset, this.duration))
    const when = this.ctx.currentTime + 0.05
    for (const [name, buf] of this.buffers) {
      const src = this.ctx.createBufferSource()
      src.buffer = buf
      src.connect(this.gains.get(name)!)
      src.start(when, offset)
      this.sources.push(src)
    }
    const first = this.sources[0]
    if (first) {
      first.onended = () => {
        if (this._playing && this.currentTime() >= this.duration - 0.1) {
          this._playing = false
          this.startOffset = 0
          this.onEnded?.()
        }
      }
    }
    this.startCtxTime = when
    this.startOffset = offset
    this._playing = true
  }

  pause(): void {
    if (!this._playing) return
    this.startOffset = this.currentTime()
    this.stopSources()
    this._playing = false
  }

  seek(t: number): void {
    if (this._playing) this.play(t)
    else this.startOffset = Math.max(0, Math.min(t, this.duration))
  }

  setStem(name: string, patch: Partial<Pick<StemState, 'muted' | 'solo' | 'volume'>>): void {
    const s = this.stems.find((x) => x.name === name)
    if (!s) return
    Object.assign(s, patch)
    this.applyGains()
  }

  setMasterVolume(v: number): void {
    this.master.gain.value = v
  }

  private applyGains(): void {
    const anySolo = this.stems.some((s) => s.solo)
    for (const s of this.stems) {
      const g = this.gains.get(s.name)
      if (!g) continue
      const audible = anySolo ? s.solo : !s.muted
      g.gain.setTargetAtTime(audible ? s.volume : 0, this.ctx.currentTime, 0.01)
    }
  }

  private stopSources(): void {
    for (const s of this.sources) {
      s.onended = null
      try {
        s.stop()
      } catch {
        /* already stopped */
      }
      s.disconnect()
    }
    this.sources = []
  }

  dispose(): void {
    this.stopSources()
    void this.ctx.close()
  }
}

function peaksOf(buf: AudioBuffer, slices = 2000): Float32Array {
  const out = new Float32Array(slices)
  const step = buf.length / slices
  for (let c = 0; c < buf.numberOfChannels; c++) {
    const d = buf.getChannelData(c)
    for (let i = 0; i < slices; i++) {
      const end = Math.min(d.length, Math.floor((i + 1) * step))
      let m = out[i]
      // every 8th sample is plenty for a picture and keeps loading fast
      for (let k = Math.floor(i * step); k < end; k += 8) m = Math.max(m, Math.abs(d[k]))
      out[i] = m
    }
  }
  return out
}
