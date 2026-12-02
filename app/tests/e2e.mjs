// End-to-end test of the desktop app (drives the real Electron window over CDP).
// Runs invisibly and muted. If any window becomes visible the test stops at once.
//   npm run build && npm run test:e2e
// Starts the app on an empty, temporary projects folder, transcribes a generated clip,
// edits the result, plays it, opens the export dialog, and checks that quitting stops the
// backend. Fails on any uncaught error in the renderer.
import { spawn, execFile, execFileSync } from 'node:child_process'
import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'

const APP = resolve(import.meta.dirname, '..')
const REPO = resolve(APP, '..')
const PY = join(REPO, 'backend', '.venv', 'Scripts', 'python.exe')
const PORT = 9400 + Math.floor(Math.random() * 400)
const work = mkdtempSync(join(tmpdir(), 'tabscribe-e2e-'))
const wav = join(work, 'smoke.wav')
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
let step = 'start'
const errors = []

function log(msg) {
  console.log(`[e2e] ${msg}`)
}

execFileSync(PY, ['-m', 'tabscribe.doctor', '--make-wav', wav], { cwd: join(REPO, 'backend'), windowsHide: true })

const electron = join(APP, 'node_modules', 'electron', 'dist', 'electron.exe')
const proc = spawn(electron, ['.', `--remote-debugging-port=${PORT}`,
  '--disable-features=CalculateNativeWinOcclusion', '--disable-backgrounding-occluded-windows',
  '--disable-renderer-backgrounding', '--mute-audio'], {
  cwd: APP,
  env: { ...process.env, TABSCRIBE_PROJECTS: join(work, 'projects'), ELECTRON_ENABLE_LOGGING: '0',
    TABSCRIBE_HIDDEN_TEST_PROFILE: join(work, 'profile') },
  stdio: 'ignore',
  windowsHide: true
})

// Safety check: a process with a visible main window has a non-zero MainWindowHandle.
let sawWindow = false
let checks = 0
const watcher = setInterval(() => {
  execFile('powershell', ['-NoProfile', '-NonInteractive', '-Command',
    `$ids = @(${proc.pid}) + @(Get-CimInstance Win32_Process -Filter "ParentProcessId=${proc.pid}" | ForEach-Object ProcessId); ` +
    `@(Get-Process -Id $ids -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 }).Count`],
  { windowsHide: true }, (err, out) => {
    if (err) return
    checks++
    if (parseInt(out, 10) > 0 && !sawWindow) {
      sawWindow = true
      console.error('[e2e] STOP: a window became visible')
      proc.kill()
    }
  })
}, 3000)

class Page {
  static async connect() {
    for (let i = 0; i < 60; i++) {
      try {
        const targets = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json()
        const t = targets.find((x) => x.type === 'page')
        if (t) {
          const p = new Page(new WebSocket(t.webSocketDebuggerUrl))
          await new Promise((r) => p.ws.addEventListener('open', r, { once: true }))
          return p
        }
      } catch {
        /* not up yet */
      }
      await sleep(500)
    }
    throw new Error('Electron did not expose a debuggable page')
  }

  constructor(ws) {
    this.ws = ws
    this.id = 0
    this.pending = new Map()
    ws.addEventListener('message', (m) => {
      const d = JSON.parse(m.data)
      if (d.id && this.pending.has(d.id)) {
        this.pending.get(d.id)(d)
        this.pending.delete(d.id)
      } else if (d.method === 'Runtime.exceptionThrown') {
        errors.push(d.params.exceptionDetails.exception?.description ?? d.params.exceptionDetails.text)
      } else if (d.method === 'Runtime.consoleAPICalled' && d.params.type === 'error') {
        errors.push(d.params.args.map((a) => a.value ?? a.description).join(' '))
      }
    })
  }

  send(method, params = {}) {
    return new Promise((r) => {
      const i = ++this.id
      this.pending.set(i, r)
      this.ws.send(JSON.stringify({ id: i, method, params }))
    })
  }

