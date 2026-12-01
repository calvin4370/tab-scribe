// Usage: node alphatab_inspect.mjs <file.gp5>  -> prints a JSON summary of what alphaTab parsed.
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';

const require = createRequire(process.env.ALPHATAB_RESOLVE_FROM ?? import.meta.url);
const alphaTab = require('@coderline/alphatab');

const bytes = new Uint8Array(readFileSync(process.argv[2]));
const settings = new alphaTab.Settings();
settings.importer.gp3To5encoding = 'utf-8';
const score = alphaTab.importer.ScoreLoader.loadScoreFromBytes(bytes, settings);
const tracks = score.tracks.map((t) => {
  const st = t.staves[0];
  const s = { name: t.name, percussion: st.isPercussion, capo: st.capo, tuning: st.tuning,
              program: t.playbackInfo.program, showTab: st.showTablature,
              showStd: st.showStandardNotation, notes: 0, palmMute: 0, bends: 0, ties: 0,
              dead: 0, tupletBeats: 0, lyrics: [], lyricBeats: [], firstPitches: [] };
  for (const bar of st.bars) for (const v of bar.voices) for (const b of v.beats) {
    if (b.tupletNumerator > 1) s.tupletBeats++;
    if (b.lyrics && b.lyrics.some(Boolean)) {
      s.lyrics.push(...b.lyrics.filter(Boolean));
      s.lyricBeats.push([bar.index + 1, v.beats.indexOf(b) + 1]);
    }
    for (const n of b.notes) {
      s.notes++;
      if (s.firstPitches.length < 6) s.firstPitches.push(n.realValue);
      if (n.isPalmMute) s.palmMute++;
      if (n.hasBend) s.bends++;
      if (n.isTieDestination) s.ties++;
      if (n.isDead) s.dead++;
    }
  }
  return s;
});
const tempos = score.masterBars.flatMap((mb) =>
  (mb.tempoAutomations ?? []).map((a) => [mb.index + 1, a.value]));
console.log(JSON.stringify({ title: score.title, bars: score.masterBars.length, tempos, tracks }));
