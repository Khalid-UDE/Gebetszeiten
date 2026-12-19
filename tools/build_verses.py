#!/usr/bin/env python3
"""Exakte Versgrenzen (Vers für Vers) für einen Rezitator und alle 114 Suren.

Audio und Ausgangszeiten: mp3quran.net (offizielle Vers-Zeiten zu den eigenen Aufnahmen).
Prüfung/Berechnung:
  1. Stammen die Einzelvers-Dateien von EveryAyah aus derselben Aufnahme (Kreuzkorrelation),
     werden die Grenzen daraus exakt berechnet: Grenze = Mitte der Pause zwischen zwei Versen.
  2. Sonst werden die mp3quran-Zeiten mit einer unabhängigen Spracherkennung (MMS-Forced-Alignment,
     Text bekannt) gegengeprüft. Verse, bei denen beide nicht übereinstimmen, werden markiert
     (kein Mitlesen) – lieber nichts als etwas Falsches.

Aufruf: build_verses.py <rezitator> <ausgabeordner> [suren...]
Ausgabe: <ausgabe>/<rezitator>/NNN.json  {"audio": url, "v": [[von, bis, null(, 1)], ...]}
         <ausgabe>/<rezitator>/report.json
"""
import json, os, re, subprocess, sys, tempfile, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
import numpy as np

RECITERS = {
    # id: (mp3quran read id, Ordner bei mp3quran, EveryAyah-Ordner)
    "yasser": (92, "yasser-dosari/r1", "Yasser_Ad-Dussary_128kbps"),
    "abdulbasit": (53, "abdulbasit-abdulsamad/r3", "Abdul_Basit_Murattal_192kbps"),
    "sudais": (54, "abdulrahman-sudais/r1", "Abdurrahmaan_As-Sudais_192kbps"),
    "shuraim": (31, "saud-shuraim/r1", "Saood_ash-Shuraym_128kbps"),
    "alafasy": (123, "mishary-alafasy/r1", "Alafasy_128kbps"),
    "maher": (102, "maher-muaiqly/r1", "Maher_AlMuaiqly_64kbps"),
}
SR = 8000
UA = {"User-Agent": "gebetszeiten-build/1.0"}
ROOT = os.path.join(os.path.dirname(__file__), "..")


def fetch(url, tries=6):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
                return r.read()
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(2 ** i)


def decode(data):
    with tempfile.NamedTemporaryFile(suffix=".mp3") as t:
        t.write(data); t.flush()
        pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", t.name, "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                             capture_output=True, check=True).stdout
    return np.frombuffer(pcm, dtype=np.float32)


def ncc(seg, probe):
    """Normierte Kreuzkorrelation von probe über seg (FFT)."""
    n = len(probe)
    if len(seg) < n:
        return None, -1
    m = len(seg) + n
    f = 1 << (m - 1).bit_length()
    c = np.fft.irfft(np.fft.rfft(seg, f) * np.conj(np.fft.rfft(probe, f)), f)[:len(seg) - n + 1]
    cs = np.concatenate([[0], np.cumsum(seg.astype(np.float64) ** 2)])
    en = np.sqrt(np.maximum(cs[n:] - cs[:-n], 1e-12)) * np.linalg.norm(probe) + 1e-9
    r = c / en[:len(c)]
    i = int(np.argmax(r))
    return i, float(r[i])


def speech_span(x):
    """Beginn und Ende der Stimme in einer Einzelvers-Datei (Samples)."""
    fr = 160
    e = np.sqrt(np.convolve(x ** 2, np.ones(fr) / fr, mode="same"))
    thr = max(e.max() * 0.05, 1e-4)
    idx = np.where(e > thr)[0]
    return (int(idx[0]), int(idx[-1])) if len(idx) else (0, len(x))


def align_everyayah(A, ayahs, prior):
    """Sucht jede Einzelvers-Aufnahme der Reihe nach in der durchgehenden Aufnahme A."""
    out, pos = [], 0
    for k, x in enumerate(ayahs):
        s0, s1 = speech_span(x)
        head = x[s0:min(s1, s0 + int(2.0 * SR))]
        tail = x[max(s0, s1 - int(1.5 * SR)):s1]
        exp = int(prior[k][0] / 1000 * SR)
        lo = max(0, min(pos, exp) - 3 * SR)
        hi = min(len(A), max(pos, exp) + 40 * SR + len(x))
        i, c = ncc(A[lo:hi], head)
        if i is None or c < 0.75:
            out.append(None); continue
        start = lo + i  # Stimmbeginn in A
        # Ende: Schwanz in der Nähe der erwarteten Stelle suchen (Tempo kann minimal abweichen)
        exp_t = start + (s1 - s0) - len(tail)
        tlo = max(start, exp_t - 2 * SR); thi = min(len(A), exp_t + 2 * SR + len(tail))
        j, ct = ncc(A[tlo:thi], tail)
        if j is None or ct < 0.75:
            out.append(None); continue
        end = tlo + j + len(tail)
        out.append((start, end, min(c, ct)))
        pos = end
    return out


