import { app, BrowserWindow, dialog, ipcMain, net, protocol, shell } from 'electron'
import { writeFile } from 'node:fs/promises'
import { join, normalize, resolve, sep } from 'node:path'
import { pathToFileURL } from 'node:url'
import { Backend } from './backend'

// The app runs from the repository: app/ lives next to backend/.
const repoRoot = resolve(app.getAppPath(), '..')
let backend: Backend
let win: BrowserWindow | null = null

// The built UI is served from app:// rather than file://: Chromium refuses module web
// workers on file:// pages, and alphaTab renders and synthesizes in workers.
protocol.registerSchemesAsPrivileged([
  { scheme: 'app', privileges: { standard: true, secure: true, supportFetchAPI: true, stream: true } }
])

function serveRenderer(): void {
  const root = resolve(__dirname, '../renderer')
  protocol.handle('app', (req) => {
    const rel = decodeURIComponent(new URL(req.url).pathname).replace(/^\/+/, '') || 'index.html'
    const file = normalize(join(root, rel))
    if (file !== root && !file.startsWith(root + sep)) return new Response('forbidden', { status: 403 })
    return net.fetch(pathToFileURL(file).toString())
  })
}

function createWindow(): void {
  win = new BrowserWindow({
    width: 1480,
    height: 940,
    minWidth: 1000,
    minHeight: 640,
    backgroundColor: '#111318',
    title: 'Tab Scribe',
    autoHideMenuBar: true,
    webPreferences: {
      preload: join(__dirname, '../preload/index.js'),
      contextIsolation: true,
      sandbox: true,
      autoplayPolicy: 'no-user-gesture-required'
    }
  })
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith('https://')) shell.openExternal(url)
    return { action: 'deny' }
  })
  if (process.env.ELECTRON_RENDERER_URL) {
    win.loadURL(process.env.ELECTRON_RENDERER_URL)
  } else {
    win.loadURL('app://tabscribe/index.html')
  }
}

if (!app.requestSingleInstanceLock()) {
  app.quit()
} else {
  app.on('second-instance', () => {
    if (win) {
      if (win.isMinimized()) win.restore()
      win.focus()
    }
  })

  app.whenReady().then(() => {
    serveRenderer()
    backend = new Backend(repoRoot, app.getPath('userData'))
    backend.on('status', (info) => win?.webContents.send('backend:status', info))

    ipcMain.handle('backend:info', () => backend.info)
    ipcMain.handle('backend:restart', () => backend.restart())
    ipcMain.handle('dialog:openAudio', async () => {
      const r = await dialog.showOpenDialog(win!, {
        title: 'Choose a song',
        properties: ['openFile'],
        filters: [
          { name: 'Audio', extensions: ['mp3', 'wav', 'flac', 'm4a', 'aac', 'ogg', 'opus', 'webm', 'mp4', 'aiff'] }
        ]
      })
      return r.canceled ? null : r.filePaths[0]
    })
    ipcMain.handle('dialog:saveFile', async (_e, opts: { defaultName: string; ext: string; label: string }) => {
      const r = await dialog.showSaveDialog(win!, {
        defaultPath: join(app.getPath('documents'), opts.defaultName),
        filters: [{ name: opts.label, extensions: [opts.ext] }]
      })
      return r.canceled ? null : r.filePath
    })
    ipcMain.handle('dialog:chooseFolder', async () => {
      const r = await dialog.showOpenDialog(win!, {
        properties: ['openDirectory', 'createDirectory'],
        defaultPath: app.getPath('documents')
      })
      return r.canceled ? null : r.filePaths[0]
    })
    ipcMain.handle('shell:reveal', (_e, path: string) => shell.showItemInFolder(path))
    ipcMain.handle('file:write', async (_e, path: string, data: Uint8Array) => {
      await writeFile(path, data)
      return path
    })

    createWindow()
    backend.start()
  })

  let quitting = false
  app.on('before-quit', (e) => {
    if (quitting || !backend) return
    e.preventDefault()
    quitting = true
    backend.stop().finally(() => app.quit())
  })
  app.on('window-all-closed', () => app.quit())
}
