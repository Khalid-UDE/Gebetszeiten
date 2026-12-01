#!/usr/bin/env python3
"""Baut die Maher-Al-Muaiqly-Rezitation als durchgehende Dateien je Sure.

Quelle: EveryAyah.com (Maher_AlMuaiqly_64kbps), eine Datei pro Vers. Die Verse werden ohne Pause
aneinandergefügt und mit 80 ms gleichmäßiger Überblendung verbunden (klingt flüssig, kein
Knacken, das Grundrauschen bleibt erhalten). Vor jeder Sure außer Al-Fatiha (dort ist sie
Vers 1) und At-Tauba steht die Basmala, wie in den Aufnahmen der anderen Rezitatoren.

Die Versgrenzen ergeben sich exakt aus der Länge der Einzeldateien.

Aufruf: build_maher.py <ausgabeordner-audio> <ausgabeordner-zeitstempel> [suren...]
"""
import json, os, subprocess, sys, tempfile, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
import numpy as np

SRC = "https://everyayah.com/data/Maher_AlMuaiqly_64kbps/{:03d}{:03d}.mp3"
SR = 22050
X = int(0.08 * SR)  # Überblendung in Samples
UA = {"User-Agent": "gebetszeiten-build/1.0"}
FIN = np.sqrt(np.linspace(0, 1, X))[:, None]
FOUT = np.sqrt(np.linspace(1, 0, X))[:, None]


def fetch(url, tries=6):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                data = r.read()
            if len(data) < 1000:
                raise ValueError("zu klein")
            return data
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(2 ** i)


def decode(mp3):
    # über eine Datei, nicht über eine Pipe: nur so wertet ffmpeg den Gapless-Header aus
    # (sonst bleiben ~50 ms Encoder-Stille pro Vers stehen)
    with tempfile.NamedTemporaryFile(suffix=".mp3") as t:
        t.write(mp3)
        t.flush()
        pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", t.name, "-f", "s16le", "-ac", "2", "-ar", str(SR), "pipe:1"],
                             capture_output=True, check=True).stdout
    return np.frombuffer(pcm, dtype=np.int16).astype(np.float32).reshape(-1, 2)


def build(n, count, audio_dir, timing_dir, basmala):
    keys = [(n, a) for a in range(1, count + 1)]
    with ThreadPoolExecutor(8) as ex:
        files = list(ex.map(lambda k: fetch(SRC.format(*k)), keys))
    # erst beim Schreiben dekodieren, damit lange Suren (Al-Baqara ~2 h) wenig Speicher brauchen
    parts = ([basmala] if basmala is not None else []) + files
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(SR), "-ac", "2", "-i", "pipe:0",
                            "-c:a", "libmp3lame", "-b:a", "64k", os.path.join(audio_dir, f"{n:03d}.mp3")],
                           stdin=subprocess.PIPE)
    written, tail, starts = 0, None, []
    for p in parts:
        if isinstance(p, bytes):
            p = decode(p)
        if tail is None:
            starts.append(0)
            cur = p
        else:
            starts.append(written)  # Beginn dieser Datei = Beginn der Überblendung
            cur = np.concatenate([tail * FOUT + p[:X] * FIN, p[X:]])
        body, tail = cur[:-X], cur[-X:]
        enc.stdin.write(np.clip(body, -32768, 32767).astype(np.int16).tobytes())
        written += len(body)
    enc.stdin.write(np.clip(tail, -32768, 32767).astype(np.int16).tobytes())
    written += len(tail)
    enc.stdin.close()
    if enc.wait():
        raise RuntimeError(f"ffmpeg Sure {n}")
    verse_starts = starts[1:] if basmala is not None else starts
    ms = lambda s: round(s / SR * 1000)
    v = [[ms(s), ms(verse_starts[i + 1] if i + 1 < len(verse_starts) else written), None] for i, s in enumerate(verse_starts)]
    assert len(v) == count
    with open(os.path.join(timing_dir, f"{n:03d}.json"), "w", encoding="utf-8") as f:
        json.dump({"audio": f"audio/maher/{n:03d}.mp3", "samples": written, "rate": SR, "v": v}, f, separators=(",", ":"))


def main():
    audio_dir, timing_dir = sys.argv[1], sys.argv[2]
    only = {int(x) for x in sys.argv[3:]}
    os.makedirs(audio_dir, exist_ok=True)
    os.makedirs(timing_dir, exist_ok=True)
    chapters = json.load(open(os.path.join(os.path.dirname(__file__), "..", "data", "quran", "chapters.json")))
    basmala = decode(fetch(SRC.format(1, 1)))
    for c in chapters:
        n = c["n"]
        if only and n not in only:
            continue
        build(n, c["verses"], audio_dir, timing_dir, basmala if n not in (1, 9) else None)
        print(n, c["name"], flush=True)


if __name__ == "__main__":
    main()
