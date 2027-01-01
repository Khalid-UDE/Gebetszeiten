import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { locate, verseStart, createPlayer } from "../js/quran.js";

const T = { audio: "a.mp3", v: [[1000, 3000, [[1000, 2000], [2000, 2900]]], [3000, 5000, [[3100, 4000], [4000, 4800]]], [5200, 8000, null]] };

test("locate: Basmala, Wörter, Lücke, Nachklang", () => {
  assert.deepEqual(locate(T, 500), { v: -1, w: -1, after: false });
  assert.equal(locate(T, 1500).w, 0);
  assert.equal(locate(T, 2500).w, 1);
  assert.equal(locate(T, 3050).v, 1);
  assert.equal(locate(T, 3050).w, -1);
  assert.equal(locate(T, 5100).v, 1, "Lücke zwischen Versen gehört zum vorigen");
  assert.equal(locate(T, 4800 + 400).after, false, "Lücke: kein Nachklang über Versgrenze");
  assert.equal(locate(T, 7000).v, 2);
  assert.equal(locate(T, 9999).v, 2);
});

test("verseStart: Vers 1 bei 0 (mit Basmala)", () => {
  assert.equal(verseStart(T, 1), 0);
  assert.equal(verseStart(T, 3), 5.2);
});

// Minimaler Audio-Ersatz
function fakeAudio() {
  const ls = {};
  return {
    src: "", currentTime: 0, paused: true, duration: 100, playbackRate: 1,
    addEventListener(e, f) { (ls[e] ||= []).push(f); },
    removeEventListener(e, f) { ls[e] = (ls[e] || []).filter(x => x !== f); },
    fire(e) { (ls[e] || []).slice().forEach(f => f()); },
    play() { this.paused = false; this.fire("play"); return Promise.resolve(); },
    pause() { this.paused = true; this.fire("pause"); },
    set srcSet(v) { this.src = v; }
  };
}

function setup(opts = {}) {
  globalThis.location = { href: "http://x/" };
  globalThis.fetch = async url => ({ ok: true, json: async () => JSON.parse(JSON.stringify({ audio: `${url}.mp3`, v: T.v })) });
  const audio = fakeAudio();
  // Neue Quelle → Metadaten sofort „geladen“
  let src = "";
  Object.defineProperty(audio, "src", { get: () => src, set: v => { src = v; audio.readyState = 0; queueMicrotask(() => { audio.readyState = 1; audio.fire("loadedmetadata"); }); } });
  const data = { reciter: "yasser", listen: { s: 2, a: 22 }, learn: { s: 112, a: 1 }, rep: 1 };
  const store = () => data;
  store.save = () => {};
  const player = createPlayer(audio, { store, ...opts });
  return { audio, data, player };
}

test("Hör-Stand ist immer die zuletzt gehörte Stelle – Lern-Stand bleibt", async () => {
  const { audio, data, player } = setup();
  await player.free(55, 1);
  audio.currentTime = 6; audio.fire("timeupdate");
  assert.equal(player.session.a, 3);
  assert.deepEqual(data.listen, { s: 55, a: 3 });
  assert.deepEqual(data.learn, { s: 112, a: 1 });
});

test("Ende einer Sure hakt sie als gehört ab; Nur anhören hält an", async () => {
  const { audio, data, player } = setup();
  await player.free(112, 4);
  audio.fire("ended");
  await new Promise(r => setTimeout(r, 0));
  assert.ok(data.heard[112]);
  assert.equal(player.session.s, 112, "Nur anhören: keine nächste Sure");
  await player.listenFrom(113, 5);
  audio.fire("ended");
  await new Promise(r => setTimeout(r, 0));
  assert.ok(data.heard[113]);
  assert.equal(player.session.s, 114, "Weiterhören: nächste Sure");
});

