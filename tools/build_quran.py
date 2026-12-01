#!/usr/bin/env python3
"""Erzeugt die Koran-Daten der App aus den Originalquellen (einmalig bzw. zum Aktualisieren).

- Text (Uthmani, Wort für Wort) und Seiten/Juz: api.quran.com v4
- Deutsche Übersetzung Bubenheim/Elyas: QuranEnc.com (unverändert, Quelle wird genannt)
- Wort-Zeitstempel der Rezitationen: api.qurancdn.com (Quran.com Audio)

Ausgabe:
  data/quran/chapters.json            Liste der 114 Suren
  data/quran/s/NNN.json               Verse einer Sure: Wörter, Seite, Juz, Deutsch
  data/quran/t/<rezitator>/NNN.json   Audio-Adresse und Zeitstempel je Vers/Wort
"""
import json, os, sys, time, urllib.request

ROOT = os.path.join(os.path.dirname(__file__), "..", "data", "quran")
RECITERS = {"yasser": 97, "abdulbasit": 2, "sudais": 3, "shuraim": 10, "alafasy": 7}
UA = {"User-Agent": "gebetszeiten-build/1.0", "Accept": "application/json"}
RAW = None  # Ordner mit bereits geladenen Zeitstempel-Antworten (--raw DIR), sonst live laden

# Fehler in der Wort-für-Wort-Fassung von Quran.com. Das richtige Wort wird aus deren eigenem
# Verstext übernommen (übereinstimmend mit KFGQPC/Tanzil), Zeichen für Zeichen unverändert.
# (Sure, Vers, Wortindex) -> Index des Wortes im Verstext (folgendes Pausenzeichen kommt mit)
WORD_FIXES = {
    (5, 52, 11): 11,  # Quelle: Wort durch Leerzeichen zerteilt („دَآئِرَ ةٌ“)
    (11, 13, 2): 2,   # Quelle: falsches Alif („افْتَرَاهُ“)
    (80, 25, 0): 0,   # Quelle: Hamza fehlt („اَنَّا“)
}
MARKS = {chr(c) for c in range(0x06D6, 0x06EE)}

# Zeitstempel, die nachweislich nicht zur ausgelieferten Aufnahme passen (Prüfung gegen die
# Audiodateien: Länge, Pausen an den Versgrenzen, Vergleich mit den EveryAyah-Einzelversen).
# Dort zeigt die App kein Mitlesen und wiederholt im Lernmodus nicht – der Ton selbst ist korrekt.
UNSURE_SURAHS = {
    "abdulbasit": {2, 4, 6, 7, 25, 26, 37},  # Sure 2 ab Vers 26 bis 17 min versetzt; sonst bis ~1,4 s Drift
    # Yasser: in fast allen längeren Suren Versgrenzen 0,7–15 s daneben (Abgleich mit den
    # EveryAyah-Einzelversen derselben Aufnahme). Nur diese Suren wurden als sauber bestätigt:
    "yasser": set(range(1, 115)) - {81, 86, 87, 89, 93, 94, 95, 96, 97, 98, 100, 101, *range(103, 114)},
    "sudais": {3, 4, 5, 28, 29},           # Dateilänge weicht 8–99 s ab
    "alafasy": {37, 78, 82},               # wachsender Versatz bzw. Datei 18 s länger
    "shuraim": set(),
}
UNSURE_VERSES = {
    "abdulbasit": {(3, 188), (3, 189), (3, 196), (3, 197), (5, 93), (5, 94)},  # einzelne Grenzen 0,8–0,9 s daneben
    "alafasy": {(60, 11), (60, 12)},          # 60:12 beginnt mitten in 60:11
}


def get(url, tries=5):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return json.load(r)
        except Exception as e:  # Netz wackelt: kurz warten, erneut versuchen
            if i == tries - 1:
                raise
            time.sleep(2 ** i)


def write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))


def chapters():
    cs = get("https://api.quran.com/api/v4/chapters?language=en")["chapters"]
    out = [{"n": c["id"], "name": c["name_simple"], "ar": c["name_arabic"], "verses": c["verses_count"],
            "pages": c["pages"], "bismillah": c["bismillah_pre"], "place": c["revelation_place"]} for c in cs]
    assert len(out) == 114 and sum(c["verses"] for c in out) == 6236
    write(os.path.join(ROOT, "chapters.json"), out)
    return out


