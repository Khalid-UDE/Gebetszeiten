#!/usr/bin/env python3
"""Korrigiert offensichtliche Tippfehler der deutschen Koran-Übersetzung (Bubenheim/Elyas, QuranEnc).

Auf Wunsch des Projektinhabers werden offensichtliche Tippfehler der Quelle behoben – jede Korrektur steht
nachvollziehbar in data/quran/de_fixes.json (Sure, Vers, alt, neu, Grund). Rechtschreibung der Quelle
(z. B. „gewiß“) ist kein Tippfehler und bleibt.
Wird von tools/build_quran.py nach dem Laden der Übersetzung aufgerufen; einzeln aufrufbar für die
vorhandenen Dateien (idempotent).
"""
import json, os

ROOT = os.path.join(os.path.dirname(__file__), "..")
FIXES = os.path.join(ROOT, "data", "quran", "de_fixes.json")


def fixes_for(n):
    return [f for f in json.load(open(FIXES, encoding="utf-8")) if f["s"] == n]


def apply(n, verses):
    """verses: Liste {a, de}. Gibt Anzahl angewandter Korrekturen zurück."""
    by_a = {v["a"]: v for v in verses}
    done = 0
    for f in fixes_for(n):
        v = by_a[f["a"]]
        c = v["de"].count(f["alt"])
        if c == 0 and f["neu"] in v["de"]:
            continue  # schon korrigiert
        if c != 1:
            raise SystemExit(f"{n}:{f['a']}: „{f['alt']}“ kommt {c}× vor – Korrektur nicht eindeutig")
        v["de"] = v["de"].replace(f["alt"], f["neu"])
        done += 1
    return done


def main():
    total = 0
    for n in sorted({f["s"] for f in json.load(open(FIXES, encoding="utf-8"))}):
        p = os.path.join(ROOT, "data", "quran", "s", f"{n:03d}.json")
        d = json.load(open(p, encoding="utf-8"))
        k = apply(n, d["v"])
        if k:
            with open(p, "w", encoding="utf-8") as o:
                json.dump(d, o, ensure_ascii=False, separators=(",", ":"))
        total += k
    print(total, "Korrekturen angewandt")


if __name__ == "__main__":
    main()