test("Weiterhören startet am Stand – mit dem aktuell gewählten Rezitator", async () => {
  const { audio, data, player } = setup();
  data.reciter = "maher";
  await player.resume();
  assert.equal(player.session.s, 2);
  assert.equal(player.session.reciter, "maher");
  assert.ok(audio.src.includes("/maher/"));
});

test("Hören speichert den Stand beim Versewechsel, Lernen hat eigenen Stand", async () => {
  const { audio, data, player } = setup();
  await player.listenFrom(2, 1);
  audio.currentTime = 4; audio.fire("timeupdate");
  assert.deepEqual(data.listen, { s: 2, a: 2 });
  await player.learn(112, 1);
  audio.currentTime = 6; audio.fire("timeupdate");
  assert.deepEqual(data.learn, { s: 112, a: 3 });
  assert.deepEqual(data.listen, { s: 2, a: 2 });  player.stop();
});

test("Rezitator wechseln startet die Sure von vorn", async () => {
  const { audio, data, player } = setup();
  await player.free(55, 3);
  await player.setReciter("abdulbasit");
  assert.equal(player.session.a, 1);
  assert.equal(audio.currentTime, 0);
  assert.equal(data.reciter, "abdulbasit");
});

test("Lernen: Vers in Dauerschleife bleibt, ohne geht es weiter; gezählt wird nur einmal", async () => {
  const done = [];
  const { audio, data, player } = setup({ onVerseDone: (m, s, a) => done.push(a) });
  data.rep = 0;
  await player.learn(112, 1);
  for (let i = 0; i < 4; i++) { audio.currentTime = 2.99; audio.fire("timeupdate"); assert.equal(audio.currentTime, 0); }
  assert.deepEqual(done, [1]);
  assert.equal(player.cycleLoop(), 0);
  audio.currentTime = 3.2; audio.fire("timeupdate");
  assert.equal(player.session.a, 2);
  assert.deepEqual(done, [1], "nicht doppelt");
  player.stop();
});

test("Am Ende einer Sure geht fortlaufendes Hören in die nächste", async () => {
  const { audio, data, player } = setup();
  await player.listenFrom(112, 3);
  audio.fire("ended");
  await new Promise(r => setTimeout(r, 0));
  assert.equal(player.session.s, 113);
  assert.deepEqual(data.listen, { s: 113, a: 1 });
});

test("Koran-Daten: 114 Suren, 6236 Verse", () => {
  const ch = JSON.parse(readFileSync(new URL("../data/quran/chapters.json", import.meta.url)));
  assert.equal(ch.length, 114);
  assert.equal(ch.reduce((a, c) => a + c.verses, 0), 6236);
});

test("Unzuverlässiger Vers: locate meldet es, Lernen wiederholt dort nicht", async () => {
  const U = { audio: "a.mp3", v: [[1000, 3000, null, 1], [3000, 5000, null]] };
  assert.equal(locate(U, 2000).unsure, true);
  assert.equal(locate(U, 4000).unsure, false);
});

test("loadTiming: Grenzen einmal 60 ms vorziehen (Schnitt an der Fuge), Ende der Sure bleibt", async () => {
  const orig = globalThis.fetch;
  globalThis.fetch = async () => ({ ok: true, json: async () => ({ audio: "x.mp3", v: [[30, 1000, null], [1000, 2000, null], [2000, 3000, null]] }) });
  try {
    const { loadTiming } = await import("../js/quran.js");
    const t = await loadTiming("testleser", 999);
    assert.deepEqual(t.v.map(v => v.slice(0, 2)), [[0, 940], [940, 1940], [1940, 3000]]);
    const again = await loadTiming("testleser", 999);
    assert.deepEqual(again.v.map(v => v.slice(0, 2)), [[0, 940], [940, 1940], [1940, 3000]], "nicht doppelt verschieben");
  } finally { globalThis.fetch = orig; }
});

