#!/usr/bin/env python3
"""Fügt die Duas zusammen: Hisnul Muslim (übersetzte Teile) + Bittgebete aus dem Koran.

Eingabe:  data/duas/parts/hisn_*.json (Übersetzung je Nummer), Quelle .../hf_rows.json (Arabisch, Quellenangabe)
          data/quran/s/NNN.json (Koran: Arabisch, Umschrift, Bubenheim/Elyas)
Ausgabe:  data/duas/duas.json
"""
import glob, json, os, re, sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
SRC = sys.argv[1] if len(sys.argv) > 1 else None  # hf_rows.json (sunnah.com-Fassung von Hisn al-Muslim)

# Bittgebete aus dem Koran: (Verse, Titel, Schlagwörter). Ganze Verse, Text aus den geprüften Koran-Daten.
QURAN_DUAS = [
    ([(1, 1), (1, 2), (1, 3), (1, 4), (1, 5), (1, 6), (1, 7)], "Al-Fatiha – die Eröffnende", ["Gebet", "Gedenken (Dhikr)"]),
    ([(2, 127)], "Annahme unserer Taten (Ibrahim und Ismail)", ["Gedenken (Dhikr)"]),
    ([(2, 128)], "Ergebenheit und Annahme der Reue", ["Vergebung"]),
    ([(2, 250)], "Geduld und Standhaftigkeit", ["Schwierigkeiten"]),
    ([(3, 8)], "Standhafte Herzen nach der Rechtleitung", ["Schutz"]),
    ([(3, 16)], "Vergebung und Schutz vor dem Feuer", ["Vergebung"]),
    ([(3, 38)], "Gute Nachkommenschaft (Zakariya)", ["Kinder", "Familie"]),
    ([(3, 147)], "Vergebung und Standhaftigkeit", ["Vergebung", "Schwierigkeiten"]),
    ([(7, 23)], "Reue (Adam und Hawwa)", ["Vergebung"]),
    ([(7, 126)], "Geduld und Sterben als Muslim", ["Schwierigkeiten", "Tod & Trauer"]),
    ([(10, 85), (10, 86)], "Schutz vor Unterdrückung", ["Schutz"]),
    ([(14, 40), (14, 41)], "Gebet, Nachkommen und Vergebung für die Eltern (Ibrahim)", ["Gebet", "Familie", "Kinder"]),
    ([(17, 24)], "Erbarmen für die Eltern", ["Familie"]),
    ([(17, 80)], "Ein wahrhaftiger Eingang und Ausgang", ["Alltag"]),
    ([(18, 10)], "Barmherzigkeit und rechte Leitung (Leute der Höhle)", ["Schwierigkeiten", "Schutz"]),
    ([(20, 25), (20, 26), (20, 27), (20, 28)], "Weite der Brust und Erleichterung (Musa)", ["Sorgen & Angst", "Schwierigkeiten"]),
    ([(20, 114)], "Mehr Wissen", ["Alltag"]),
    ([(21, 83)], "Bei Krankheit und Leid (Ayyub)", ["Gesundheit"]),
    ([(21, 87)], "In großer Not (Yunus)", ["Sorgen & Angst", "Vergebung"]),
    ([(21, 89)], "Bitte um Nachkommen (Zakariya)", ["Kinder"]),
    ([(23, 29)], "Ein gesegneter Ort zum Absteigen (Nuh)", ["Reise", "Haus"]),
    ([(23, 97), (23, 98)], "Schutz vor den Einflüsterungen der Satane", ["Schutz"]),
    ([(23, 109)], "Glaube, Vergebung und Erbarmen", ["Vergebung"]),
    ([(23, 118)], "Vergebung und Erbarmen", ["Vergebung"]),
    ([(25, 65), (25, 66)], "Schutz vor der Strafe der Hölle", ["Schutz"]),
    ([(25, 74)], "Ehepartner und Kinder als Augentrost", ["Ehe", "Kinder", "Familie"]),
    ([(26, 83), (26, 84), (26, 85)], "Weisheit und Zugehörigkeit zu den Rechtschaffenen (Ibrahim)", ["Alltag"]),
    ([(27, 19)], "Dankbarkeit für Allahs Gunst (Sulaiman)", ["Dankbarkeit", "Familie"]),
    ([(28, 16)], "Vergebung nach einem Fehler (Musa)", ["Vergebung"]),
    ([(28, 24)], "Bedürftigkeit nach Allahs Gutem (Musa)", ["Schwierigkeiten"]),
    ([(46, 15)], "Dankbarkeit, Eltern und rechtschaffene Nachkommen", ["Dankbarkeit", "Familie", "Kinder"]),
    ([(59, 10)], "Vergebung für die Geschwister im Glauben", ["Vergebung", "Familie"]),
    ([(60, 4), (60, 5)], "Vertrauen auf Allah (Ibrahim)", ["Schutz"]),
    ([(66, 8)], "Vollendetes Licht und Vergebung", ["Vergebung"]),
    ([(71, 28)], "Vergebung für die Eltern und die Gläubigen (Nuh)", ["Familie", "Vergebung"]),
]