_mms = None
def mms_word_spans(A, verses_words, bounds=None, seg=30, ov=3):
    """Unabhängige Gegenprobe: bekannter Text wird per MMS-Forced-Alignment an A angelegt.
    Liefert je Vers (erstes Wort Beginn, letztes Wort Ende) in Sekunden.
    bounds (Sekunden, grobe Versgrenzen der Quelle): lange Suren abschnittsweise ausrichten
    (je seg Verse, Überlappung ov Verse, nur innere Verse übernehmen) – ganze Suren am Stück
    bringen das Alignment an Speichergrenzen (Absturz)."""
    global _mms
    import torch, torchaudio, uroman as ur
    if _mms is None:
        b = torchaudio.pipelines.MMS_FA
        _mms = (b.get_model(with_star=False), b.get_tokenizer(), b.get_aligner(), ur.Uroman())
    model, tok, aligner, U = _mms
    rom = [[t for t in (re.sub(r"[^a-z']", "", U.romanize_string(w).lower()) for w in ws) if t] for ws in verses_words]
    wav16 = np.interp(np.arange(0, len(A) * 2) / 2, np.arange(len(A)), A).astype(np.float32)  # 8k → 16k
    step = 16000 * 30  # in 30-s-Blöcken, damit der Speicher reicht
    with torch.inference_mode():
        em = torch.cat([model(torch.from_numpy(wav16[i:i + step]).unsqueeze(0))[0][0] for i in range(0, len(wav16), step)])
    ratio = len(wav16) / em.shape[0] / 16000  # Sekunden je Frame
    n = len(verses_words)
    res = [[None, None] for _ in verses_words]

    def run(k0, k1, f0, f1, keep):
        words, owner = [], []
        for vi in range(k0, k1):
            for t in rom[vi]:
                words.append(t); owner.append(vi)
        if not words:
            return
        spans = aligner(em[f0:f1], tok(words))
        for vi, sp in zip(owner, spans):
            if not keep(vi):
                continue
            a, b = (sp[0].start + f0) * ratio, (sp[-1].end + f0) * ratio
            if res[vi][0] is None or vi not in seen: res[vi][0] = a; seen.add(vi)
            res[vi][1] = b
    seen = set()
    if bounds is None or n <= seg:
        run(0, n, 0, em.shape[0], lambda vi: True)
        return res
    k = 0
    while k < n:
        k1 = min(n, k + seg)
        a = 0.0 if k == 0 else max(0.0, bounds[k][0] - 0.6)
        b = len(A) / SR if k1 == n else min(len(A) / SR, bounds[k1 - 1][1] + 0.6)  # letzter Abschnitt bis Dateiende
        lo = k if k == 0 else k + ov
        hi = k1 if k1 == n else k1 - ov
        run(k, k1, int(a / ratio), min(em.shape[0], int(b / ratio) + 1), lambda vi, lo=lo, hi=hi: lo <= vi < hi)
        k = n if k1 == n else k1 - 2 * ov
    return res