test("Dauerschleife: ganze Sure beginnt in jedem Modus von vorn", async () => {
  const { audio, data, player } = setup();
  const end = async () => { audio.paused = true; audio.currentTime = 9; audio.fire("ended"); await new Promise(r => setTimeout(r, 0)); };
  for (const mode of ["free", "listenFrom", "learn"]) {
    data.repSurah = false;
    await player[mode](112, 3);
    assert.equal(player.cycleLoop(), 1);
    for (let i = 0; i < 3; i++) {
      await end();
      assert.equal(player.session.s, 112, `${mode}: gleiche Sure`);
      assert.equal(player.session.a, 1, `${mode}: ab Vers 1`);
      assert.equal(audio.currentTime, 0, `${mode}: mit Basmala`);
      assert.equal(audio.paused, false, `${mode}: läuft weiter`);
    }
  }
  data.repSurah = false;
  await player.listenFrom(112, 3);
  await end();
  assert.equal(player.session.s, 113, "ausgeschaltet: nächste Sure");
  audio.pause();
});

test("Dauerschleife-Knopf: aus → Sure → dieser Vers → aus", async () => {
  const { audio, data, player } = setup();
  await player.free(112, 2);
  assert.equal(player.snapshot().loop, 0);
  assert.equal(player.cycleLoop(), 1);
  assert.equal(data.repSurah, true);
  assert.equal(player.cycleLoop(), 2);
  assert.equal(data.repSurah, false);
  await new Promise(r => setTimeout(r, 650)); // Sprung-Schutz ablaufen lassen
  for (let i = 0; i < 4; i++) {
    audio.currentTime = 5; audio.fire("timeupdate");
    assert.equal(player.session.a, 2, "gleicher Vers");
    assert.equal(audio.currentTime, 2.94, "zurück an den Versanfang");
    audio.currentTime = 4; audio.fire("timeupdate");
  }
  player.seekVerse(3);
  audio.currentTime = 9; audio.paused = true; audio.fire("ended");
  assert.equal(audio.currentTime, 5.14, "letzter Vers wiederholt sich");
  assert.equal(audio.paused, false);
  assert.equal(player.cycleLoop(), 0);
  assert.equal(data.rep, 1, "Lern-Einstellung bleibt");
  audio.pause();
  // Lernen: „1“ entspricht ∞ je Vers
  await player.learn(112, 1);
  assert.equal(player.cycleLoop(), 1);
  assert.equal(player.cycleLoop(), 2);
  assert.equal(data.rep, 0);
  assert.equal(player.cycleLoop(), 0);
  assert.equal(data.rep, 1);
  audio.pause();
});

test("Dauerschleife Sure: der Browser wiederholt selbst – kein Ende, kein erneutes play()", async () => {
  const done = [];
  const { audio, data, player } = setup({ onVerseDone: (m, s, a) => done.push(a) });
  for (const mode of ["free", "listenFrom", "learn"]) {
    data.repSurah = true; data.heard = {};
    await player[mode](112, 3);
    assert.equal(audio.loop, true, mode);
    let plays = 0; const play = audio.play; audio.play = function () { plays++; return play.call(this); };
    for (let i = 0; i < 20; i++) {
      audio.currentTime = 7.9; audio.fire("timeupdate");
      assert.equal(player.session.a, 3);
      audio.currentTime = 0.02; audio.fire("timeupdate"); // Browser springt selbst an den Anfang
      assert.equal(player.session.a, 1, mode); assert.equal(player.session.s, 112);
    }
    assert.equal(plays, 0, "JavaScript muss nicht neu starten");
    assert.equal(Boolean(data.heard[112]), mode !== "learn", "gehört abgehakt");
    audio.play = play;
  }
  data.repSurah = false; await player.free(112, 1);
  assert.equal(audio.loop, false);
  player.stop();
});