# Keine Doppelungen: Diese Koran-Duas stehen schon in Hisnul Muslim (2:201 = Nr. 235, 2:286 in Nr. 101,
# 3:193–194 in Nr. 4) und werden dort angezeigt; ihre Themen werden dort ergänzt.
EXTRA_TAGS = {235: ["Alltag", "Schutz"], 101: ["Vergebung", "Schwierigkeiten"], 4: ["Vergebung"]}
# Gleicher Text in Hisnul Muslim an zwei Stellen: ein Eintrag (der erste), der zweite Anlass als „auch“.
MERGE = {196: 15, 42: 34, 45: 37, 117: 47, 109: 85, 137: 121}


def quran(s):
    with open(os.path.join(ROOT, "data", "quran", "s", f"{s:03d}.json"), encoding="utf-8") as f:
        return {v["a"]: v for v in json.load(f)["v"]}


def main():
    chapters, items = {}, []
    src = {}
    if SRC:
        for r in json.load(open(SRC, encoding="utf-8")):
            m0 = re.search(r"(\d+a?)\s*$", r["reference"].strip())
            n = m0.group(1) if m0.group(1).endswith("a") else int(m0.group(1))  # „75a“ eigener Schlüssel
            m = re.search(r"Reference:\s*(.*)$", r["english"], re.S)
            src[n] = {"ref": (m.group(1).strip() if m else ""), "en_title": r["title"].replace("Chapter:", "").strip()}
    for p in sorted(glob.glob(os.path.join(ROOT, "data", "duas", "parts", "hisn_*.json"))):
        for it in json.load(open(p, encoding="utf-8")):
            n = it["n"]
            # Kapitel nach der Quelle (englischer Titel) zusammenfassen, deutscher Titel vom ersten Eintrag
            key = src.get(n, {}).get("en_title") or it.get("title_de", "")
            ch = chapters.setdefault(key, {"c": len(chapters) + 1, "de": it.get("title_de", "")})
            clean = lambda ps: [{k: v for k, v in p.items() if k in ("ar", "tr", "de", "rep", "hinweis")} for p in ps]
            if it.get("vorspann"):  # Zeile 75a der Quelle: Kapitel-Einleitung vor Nr. 75
                vs = it["vorspann"]
                items.append({"id": "h75a", "src": "hisn", "n": "75a", "sort": 74.5, "c": ch["c"],
                              "parts": clean([{"ar": vs.get("ar", ""), "tr": vs.get("tr", ""), "de": vs.get("de", ""), "rep": 1}]),
                              "note": vs.get("note", ""), "kind": vs.get("kind", "info"), "tags": vs.get("tags", ["Morgen & Abend"]), "ref": vs.get("ref_fix") or src.get("75a", {}).get("ref", "")})
            items.append({"id": f"h{n}", "src": "hisn", "n": n, "sort": n, "c": ch["c"], "parts": clean(it.get("parts", [])),
                          "note": it.get("note", ""), "kind": it.get("kind", "dua"), "tags": it.get("tags", []),
                          "ref": re.sub(r"\s+", " ", it.get("ref_fix") or src.get(n, {}).get("ref", "")).strip(),
                          **({"audio_note": it["audio_note"]} if it.get("audio_note") else {})})
    byn = {x["n"]: x for x in items}
    for n, t in EXTRA_TAGS.items():
        byn[n]["tags"] = byn[n]["tags"] + [x for x in t if x not in byn[n]["tags"]]
    for dup, keep in MERGE.items():
        d, k = byn[dup], byn[keep]
        k.setdefault("also", []).append({"n": dup, "c": d["c"], "note": d["note"], "ref": d["ref"]})
        k["tags"] = k["tags"] + [x for x in d["tags"] if x not in k["tags"]]
        items.remove(d)
    items.sort(key=lambda x: x["sort"])
    for x in items: x.pop("sort")
    qd = []
    for verses, title, tags in QURAN_DUAS:
        parts = []
        for s, a in verses:
            v = quran(s)[a]
            parts.append({"ar": " ".join(v["w"]), "tr": " ".join(v.get("tr", [])), "de": v["de"], "rep": 1, "key": f"{s}:{a}"})
        key = f"{verses[0][0]}:{verses[0][1]}" + (f"–{verses[-1][1]}" if len(verses) > 1 else "")
        qd.append({"id": f"q{verses[0][0]}-{verses[0][1]}", "src": "quran", "title": title, "parts": parts, "tags": tags,
                   "ref": f"Koran {key}", "kind": "dua", "note": ""})
    out = {"hisn": {"title": "Hisnul Muslim (Sa'id al-Qahtani)", "chapters": sorted(chapters.values(), key=lambda c: c["c"]), "items": items},
           "quran": qd,
           "credits": "Hisnul Muslim: Arabisch, Umschrift und Quellenangaben nach sunnah.com; deutsche Bedeutung: eigene Übersetzung aus dem Arabischen, mit der englischen Fassung abgeglichen. Koran: Text Quran.com, Deutsch Bubenheim/Elyas (QuranEnc.com)."}
    with open(os.path.join(ROOT, "data", "duas", "duas.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(len(items), "Hisn-Einträge,", len(chapters), "Kapitel,", len(qd), "Koran-Duas")


if __name__ == "__main__":
    main()
