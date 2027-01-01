import test from "node:test";
import assert from "node:assert/strict";
import { completeSurah, creditFirstMark, logPage, logActivity, logOnce, streak, dayKey, activity, dayDone } from "../js/activity.js";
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
  const at = (d, h, m = 0) => new Date(2027, 0, d, h, m);
  const st = {};
  assert.equal(logPage(st, undefined, 6, at(1, 9)), 6, "erstes Lesezeichen auf Seite 6 = 6 Seiten");
  assert.equal(logPage(st, 6, 10, at(1, 10)), 10);
  assert.equal(logPage(st, 10, 20, at(2, 9)), 10, "10 → 20 heißt 10 Seiten");
  assert.equal(logPage(st, 20, 300, at(2, 10)), 290); // zu weit hinten getippt …
  assert.equal(logPage(st, 300, 25, at(2, 10, 1)), 15, "… und berichtigt");
  assert.equal(st.activity.log["2027-01-01"].r, 10, "gestern bleibt");
  // vertippt nach vorn und gleich berichtigt: kein Sprung
  assert.equal(logPage(st, 25, 3, at(3, 9)), 0);
  assert.equal(logPage(st, 3, 2, at(3, 9, 1)), 0);
  assert.equal(logPage(st, 2, 30, at(3, 9, 2)), 5);
  // bewusst zurück: ab dort zählt es neu
  assert.equal(logPage(st, 30, 601, at(4, 9)), 571);
  assert.equal(logPage(st, 601, 6, at(5, 9)), 0);
  assert.equal(logPage(st, 6, 16, at(5, 9, 40)), 10);
  assert.equal(logPage(st, 16, 18, at(5, 12)), 12);
  // zuerst bei Al-Fil probiert, dann auf Seite 6 gesetzt
  const k = {}; logPage(k, undefined, 601, at(1, 9));
  assert.equal(logPage(k, 601, 6, at(1, 9, 5)), 6);
  // Koran zu Ende, neuer Durchgang
  const e = {}; assert.equal(logPage(e, 600, 604, at(1, 9)), 4);
  assert.equal(logPage(e, 604, 1, at(1, 10)), 5);
  assert.equal(logPage(e, 1, 6, at(1, 11)), 10);
});

test("Gelesene Seiten: alter Stand ohne gezählte Seite wird einmal nachgetragen", () => {
  const t = new Date(2027, 0, 1, 15).getTime();
  for (const r0 of [6, 601]) { // erstes Lesezeichen direkt auf 6 – oder vorher auf 601
    const st = { activity: { log: { "2027-01-01": { qh: 20, r0, r: 0 } } } };
    assert.equal(creditFirstMark(st, { s: 2, a: 30, p: 6, t }), true);
    assert.equal(st.activity.log["2027-01-01"].r, 6);
    assert.equal(st.activity.log["2027-01-01"].qh, 20);
    assert.equal(creditFirstMark(st, { s: 2, a: 30, p: 6, t }), false, "nur einmal");
    assert.equal(logPage(st, 6, 9, new Date(2027, 0, 1, 16)), 9);
  }
  assert.equal(creditFirstMark({}, null), false);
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
