#!/usr/bin/env python3
"""Fügt die eigenen deutschen Hadith-Übersetzungen in die Buchdateien ein.

Eingabe: data/hadith/de_own/<coll>/<b>.json  {"<id>": {"de": "…", "hinweis": "…", "zweifel": "…", "geprueft": true}}
         hinweis = erläuternde Anmerkung, die nicht im Arabischen steht (z. B. „später aufgehoben“) – wird getrennt
         und gekennzeichnet angezeigt, nie in de vermischt
Ausgabe: data/hadith/<coll>/<b>.json – Feld de (+ de_src "eigene"); eine vorhandene Teilübersetzung
         (de_part, HadeethEnc) wird durch die vollständige eigene Übersetzung ersetzt.
Nach jedem Neubau mit tools/build_hadith.py erneut ausführen.
Nur Übersetzungen mit "geprueft": true UND "nachgeprueft": true werden übernommen (unabhängige Prüfung,
Korrekturen der Prüfung erneut unabhängig geprüft – CLAUDE.md).
"""
import glob, json, os, sys

ROOT = os.path.join(os.path.dirname(__file__), "..")


def main():
    only_checked = "--alle" not in sys.argv
    total = skipped = 0
    for f in sorted(glob.glob(os.path.join(ROOT, "data", "hadith", "de_own", "*", "*.json"))):
        coll = os.path.basename(os.path.dirname(f))
        b = os.path.basename(f)
        tr = json.load(open(f, encoding="utf-8"))
        bp = os.path.join(ROOT, "data", "hadith", coll, b)
        book = json.load(open(bp, encoding="utf-8"))
        ids = {h["id"]: h for h in book["h"]}
        for hid, t in tr.items():
            h = ids.get(hid)
            if h is None:
                raise SystemExit(f"{coll}/{b}: unbekannte ID {hid}")
            # nur übernehmen, was geprüft UND nachgeprüft ist (Korrekturen der Prüfer erneut geprüft, CLAUDE.md)
            if only_checked and not (t.get("geprueft") and t.get("nachgeprueft")):
                skipped += 1
                continue
            if not t.get("de", "").strip():
                raise SystemExit(f"{coll}/{b}: leere Übersetzung {hid}")
            if h.get("de") and not h.get("de_part") and h.get("de_src") == "HadeethEnc":
                continue  # vollständige HadeethEnc-Übersetzung hat Vorrang
            h["de"] = t["de"].strip()
            h["de_src"] = "eigene"
            if t.get("hinweis", "").strip():  # Anmerkung, die nicht im Arabischen steht – getrennt angezeigt
                h["de_note"] = t["hinweis"].strip()
            for k in ("de_part", "de_id"):
                h.pop(k, None)
            total += 1
        with open(bp, "w", encoding="utf-8") as o:
            json.dump(book, o, ensure_ascii=False, separators=(",", ":"))
    print(total, "eigene Übersetzungen eingefügt,", skipped, "noch ungeprüft übersprungen")
    apply_typo_fixes()


def apply_typo_fixes():
    """Offensichtliche Tippfehler in übernommenen Übersetzungen (z. B. HadeethEnc) – dokumentiert in
    data/hadith/de_fixes.json [{id, alt, neu, grund}]; idempotent."""
    p = os.path.join(ROOT, "data", "hadith", "de_fixes.json")
    if not os.path.exists(p):
        return
    fixes = {}
    for f in json.load(open(p, encoding="utf-8")):
        fixes.setdefault(f["id"], []).append(f)
    done = 0
    for bp in sorted(glob.glob(os.path.join(ROOT, "data", "hadith", "*", "*.json"))):
        if os.sep + "de_own" + os.sep in bp:
            continue
        book = json.load(open(bp, encoding="utf-8"))
        changed = False
        for h in book["h"]:
            for f in fixes.get(h["id"], []):
                c = h.get("de", "").count(f["alt"])
                if c == 0 and f["neu"] in h.get("de", ""):
                    continue
                if c != 1:
                    raise SystemExit(f"{h['id']}: „{f['alt']}“ kommt {c}× vor")
                h["de"] = h["de"].replace(f["alt"], f["neu"]); changed = True; done += 1
        if changed:
            with open(bp, "w", encoding="utf-8") as o:
                json.dump(book, o, ensure_ascii=False, separators=(",", ":"))
    print(done, "Tippfehler in Hadith-Übersetzungen korrigiert")


if __name__ == "__main__":
    main()
