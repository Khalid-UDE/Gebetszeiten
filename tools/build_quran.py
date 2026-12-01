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
                f"&fields=page_number,juz_number&per_page=50&page={page}")
        for v in j["verses"]:
            verses.append({"a": v["verse_number"], "page": v["page_number"], "juz": v["juz_number"],
                           "w": [w["text_uthmani"] for w in v["words"] if w["char_type_name"] == "word"],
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
    write(os.path.join(ROOT, "s", f"{n:03d}.json"), {"n": n, "de": "Bubenheim/Elyas · QuranEnc.com " + de_version, "v": verses})
    return verses


def timing(name, rid, n, verses):
    f = get(f"https://api.qurancdn.com/api/qdc/audio/reciters/{rid}/audio_files?chapter={n}&segments=true")["audio_files"][0]
    vt = f["verse_timings"]
    assert len(vt) == len(verses), (name, n, len(vt), len(verses))
    out = []
    for i, t in enumerate(vt):
        assert t["verse_key"] == f"{n}:{i + 1}", (name, n, t["verse_key"])
        nw = len(verses[i]["w"])
        words = [None] * nw
        for seg in t.get("segments") or []:
            if len(seg) == 3 and 1 <= seg[0] <= nw:
                words[int(seg[0]) - 1] = [round(seg[1]), round(seg[2])]
        out.append([round(t["timestamp_from"]), round(t["timestamp_to"]), words])
    write(os.path.join(ROOT, "t", name, f"{n:03d}.json"), {"audio": f["audio_url"], "v": out})


def main():
    text_only = "--text-only" in sys.argv
    only = [int(x) for x in sys.argv[1:] if x.isdigit()] or None
    cs = chapters()
    de_version = next(t["version"] for t in get("https://quranenc.com/api/v1/translations/list/de")["translations"]
                      if t["key"] == "german_bubenheim")
    for c in cs:
        if only and c["n"] not in only:
            continue
        verses = surah(c["n"], c["verses"], de_version)
        if not text_only:
            for name, rid in RECITERS.items():
                timing(name, rid, c["n"], verses)
        print(c["n"], c["name"], len(verses), flush=True)


if __name__ == "__main__":
    main()
