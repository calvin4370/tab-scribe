# GP5 compatibility results

The sample file comes from `python -m tabscribe.devtools.compat_sample out/compat.gp5`. It has 6 tracks: vocals with lyrics, a guitar with capo 2, a Drop D guitar, bass, piano and drums.

It exercises these features:
- tempo change from 120 to 132 at bar 3
- palm mute, let ring, a bend, a tie across the barline, triplets
- keys and vocals on the 7-string notation-only virtual tuning
- GM drums on channel 10

These checks are automated in `backend/tests/compat/test_readers.py`. Each test skips itself when its tool isn't installed.

| Feature | alphaTab 1.9.0 | MuseScore 4 (CLI import) | Songsterr |
|---|---|---|---|
| 6 tracks, names, GM programs | ✅ | ✅ | not tested |
| Tunings (E std, Drop D, 4-string bass, 7-string virtual) | ✅ | ✅ | not tested |
| Capo: frets relative to the capo, sounding pitch includes it | ✅ (realValue 45…69) | ✅ (pitch 45…69, frets 3/2/0/0/0/3) | not tested |
| Tab hidden on keys/vocals/drums | ✅ | n/a: the CLI import builds standard staves for every file, including real GP files | not tested |
| Tempo 120 → 132 | ✅ | ✅ | not tested |
| Palm mute, bend, tie, triplets, let ring | ✅ | ✅ (`PalmMute`, `GuitarBend`, `Tie`, `Tuplet`, `LetRing`) | not tested |
| Drums on the percussion staff | ✅ (48 hits) | ✅ | not tested |
| Lyrics on vocal notes (`Hel-lo world, sing a-long`) | ✅ (one syllable per note) | ✅ (6 `Lyrics`) | not tested |

## Real-world reference

A Guitar Pro–authored GP5 tab: 212 bars, Drop D, lead and rhythm tracks, dead notes, slides, vibrato, bends, section markers, and tempo changes including a double-time section.

It round-trips through `gp_import.read_gp` and `gp5.write_gp5` with every beat and note identical (`tests/unit/test_gp_reference.py`). Reference tabs stay local in `samples/`, which is gitignored because they are copyrighted transcriptions.

## Not yet verified

- **Songsterr import.** It needs a logged-in browser upload, so it is still a manual check.
- **Lyric melisma.** GP5 assigns one syllable per non-rest beat, so a syllable held over several notes needs a strategy. This is deferred to Phase 2, as the plan says.
