import { contextBridge, ipcRenderer, webUtils } from 'electron'

const api = {
  backendInfo: () => ipcRenderer.invoke('backend:info'),
  restartBackend: () => ipcRenderer.invoke('backend:restart'),
  onBackendStatus: (cb: (info: unknown) => void) => {
    const listener = (_e: unknown, info: unknown) => cb(info)
    ipcRenderer.on('backend:status', listener)
    return () => ipcRenderer.removeListener('backend:status', listener)
  },
  openAudio: (): Promise<string | null> => ipcRenderer.invoke('dialog:openAudio'),
  saveFile: (opts: { defaultName: string; ext: string; label: string }): Promise<string | null> =>
    ipcRenderer.invoke('dialog:saveFile', opts),
  chooseFolder: (): Promise<string | null> => ipcRenderer.invoke('dialog:chooseFolder'),
  reveal: (path: string) => ipcRenderer.invoke('shell:reveal', path),
  writeFile: (path: string, data: Uint8Array): Promise<string> => ipcRenderer.invoke('file:write', path, data),
  pathForFile: (file: File): string => webUtils.getPathForFile(file)
}

contextBridge.exposeInMainWorld('tabscribe', api)
