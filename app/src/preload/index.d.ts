export interface BackendInfo {
  status: 'starting' | 'ready' | 'failed' | 'stopped'
  baseUrl: string | null
  token: string
  device: string | null
  error: string | null
  logTail: string[]
}

export interface TabScribeBridge {
  backendInfo(): Promise<BackendInfo>
  restartBackend(): Promise<void>
  onBackendStatus(cb: (info: BackendInfo) => void): () => void
  openAudio(): Promise<string | null>
  saveFile(opts: { defaultName: string; ext: string; label: string }): Promise<string | null>
  chooseFolder(): Promise<string | null>
  reveal(path: string): Promise<void>
  writeFile(path: string, data: Uint8Array): Promise<string>
  pathForFile(file: File): string
}

declare global {
  interface Window {
    tabscribe: TabScribeBridge
  }
}
