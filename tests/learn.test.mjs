import test from "node:test";
import assert from "node:assert/strict";
import { completeSurah, logPage, logActivity, logOnce, streak, dayKey, activity, dayDone } from "../js/activity.js";
import { canon, scoreHadith, normAr, normLat } from "../js/hadith.js";
import { verseLabel } from "../js/wunder.js";

const day = (y, m, d) => new Date(y, m - 1, d, 12);

test("Tagesziele: Zähler, einmal pro Sache, Serie", () => {
  const st = {};
  const a = activity(st);
  a.goals = { qh: 2, ql: 0, h: 1, d: 1 };
  logActivity(st, "qh", 1, day(2026, 11, 28));
  logActivity(st, "qh", 1, day(2026, 11, 28)); // Ziel erreicht
  logOnce(st, "h", "b1", day(2026, 11, 29));
  logOnce(st, "h", "b1", day(2026, 11, 29)); // derselbe Hadith zählt nicht doppelt
  assert.equal(a.log["2026-11-29"].h, 1);
  logOnce(st, "d", "h15", day(2026, 11, 30));
  assert.equal(streak(a, day(2026, 11, 30)), 3);
  assert.equal(streak(a, day(2026, 12, 1)), 3, "heute noch offen: Serie bleibt");
  assert.equal(streak(a, day(2026, 12, 2)), 0, "ein Tag ausgelassen: Serie weg");
  assert.equal(dayDone(a, "2026-11-27"), false);
  a.goals.qh = 0; // ausgeschaltetes Ziel zählt nicht
  logActivity(st, "qh", 5, day(2026, 11, 27));
  assert.equal(dayDone(a, "2026-11-27"), false);
  assert.equal(dayKey(day(2026, 1, 5)), "2026-01-05");
});

test("Hadith-Tracker: Nebenketten, Wiederholungen, gemeinsame Hadithe nur einmal", () => {
  assert.equal(canon("bukhari", { id: "b1" }), "b1");
  assert.equal(canon("bukhari", { id: "b54", rep: "b1" }), "b1");
  assert.equal(canon("muslim", { id: "m1907a", agreed: "b1" }), "b1");
  const main = { id: "m8a", agreed: "b50" };
  assert.equal(canon("muslim", { id: "m8b", of: "m8a" }, main), "b50");
  assert.equal(canon("muslim", { id: "m9b", of: "m9a" }, { id: "m9a" }), "m9a");
});

test("Hadith-Suche: Deutsch findet englische Quelle, alle Wörter nötig", () => {
  const e = { de: "", en: normLat("Narrated 'Umar: The reward of deeds depends upon the intentions"), ar: normAr("إِنَّمَا الأَعْمَالُ بِالنِّيَّاتِ") };
  assert.ok(scoreHadith(e, "Absicht") > 0);
  assert.ok(scoreHadith(e, "Taten Absicht") > 0);
  assert.equal(scoreHadith(e, "Absicht Fasten"), 0);
  assert.ok(scoreHadith(e, "الأعمال") > 0);
  assert.equal(normAr("إِنَّمَا"), "انما");
});

test("Wunder: Versangaben zusammengefasst", () => {
  assert.equal(verseLabel([[30, 2], [30, 3], [30, 4]]), "30:2–4");
  assert.equal(verseLabel([[23, 12], [23, 14], [51, 47]]), "23:12, 23:14, 51:47");
});

test("Hadith-Suche: Arabisch nur im Arabischen, keine Leer-Treffer", () => {
  const e = { de: "", en: "narrated umar", ar: normAr("إِنَّمَا الأَعْمَالُ بِالنِّيَّاتِ") };
  assert.equal(scoreHadith(e, "الصيام"), 0);
  assert.ok(scoreHadith(e, "الاعمال بالنيات") > 0);
  assert.equal(scoreHadith(e, "?!"), 0);
});

test("Gelesene Seiten: Abstand des Lesezeichens, Tageswert korrigiert sich selbst", () => {
  const st = {}, d1 = day(2027, 1, 1), d2 = day(2027, 1, 2), d3 = day(2027, 1, 3);
  assert.equal(logPage(st, undefined, 30, d1), 0, "erstes Lesezeichen ist nur der Startpunkt");
  assert.equal(logPage(st, 30, 40, d1), 10);
  assert.equal(logPage(st, 40, 45, d2), 5);
  assert.equal(logPage(st, 45, 300, d2), 260); // vertippt …
  assert.equal(logPage(st, 300, 50, d2), 10, "… und berichtigt: 40 → 50");
  assert.equal(st.activity.log["2027-01-01"].r, 10, "gestern bleibt");
  assert.equal(logPage(st, 50, 48, d3), 0, "zurück zählt nicht negativ");
  assert.equal(logPage({ activity: undefined }, 600, 604, d1), 4);
  const k = {}; logPage(k, 600, 604, d1);
  assert.equal(logPage(k, 604, 1, d1), 4, "neuer Durchgang behält den Tageswert");
  assert.equal(logPage(k, 1, 6, d1), 9);
});

test("Alle Verse abgehakt → Sure gelernt", () => {
  const q = { learned: {}, memorized: { "112:1": 5, "112:2": 9, "112:3": 7, "11:4": 1 } };
  assert.equal(completeSurah(q, 112, 4), false);
  assert.deepEqual(q.learned, {});
  q.memorized["112:4"] = 8;
  assert.equal(completeSurah(q, 112, 4), true);
  assert.deepEqual(q.learned, { 112: 9 });
  q.learned[1] = 3; // schon als gelernt markiert: bleibt, auch ohne einzelne Haken
  assert.equal(completeSurah(q, 1, 7), true);
  assert.equal(q.learned[1], 3);
});