def surah(n, count, de_version):
    verses, page = [], 1
    while page:
        j = get(f"https://api.quran.com/api/v4/verses/by_chapter/{n}?words=true&word_fields=text_uthmani,transliteration"
                f"&fields=page_number,juz_number,text_uthmani&per_page=50&page={page}")
        for v in j["verses"]:
            words = [" ".join(w["text_uthmani"].replace("\u200f", "").split()) for w in v["words"] if w["char_type_name"] == "word"]
            for (fs, fa, fi), ti in WORD_FIXES.items():
                if fs == n and fa == v["verse_number"]:
                    toks = v["text_uthmani"].split()
                    fix = toks[ti] + (" " + toks[ti + 1] if ti + 1 < len(toks) and set(toks[ti + 1]) <= MARKS else "")
                    print(f"  Korrektur {fs}:{fa} Wort {fi + 1}: {words[fi]} -> {fix}", flush=True)
                    words[fi] = fix
            verses.append({"a": v["verse_number"], "page": v["page_number"], "juz": v["juz_number"],
                           "w": words,
                           # Umschrift Wort für Wort (Quran.com, englische Schreibweise)
                           "tr": [(w.get("transliteration") or {}).get("text") or "" for w in v["words"] if w["char_type_name"] == "word"]})
        page = j["pagination"]["next_page"]
    de = get(f"https://quranenc.com/api/v1/translation/sura/german_bubenheim/{n}")["result"]
    assert len(verses) == count == len(de), (n, len(verses), count, len(de))
    for v, t in zip(verses, de):
        assert int(t["sura"]) == n and int(t["aya"]) == v["a"]
        v["de"] = t["translation"]
        if t.get("footnotes"):
            v["fn"] = t["footnotes"]
    import apply_de_fixes  # offensichtliche Tippfehler der Quelle (dokumentiert in data/quran/de_fixes.json)
    apply_de_fixes.apply(n, verses)
    write(os.path.join(ROOT, "s", f"{n:03d}.json"), {"n": n, "de": "Bubenheim/Elyas · QuranEnc.com " + de_version, "v": verses})
    return verses


def clean_verse(t, nw):
    """Zeitstempel eines Verses prüfen. Ergebnis [von, bis, Wörter|None] oder mit 4. Feld 1 = Versgrenzen unzuverlässig.

    Die Quelle hat vereinzelt Fehler (Wörter außerhalb des eigenen Verses, falsche Nummerierung,
    Wiederholungen). Lieber nichts markieren als etwas Falsches."""
    vf, vt = round(t["timestamp_from"]), round(t["timestamp_to"])
    segs = [x for x in (t.get("segments") or []) if len(x) == 3]
    words, ok = [None] * nw, True
    for idx, a, b in segs:
        if not (1 <= idx <= nw) or b < a:
            ok = False
            continue
        if words[int(idx) - 1] is None:  # bei Wiederholung zählt der erste Durchgang
            words[int(idx) - 1] = [round(a), round(b)]
    known = [w for w in words if w]
    starts = [w[0] for w in words if w]
    if starts != sorted(starts):
        ok = False
    outside = [w for w in known if w[1] < vf - 500 or w[0] > vt + 500]
    if outside:
        return [vf, vt, None, 1]
    return [vf, vt, words if ok and known else None]


def timing(name, rid, n, verses):
    if RAW:
        with open(os.path.join(RAW, str(rid), f"{n:03d}.json"), encoding="utf-8") as fh:
            f = json.load(fh)["audio_files"][0]
    else:
        f = get(f"https://api.qurancdn.com/api/qdc/audio/reciters/{rid}/audio_files?chapter={n}&segments=true")["audio_files"][0]
    vt = f["verse_timings"]
    assert len(vt) == len(verses), (name, n, len(vt), len(verses))
    out = []
    for i, t in enumerate(vt):
        assert t["verse_key"] == f"{n}:{i + 1}", (name, n, t["verse_key"])
        v = clean_verse(t, len(verses[i]["w"]))
        if n in UNSURE_SURAHS.get(name, ()) or (n, i + 1) in UNSURE_VERSES.get(name, ()):
            v = [v[0], v[1], None, 1]
        out.append(v)
    # Versfenster, die in den Vorgänger hineinreichen (> 0,3 s), sind ebenfalls unzuverlässig
    for i in range(1, len(out)):
        if out[i][0] < out[i - 1][1] - 300:
            out[i - 1] = [out[i - 1][0], out[i - 1][1], None, 1]
            out[i] = [out[i][0], out[i][1], None, 1]
    write(os.path.join(ROOT, "t", name, f"{n:03d}.json"), {"audio": f["audio_url"], "v": out})
    return sum(1 for v in out if len(v) > 3), sum(1 for v in out if v[2] is None)


def main():
    global RAW
    text_only = "--text-only" in sys.argv
    timing_only = "--timing-only" in sys.argv
    if "--raw" in sys.argv:
        RAW = sys.argv[sys.argv.index("--raw") + 1]
    only = [int(x) for x in sys.argv[1:] if x.isdigit() and x != RAW] or None
    cs = chapters()
    de_version = next(t["version"] for t in get("https://quranenc.com/api/v1/translations/list/de")["translations"]
                      if t["key"] == "german_bubenheim")
    for c in cs:
        if only and c["n"] not in only:
            continue
        if timing_only:
            with open(os.path.join(ROOT, "s", f"{c['n']:03d}.json"), encoding="utf-8") as fh:
                verses = json.load(fh)["v"]
        else:
            verses = surah(c["n"], c["verses"], de_version)
        if not text_only:
            for name, rid in RECITERS.items():
                bad, nowords = timing(name, rid, c["n"], verses)
                if bad:
                    print(f"  {name}: {bad} Verse mit unzuverlässigen Zeitstempeln", flush=True)
        print(c["n"], c["name"], len(verses), flush=True)


if __name__ == "__main__":
    main()
