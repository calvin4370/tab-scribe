// Convert GP5 bytes (from the backend) to the modern Guitar Pro 7/8 format (.gp) with alphaTab.
import * as alphaTab from '@coderline/alphatab'

export function gp5ToGp7(gp5: ArrayBuffer): Uint8Array {
  const settings = new alphaTab.Settings()
  settings.importer.encoding = 'utf-8'
  settings.importer.gp3To5encoding = 'utf-8'
  const score = alphaTab.importer.ScoreLoader.loadScoreFromBytes(new Uint8Array(gp5), settings)
  return new alphaTab.exporter.Gp7Exporter().export(score, settings)
}