  async eval(expr) {
    const r = await this.send('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true })
    if (r.result?.exceptionDetails) throw new Error(`eval failed in step "${step}": ${r.result.exceptionDetails.text}`)
    return r.result?.result?.value
  }

  async waitFor(expr, timeoutMs = 60_000) {
    const t0 = Date.now()
    while (Date.now() - t0 < timeoutMs) {
      if (sawWindow) throw new Error('a window became visible')
      const v = await this.eval(expr)
      if (v) return v
      await sleep(300)
    }
    throw new Error(`timed out in step "${step}" waiting for: ${expr}`)
  }

  click(selectorOrText) {
    return this.eval(`(() => {
      const q = ${JSON.stringify(selectorOrText)}
      const el = document.querySelector(q) ?? [...document.querySelectorAll('button')].find(b => b.textContent.trim() === q)
      if (!el) throw new Error('not found: ' + q)
      el.click(); return true })()`)
  }
}

let page
try {
  page = await Page.connect()
  await page.send('Runtime.enable')
  await page.send('Log.enable')

  step = 'backend ready'
  await page.waitFor(`!!document.querySelector('.home')`, 180_000)
  log('backend ready, home screen shown')

  step = 'create project'
  const created = await page.eval(`(async () => {
    const info = await window.tabscribe.backendInfo()
    const r = await fetch(info.baseUrl + '/projects', { method: 'POST',
      headers: { 'X-Token': info.token, 'Content-Type': 'application/json' },
      body: JSON.stringify({ source: { kind: 'file', path: ${JSON.stringify(wav)} }, preset: 'fast' }) })
    return r.status })()`)
  if (created !== 200) throw new Error(`create project returned ${created}`)
  await page.waitFor(`document.querySelectorAll('.project-item').length === 1`, 10_000)
  await page.click('.project-item')

  step = 'processing'
  await page.waitFor(`!!document.querySelector('.processing') || !!document.querySelector('.workspace')`, 20_000)
  log('processing screen shown')
  await page.waitFor(`!!document.querySelector('.workspace')`, 300_000)
  await page.waitFor(`!!document.querySelector('.score-host svg') && !document.querySelector('.score-overlay')`, 60_000)
  const tracks = await page.eval(`[...document.querySelectorAll('.track-name')].map(e => e.textContent)`)
  log(`tabs rendered, tracks: ${tracks.join(', ')}`)
  if (!tracks.length) throw new Error('no tracks rendered')

  step = 'edit capo'
  const fretted = await page.eval(`(() => { const c = [...document.querySelectorAll('.track-card')].find(c => /Standard|Drop|Custom/.test(c.textContent)); if (!c) return false; c.click(); return true })()`)
  if (fretted) {
    await page.eval(`(() => { const s = [...document.querySelectorAll('.stepper')].find(s => s.textContent.startsWith('Capo')); [...s.querySelectorAll('button')].find(b => b.textContent.trim() === '+').click(); return 1 })()`)
    await page.waitFor(`[...document.querySelectorAll('.track-meta')].some(m => m.textContent.includes('capo 1')) && !document.querySelector('.edit-panel.busy')`, 30_000)
    log('capo edit applied')
    step = 'undo'
    await page.click('↶ Undo')
    await page.waitFor(`![...document.querySelectorAll('.track-meta')].some(m => m.textContent.includes('capo 1')) && !document.querySelector('.edit-panel.busy')`, 30_000)
    log('undo restored the previous tabs')
  }

  step = 'synth playback'
  await page.click('Tab playback')
  await page.waitFor(`!document.querySelector('.play-btn').disabled`, 60_000)
  await page.click('.play-btn')
  await page.waitFor(`document.querySelector('.play-btn').textContent.includes('❚')`, 10_000)
  await sleep(1500)
  const t = await page.eval(`document.querySelector('.time').textContent`)
  await page.click('.play-btn')
  log(`tab playback ran (${t})`)

  step = 'stem playback'
  await page.click('Recording')
  await page.waitFor(`!document.querySelector('.play-btn').disabled`, 60_000)
  await page.click('.play-btn')
  // decoding the stems can delay the first audio frame: wait for the clock to move
  const t2 = await page.waitFor(`(() => { const t = document.querySelector('.time').textContent; return t.startsWith('0:00 ') ? '' : t })()`, 15_000)
  await page.click('.play-btn')
  log(`recording playback ran (${t2})`)

  step = 'export dialog'
  await page.click('Export')
  await page.waitFor(`!!document.querySelector('.modal')`, 5_000)
  const formats = await page.eval(`[...document.querySelectorAll('.modal .segmented button')].map(b => b.textContent)`)
  await page.click('Close')
  log(`export dialog offers: ${formats.join(', ')}`)

  if (errors.length) throw new Error(`renderer errors:\n  ${errors.join('\n  ')}`)
  log('PASS')
} catch (e) {
  console.error(`[e2e] FAIL: ${e.message}`)
  if (page) {
    const state = await page.eval(`JSON.stringify({ overlay: document.querySelector('.score-overlay')?.textContent ?? null, svgs: document.querySelectorAll('.score-host svg').length, hostChildren: document.querySelector('.score-host')?.children.length ?? null, banner: document.querySelector('.banner')?.textContent ?? null })`).catch(() => null)
    console.error(`[e2e] page state: ${state}`)
    const shot = await page.send('Page.captureScreenshot', { format: 'png' })
    if (shot.result?.data) {
      const { writeFileSync } = await import('node:fs')
      writeFileSync(join(APP, 'tests', 'e2e-failure.png'), Buffer.from(shot.result.data, 'base64'))
      console.error('[e2e] screenshot: app/tests/e2e-failure.png')
    }
  }
  if (errors.length) console.error(`[e2e] renderer errors:\n  ${errors.join('\n  ')}`)
  process.exitCode = 1
} finally {
  step = 'shutdown'
  const info = page ? await page.eval(`window.tabscribe.backendInfo()`).catch(() => null) : null
  // quit the way a user would, then make sure
  if (page) page.eval('window.close()').catch(() => null)
  await sleep(4000)
  page?.ws.close()
  clearInterval(watcher)
  if (proc.exitCode === null) proc.kill()
  await sleep(3000)
  log(`visibility checks: ${checks}, visible windows: ${sawWindow ? 'YES' : 'none'}`)
  if (sawWindow || checks === 0) process.exitCode = 1
  if (info?.baseUrl) {
    const alive = await fetch(info.baseUrl + '/health').then(() => true).catch(() => false)
    if (alive) {
      console.error('[e2e] FAIL: backend still running after the app was closed')
      process.exitCode = 1
    } else log('backend stopped with the app')
  }
  try {
    rmSync(work, { recursive: true, force: true, maxRetries: 5, retryDelay: 500 })
  } catch {
    /* leftover temp files are harmless */
  }
}
