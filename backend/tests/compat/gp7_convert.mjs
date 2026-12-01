// Usage: node gp7_convert.mjs in.gp5 out.gp  (same conversion the app performs on export)
import { readFileSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'

const require = createRequire(process.env.ALPHATAB_RESOLVE_FROM ?? import.meta.url)
const alphaTab = require('@coderline/alphatab')
const settings = new alphaTab.Settings()
settings.importer.encoding = 'utf-8'
settings.importer.gp3To5encoding = 'utf-8'
const score = alphaTab.importer.ScoreLoader.loadScoreFromBytes(new Uint8Array(readFileSync(process.argv[2])), settings)
writeFileSync(process.argv[3], new alphaTab.exporter.Gp7Exporter().export(score, settings))
console.log('ok')
