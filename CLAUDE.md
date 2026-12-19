# Gebetszeiten – Arbeitsregeln

## Merksatz (vom Projektinhaber, verbindlich)
Bei religiösen Inhalten dürfen keine Fehler passieren. Koran, Hadith, Duas, Übersetzungen, Quellenangaben,
Gebetszeiten und Qibla werden nach jeder Änderung von **mindestens einem unabhängigen Subagenten** gegen eine
zweite Quelle geprüft, bevor etwas veröffentlicht wird. Gefundene Fehler werden behoben und erneut geprüft.

## Quellen (nur diese, Texte unverändert übernehmen)
Ausnahme (Entscheidung des Projektinhabers): offensichtliche Tippfehler werden korrigiert und dokumentiert –
Koran Deutsch in data/quran/de_fixes.json (tools/apply_de_fixes.py), Hadith-Übersetzungen in
data/hadith/de_fixes.json (tools/merge_hadith_de.py). Alte Rechtschreibung der Quelle (gewiß, daß) bleibt.
- Koran Arabisch: Uthmani-Text (Tanzil / Quran.com, King-Fahd-Komplex). Zweitquelle zum Abgleich jeweils die andere.
- Koran Deutsch: Bubenheim/Elyas über QuranEnc (Quelle nennen, nicht verändern, neueste Fassung).
- Rezitation: mp3quran.net (Audio + Ausgangszeiten), EveryAyah.com (Einzelverse); Versgrenzen werden mit
  tools/build_verses.py exakt berechnet (Abgleich mit EveryAyah bzw. MMS-Gegenprobe), auch für Maher (mp3quran r1;
  die alten aus EveryAyah zusammengefügten Maher-Dateien von tools/build_maher.py sind zu knapp geschnitten).
  Mitlesen einheitlich Vers für Vers. Quran.com-Wortzeitstempel sind unzuverlässig und werden nicht mehr genutzt.
- Dua-Aufnahmen: hisnmuslim.com (gelesen von Hamad Ad-Duraihim); Koran-Duas: am Stück aus der durchgehenden
  Aufnahme des gewählten Rezitators (geprüfte Versgrenzen), keine EveryAyah-Einzelverse aneinanderreihen (abgehackt).
- Hadith: Sahih al-Bukhari, Sahih Muslim (Arabisch + Englisch); deutsche Übersetzung von HadeethEnc, wo vorhanden,
  sonst eigene Übersetzung aus dem Arabischen, gegen das Englische geprüft und als solche gekennzeichnet.
  Zitiert wird mit Hadith-Nummer, nicht mit Seitenzahl.
- Duas: Hisnul Muslim + Duas aus dem Koran, jeweils Arabisch · Transliteration · Deutsch · Quelle.
- Umstrittene Deutungen (z. B. „Wunder des Korans“) als umstritten kennzeichnen.

## Geplante Arbeit (Reihenfolge)
1. Koran hören + mitlesen (4 Rezitatoren: Yasser Al-Dosari, Maher Al-Muaiqly, Abdul Basit, Ash-Shuraim –
   Alafasy und As-Sudais auf Wunsch des Projektinhabers entfernt), Lesefortschritt (604 Seiten, auch fürs gedruckte Buch), Suren-Tracker.
2. Duas & Alltagssätze mit schlauer Suche und Lern-Tracker.
3. Hadithe (Bukhari, Muslim) nach Büchern/Kapiteln, schlaue Suche, Lese-Tracker.
4. Wunder des Korans (mit Vers, Erklärung, Kennzeichnung umstritten/verbreitet).
Neuer Tab „Lernen“ (Bereiche Heute · Koran · Hadithe · Duas), Design wie die bestehende App.

## Später (geplant, noch nicht umsetzen)
- Koran-Übersetzung in weiteren Sprachen (z. B. Englisch Saheeh International, Türkisch, Bosnisch, Albanisch
  über QuranEnc), angezeigt je nach App-Sprache.
- Hadith/Dua des Tages (Idee: „Ziehen ohne Zurücklegen“).
