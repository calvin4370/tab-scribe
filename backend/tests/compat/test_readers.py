"""Check that third-party readers (alphaTab, MuseScore 4) interpret our gp5 output correctly.

Each test skips when its tool is unavailable. alphaTab is resolved from app/node_modules.
"""

import json
import os
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from tabscribe.devtools.compat_sample import compat_score
from tabscribe.export.gp5 import write_gp5

REPO = Path(__file__).parents[3]
ALPHATAB_PKG = REPO / "app" / "node_modules" / "@coderline" / "alphatab"
MUSESCORE = next((p for p in [
    os.environ.get("MUSESCORE_EXE", ""),
    r"C:\Program Files\MuseScore 4\bin\MuseScore4.exe",
    shutil.which("mscore") or "",
] if p and Path(p).exists()), None)


@pytest.fixture(scope="module")
def compat_file(tmp_path_factory):
    return write_gp5(compat_score(), tmp_path_factory.mktemp("compat") / "compat.gp5")


@pytest.fixture(scope="module")
def compat_file_alphatab(tmp_path_factory):
    return write_gp5(compat_score(), tmp_path_factory.mktemp("compat_at") / "compat.gp5",
                     lyrics_mode="alphatab")


@pytest.mark.skipif(not ALPHATAB_PKG.exists() or not shutil.which("node"),
                    reason="alphaTab not installed in app/node_modules")
def test_alphatab_reads_compat(compat_file_alphatab):
    compat_file = compat_file_alphatab
    env = {**os.environ, "ALPHATAB_RESOLVE_FROM": str(REPO / "app" / "package.json")}
    out = subprocess.run(["node", str(Path(__file__).with_name("alphatab_inspect.mjs")),
                          str(compat_file)], capture_output=True, text=True, check=True, env=env)
    s = json.loads(out.stdout)
    t = {tr["name"]: tr for tr in s["tracks"]}
    tempos = [tuple(x) for x in s["tempos"]]
    assert s["bars"] == 4 and list(dict.fromkeys(tempos)) == [(1, 120), (3, 132)]
    assert t["Rhythm Guitar"]["capo"] == 2
    assert sorted(t["Rhythm Guitar"]["firstPitches"]) == [45, 49, 52, 57, 61, 69]  # capo applied
    assert t["Rhythm Guitar"]["palmMute"] == 2 and t["Rhythm Guitar"]["bends"] == 1
    assert t["Rhythm Guitar"]["ties"] == 1 and t["Rhythm Guitar"]["tupletBeats"] == 3
    assert t["Drums"]["percussion"] and t["Drums"]["notes"] == 48
    assert not t["Piano"]["showTab"] and t["Piano"]["showStd"]
    assert t["Vocals"]["lyrics"] == ["Hel-", "lo", "world,", "sing", "a-", "long", "oh", "yeah"]
    assert t["Vocals"]["lyricBeats"][-2:] == [[3, 1], [3, 4]]  # "yeah" skips the held notes


@pytest.mark.skipif(MUSESCORE is None, reason="MuseScore 4 not installed")
def test_musescore_reads_compat(compat_file, tmp_path):
    out = tmp_path / "compat.mscz"
    subprocess.run([MUSESCORE, "-o", str(out), str(compat_file)], check=True, timeout=180,
                   capture_output=True)
    with zipfile.ZipFile(out) as z:
        mscx = z.read(next(n for n in z.namelist() if n.endswith(".mscx"))).decode()
    names = list(dict.fromkeys(n for n in re.findall(r"<trackName>(.*?)</trackName>", mscx) if n))
    assert names == ["Vocals", "Rhythm Guitar", "Lead Guitar (Drop D)", "Bass", "Piano", "Drums"]
    sung = [(re.search(r"<text>(.*?)</text>", x, flags=re.S) or [None, ""])[1]
            for x in re.findall(r"<Lyrics>(.*?)</Lyrics>", mscx, flags=re.S)]
    # the held note gets an empty lyric, the tied note none, so "yeah" stays on its note
    assert sung == ["Hel-", "lo", "world,", "sing", "a-", "long", "oh", "", "yeah"]
    assert len(re.findall(r"<Tempo>", mscx)) == 2
    assert len(re.findall(r"<PalmMute>", mscx)) > 0
    assert "<GuitarBend>" in mscx
    assert 'group="percussion"' in mscx
    # Capo: first guitar chord sounds A major (G shape + capo 2) with frets kept capo-relative.
    gtr_staff = mscx.split('<Staff id="2">')[1]
    first_chord = gtr_staff.split("</Chord>")[0]
    pitches = sorted(int(p) for p in re.findall(r"<pitch>(\d+)</pitch>", first_chord))
    frets = sorted(int(f) for f in re.findall(r"<fret>(\d+)</fret>", first_chord))
    assert pitches == [45, 49, 52, 57, 61, 69] and frets == [0, 0, 0, 2, 3, 3]


@pytest.mark.skipif(MUSESCORE is None or not ALPHATAB_PKG.exists() or not shutil.which("node"),
                    reason="needs alphaTab (app/node_modules) and MuseScore 4")
def test_gp7_export_opens_in_musescore(compat_file_alphatab, tmp_path):
    compat_file = compat_file_alphatab
    gp = tmp_path / "compat.gp"
    env = {**os.environ, "ALPHATAB_RESOLVE_FROM": str(REPO / "app" / "package.json")}
    subprocess.run(["node", str(Path(__file__).with_name("gp7_convert.mjs")), str(compat_file),
                    str(gp)], check=True, capture_output=True, env=env)
    assert zipfile.is_zipfile(gp)  # .gp is a zip container with Content/score.gpif
    with zipfile.ZipFile(gp) as z:
        assert "Content/score.gpif" in z.namelist()
    out = tmp_path / "from_gp.mscz"
    subprocess.run([MUSESCORE, "-o", str(out), str(gp)], check=True, timeout=180,
                   capture_output=True)
    with zipfile.ZipFile(out) as z:
        mscx = z.read(next(n for n in z.namelist() if n.endswith(".mscx"))).decode()
    names = list(dict.fromkeys(n for n in re.findall(r"<trackName>(.*?)</trackName>", mscx) if n))
    assert names == ["Vocals", "Rhythm Guitar", "Lead Guitar (Drop D)", "Bass", "Piano", "Drums"]
    sung = [(re.search(r"<text>(.*?)</text>", x, flags=re.S) or [None, ""])[1]
            for x in re.findall(r"<Lyrics>(.*?)</Lyrics>", mscx, flags=re.S)]
    assert [w.rstrip("-") for w in sung if w] == ["Hel", "lo", "world,", "sing", "a", "long", "oh",
                                             "yeah"]
    assert len(re.findall(r"<Tempo>", mscx)) >= 2
    gtr_staff = mscx.split('<Staff id="2">')[1]
    first_chord = gtr_staff.split("</Chord>")[0]
    pitches = sorted(int(p) for p in re.findall(r"<pitch>(\d+)</pitch>", first_chord))
    assert pitches == [45, 49, 52, 57, 61, 69]  # capo 2 survives the conversion