def build(reciter, n, verses_words, outdir, use_mms):
    rid, folder, ea = RECITERS[reciter]
    url = f"https://cdn.mp3quran.net/audio/{folder}/{n:03d}.mp3"
    # Eintrag „ayah 0“ = Einleitung (Isti'adha/Basmala) vor Vers 1 – gehört zu keinem Vers
    prior = [(t["start_time"], t["end_time"]) for t in json.loads(fetch(f"https://mp3quran.net/api/v3/ayat_timing?surah={n}&read={rid}")) if t["ayah"] >= 1]
    A = decode(fetch(url))
    dur = len(A) / SR * 1000
    nv = len(verses_words)
    with ThreadPoolExecutor(8) as ex:
        ayahs = list(ex.map(lambda a: decode(fetch(f"https://everyayah.com/data/{ea}/{n:03d}{a:03d}.mp3")), range(1, nv + 1)))
    synthetic = len(prior) != nv
    if synthetic:
        # Ausgangszeiten der Quelle passen nicht zur Verszahl (Fehler bei mp3quran): grobe Schätzung aus den
        # Einzelvers-Längen (nur als Suchfenster); verlässlich wird es nur über den EveryAyah-Abgleich
        tot = sum(len(x) for x in ayahs); scale = dur / max(1, tot / SR * 1000); t = 0.0; prior = []
        for x in ayahs:
            d = len(x) / SR * 1000 * scale; prior.append((t, t + d)); t += d
        use_mms = False  # ohne passende Quellzeiten keine MMS-Gegenprobe möglich – unpassende Verse werden markiert
    al = align_everyayah(A, ayahs, prior)
    matched = sum(1 for x in al if x) / len(al)
    rep = {"surah": n, "matched": round(matched, 3), "method": "", "flagged": [], "max_prior_diff": 0.0}
    v = []
    # ohne passende Quellzeiten nur der EveryAyah-Abgleich verlässlich: nicht gefundene Verse werden markiert
    if matched >= 0.9 or (synthetic and matched >= 0.5):
        rep["method"] = "everyayah"
        spans = [(x[0] / SR * 1000, x[1] / SR * 1000) if x else None for x in al]
        for k in range(len(spans)):
            if spans[k] is None:
                continue
            p = prior[k][0]
            rep["max_prior_diff"] = max(rep["max_prior_diff"], round(abs(p - spans[k][0]) / 1000, 2))
        for k, sp in enumerate(spans):
            if sp is None:  # dieser Vers nicht gefunden: markieren, mp3quran-Zeit nur als Rahmen
                v.append([round(prior[k][0]), round(prior[k][1]), None, 1]); rep["flagged"].append(k + 1); continue
            prev = spans[k - 1] if k > 0 else None
            start = (prev[1] + sp[0]) / 2 if prev else max(0, sp[0] - 250)  # Mitte der Pause
            v.append([round(start), 0, None])
        for k in range(len(v)):
            if len(v[k]) == 3:
                v[k][1] = v[k + 1][0] if k + 1 < len(v) else round(min(spans[k][1] + 300, dur))
    else:
        rep["method"] = "mp3quran+mms" if use_mms else "mp3quran"
        # Basmala (vor jeder Sure außer 1 und 9) mit anlegen, damit Vers 1 nicht auf sie rutscht
        BASM = ["بِسْمِ", "ٱللَّهِ", "ٱلرَّحْمَـٰنِ", "ٱلرَّحِيمِ"]
        pre = [BASM] if n not in (1, 9) else []
        bnds = ([(0.0, prior[0][0] / 1000)] if pre else []) + [(a / 1000, b / 1000) for a, b in prior]
        mm = mms_word_spans(A, pre + verses_words, bnds)[len(pre):] if use_mms else None
        for k, (a, b) in enumerate(prior):
            ok = a < b <= dur + 500
            if ok and mm:
                s, e = mm[k]
                # Grenze muss zwischen Ende des Vorgängers und Beginn dieses Verses liegen (±0,7 s Toleranz)
                pe = mm[k - 1][1] if k > 0 else 0
                # Vers 1: davor kann ein „A'udhu billah“ stehen, das nicht im Text ist – nur grob prüfen;
                # sein Ende wird ohnehin beim Beginn von Vers 2 geprüft
                ok = s is not None and (0 <= a / 1000 <= mm[k][1] - 1.0 if k == 0 else (pe - 0.7 <= a / 1000 <= s + 0.7 and abs(a / 1000 - s) < 2.5))
            v.append([round(a), round(min(b, dur))] + ([None] if ok else [None, 1]))
            if not ok: rep["flagged"].append(k + 1)
    # lückenlos: jeder Vers endet, wo der nächste beginnt
    for k in range(len(v) - 1):
        v[k][1] = v[k + 1][0]
    os.makedirs(os.path.join(outdir, reciter), exist_ok=True)
    with open(os.path.join(outdir, reciter, f"{n:03d}.json"), "w", encoding="utf-8") as f:
        json.dump({"audio": url, "v": v, "method": rep["method"]}, f, separators=(",", ":"))
    return rep


def main():
    reciter, outdir = sys.argv[1], sys.argv[2]
    only = {int(x) for x in sys.argv[3:]}
    use_mms = os.environ.get("USE_MMS", "1") == "1"
    chapters = json.load(open(os.path.join(ROOT, "data", "quran", "chapters.json")))
    reports = []
    for c in chapters:
        n = c["n"]
        if only and n not in only:
            continue
        if os.environ.get("RESUME") and os.path.exists(os.path.join(outdir, reciter, f"{n:03d}.json")):
            continue  # schon berechnet (Fortsetzen nach Abbruch)
        words = [v["w"] for v in json.load(open(os.path.join(ROOT, "data", "quran", "s", f"{n:03d}.json")))["v"]]
        try:
            r = build(reciter, n, words, outdir, use_mms)
        except Exception as e:  # eine Sure scheitert: festhalten, weitermachen
            r = {"surah": n, "error": repr(e)}
        reports.append(r)
        print(json.dumps(r), flush=True)
    os.makedirs(os.path.join(outdir, reciter), exist_ok=True)
    with open(os.path.join(outdir, reciter, "report.json"), "w") as f:
        json.dump(reports, f, indent=1)


if __name__ == "__main__":
    main()