test("Dauerschleife Vers: letzter Vers läuft weiter, auch wenn das Dateiende zuerst kommt", async () => {
  const { audio, player } = setup();
  await player.free(112, 3);
  player.cycleLoop(); player.cycleLoop();
  assert.equal(audio.loop, true);
  for (let i = 0; i < 5; i++) {
    audio.currentTime = 7.5; audio.fire("timeupdate");
    audio.currentTime = 0.01; audio.fire("timeupdate");
    assert.equal(player.session.a, 3);
    assert.equal(audio.currentTime, 5.14, "zurück an den Anfang des Verses");
  }
  player.cycleLoop();
  assert.equal(audio.loop, false);
  player.stop();
});

test("active: bleibt am Ende einer Sure wahr (kein Neuladen der App dazwischen), nach Pause falsch", async () => {
  const { audio, player } = setup();
  await player.listenFrom(112, 3);
  audio.paused = true; // am Ende der Aufnahme meldet der Browser kurz „pausiert“
  assert.equal(player.active, true);
  player.pause();
  assert.equal(player.active, false);
});

test("Absicherung: an der Nahtstelle angehalten → läuft weiter; Pause mitten im Vers bleibt", async () => {
  const { audio, data, player } = setup();
  audio.duration = 8; data.repSurah = true;
  await player.free(112, 1);
  for (const t of [7.9, 0, 0.4]) { audio.currentTime = t; audio.pause(); assert.equal(audio.paused, false, `bei ${t} s`); }
  audio.currentTime = 4; audio.pause();
  assert.equal(audio.paused, true, "Anruf/Kopfhörer mitten im Vers: bleibt pausiert");
  await audio.play(); audio.currentTime = 0.2; player.pause();
  assert.equal(audio.paused, true, "eigene Pause gilt immer");
});

test("Absicherung: Ladefehler und Stillstand laden neu, Vers-Schleife bleibt an", async t => {
  t.mock.timers.enable({ apis: ["setInterval", "Date"], now: 1e6 });
  const { audio, player } = setup();
  audio.duration = 8;
  let loads = 0; audio.load = () => { loads++; audio.error = null; audio.src = audio.src; };
  const flush = async () => { for (let i = 0; i < 5; i++) await new Promise(r => setImmediate(r)); };
  await player.free(112, 2);
  player.cycleLoop(); player.cycleLoop();
  audio.currentTime = 3.5; t.mock.timers.tick(1000);
  audio.error = { code: 2 }; t.mock.timers.tick(1000); await flush();
  assert.equal(loads, 1); assert.equal(player.session.a, 2); assert.equal(player.snapshot().loop, 2); assert.equal(audio.loop, true); assert.equal(audio.paused, false);
  audio.currentTime = 3.6; t.mock.timers.tick(1000); t.mock.timers.tick(14000); assert.equal(loads, 1, "kurzes Stocken: abwarten");
  t.mock.timers.tick(3000); await flush(); assert.equal(loads, 2, "Stillstand: neu geladen");
  player.stop();
});

test("Absicherung: im Funkloch ruhig weiter versuchen, mit Netz läuft es wieder", async t => {
  t.mock.timers.enable({ apis: ["setInterval", "Date"], now: 1e6 });
  const { audio, data, player } = setup();
  audio.duration = 8; data.repSurah = true;
  let loads = 0, netz = false;
  await player.free(112, 2);
  audio.load = () => {
    loads++; audio.error = null; audio.readyState = 0; audio.paused = true;
    setImmediate(() => { if (netz) { audio.readyState = 1; audio.fire("loadedmetadata"); } else { audio.error = { code: 4 }; audio.fire("error"); audio.fire("pause"); } });
  };
  const sek = async n => { for (let i = 0; i < n; i++) { t.mock.timers.tick(1000); for (let k = 0; k < 6; k++) await new Promise(r => setImmediate(r)); } };
  audio.error = { code: 2 };
  await sek(60);
  assert.ok(loads >= 10 && loads <= 25, `etwa alle 3 s, war ${loads}`);
  netz = true; await sek(5);
  assert.equal(audio.paused, false); assert.equal(audio.error, null); assert.equal(player.session.a, 2);
  player.stop();
});
