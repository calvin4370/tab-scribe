// Launches and supervises the Python backend (FastAPI) as a child process.
import { ChildProcess, spawn } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { createWriteStream, existsSync, WriteStream } from 'node:fs'
import { join, resolve } from 'node:path'
import { EventEmitter } from 'node:events'
import treeKill from 'tree-kill'

export type BackendStatus = 'starting' | 'ready' | 'failed' | 'stopped'

export interface BackendInfo {
  status: BackendStatus
  baseUrl: string | null
  token: string
  device: string | null
  error: string | null
  logTail: string[]
}

const READY_TIMEOUT_MS = 180_000

export class Backend extends EventEmitter {
  private proc: ChildProcess | null = null
  private log: WriteStream | null = null
  private tail: string[] = []
  private stopping = false
  info: BackendInfo

  constructor(private repoRoot: string, private logDir: string) {
    super()
    this.info = { status: 'stopped', baseUrl: null, token: '', device: null, error: null, logTail: [] }
  }

  private python(): string {
    const env = process.env.TABSCRIBE_PYTHON
    if (env) return env
    const win = join(this.repoRoot, 'backend', '.venv', 'Scripts', 'python.exe')
    const nix = join(this.repoRoot, 'backend', '.venv', 'bin', 'python')
    return existsSync(win) ? win : nix
  }

  private set(patch: Partial<BackendInfo>): void {
    this.info = { ...this.info, ...patch, logTail: this.tail.slice(-60) }
    this.emit('status', this.info)
  }

  private remember(line: string): void {
    this.tail.push(line)
    if (this.tail.length > 400) this.tail.splice(0, this.tail.length - 400)
    this.log?.write(line + '\n')
  }

  start(): void {
    if (this.proc) return
    this.stopping = false
    const token = randomBytes(24).toString('base64url')
    const py = this.python()
    this.tail = []
    this.set({ status: 'starting', baseUrl: null, token, device: null, error: null })
    if (!existsSync(py)) {
      this.set({
        status: 'failed',
        error: `Python environment not found at ${py}. Run scripts\\setup.ps1 first.`
      })
      return
    }
    this.log = createWriteStream(join(this.logDir, 'backend.log'), { flags: 'w' })
    const proc = spawn(
      py,
      ['-m', 'tabscribe.server', '--port', '0', '--parent-pid', String(process.pid), '--token', token],
      {
        cwd: resolve(this.repoRoot, 'backend'),
        env: { ...process.env, PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8' },
        windowsHide: true
      }
    )
    this.proc = proc
    const timer = setTimeout(() => {
      if (this.info.status === 'starting') {
        this.set({ status: 'failed', error: 'The backend did not start within 3 minutes.' })
        this.kill()
      }
    }, READY_TIMEOUT_MS)

    let buf = ''
    proc.stdout?.setEncoding('utf8')
    proc.stdout?.on('data', (chunk: string) => {
      buf += chunk
      let i: number
      while ((i = buf.indexOf('\n')) >= 0) {
        const line = buf.slice(0, i).trim()
        buf = buf.slice(i + 1)
        if (!line) continue
        this.remember(line)
        if (line.startsWith('{') && line.includes('"ready"')) {
          try {
            const msg = JSON.parse(line)
            clearTimeout(timer)
            this.set({ status: 'ready', baseUrl: `http://127.0.0.1:${msg.port}`, device: msg.device })
          } catch {
            /* not the ready line */
          }
        }
      }
    })
    // stderr must always be drained, or the backend blocks once the pipe fills up
    proc.stderr?.setEncoding('utf8')
    proc.stderr?.on('data', (chunk: string) => {
      for (const line of chunk.split(/\r?\n/)) if (line.trim()) this.remember(line)
    })
    proc.on('exit', (code) => {
      clearTimeout(timer)
      this.proc = null
      this.log?.end()
      this.log = null
      if (this.stopping) {
        this.set({ status: 'stopped' })
      } else {
        this.set({ status: 'failed', error: `The backend stopped unexpectedly (exit code ${code}).` })
      }
    })
  }

  async stop(): Promise<void> {
    this.stopping = true
    const { baseUrl, token } = this.info
    if (baseUrl && this.proc) {
      try {
        await fetch(`${baseUrl}/shutdown`, {
          method: 'POST',
          headers: { 'X-Token': token },
          signal: AbortSignal.timeout(1500)
        })
      } catch {
        /* fall through to kill */
      }
    }
    this.kill()
  }

  private kill(): void {
    const p = this.proc
    if (p?.pid) {
      // only our own backend and its children, and without flashing a console window
      if (process.platform === 'win32') {
        spawn('taskkill', ['/pid', String(p.pid), '/T', '/F'], { windowsHide: true, stdio: 'ignore' })
      } else treeKill(p.pid, 'SIGKILL')
    }
    this.proc = null
  }

  async restart(): Promise<void> {
    await this.stop()
    await new Promise((r) => setTimeout(r, 500))
    this.start()
  }
}
