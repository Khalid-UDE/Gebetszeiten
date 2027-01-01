// Koran: Daten laden und Wiedergabe steuern (ohne Oberfläche, damit es testbar bleibt).
//
// Arten:
//  - "listen": Weiterhören – läuft Vers für Vers und von Sure zu Sure.
//  - "free":   Nur anhören – diese eine Sure, hält an ihrem Ende an.
//  Bei beiden ist der Hör-Stand immer die zuletzt gehörte Stelle.
//  - "learn":  Lernen mit eigenem Stand und Vers-Wiederholung.
// Der Stand merkt sich nur die Stelle, nie den Rezitator: weiter geht es immer mit dem gewählten.
// Eine Sure, die bis zum Ende gehört wurde, wird als „gehört“ abgehakt (von Hand änderbar).

import { lt } from "./learn-i18n.js";

// Mitlesen läuft bei allen Vers für Vers (exakt berechnete Versgrenzen, siehe tools/build_verses.py)
export const RECITERS = [
  { id: "maher", name: "Maher Al-Muaiqly" },
  { id: "yasser", name: "Yasser Al-Dosari" },
  { id: "abdulbasit", name: "Abdul Basit" },
  { id: "shuraim", name: "Ash-Shuraim" }
];
export const SURAHS = 114;
export const PAGES = 604;

const pad = n => String(n).padStart(3, "0");
const cache = new Map();
async function json(url) {
  if (!cache.has(url)) cache.set(url, fetch(url).then(r => { if (!r.ok) throw new Error(`${url}: ${r.status}`); return r.json(); }));
  try { return await cache.get(url); } catch (e) { cache.delete(url); throw e; }
}
export const loadChapters = () => json("data/quran/chapters.json");
export const loadSurah = n => json(`data/quran/s/${pad(n)}.json`);
export const CUT_LEAD_MS = 60;
export async function loadTiming(reciter, n) {
  const t = await json(`data/quran/t/${reciter}/${pad(n)}.json`);
  if (!t.prepared) {
    // Die gespeicherten Grenzen sind so geprüft, dass die Fuge zwischen zwei Versen bei (Grenze − 60 ms)
    // liegt. Hier einmal vorziehen – Mitlesen, Lernen, Springen und Duas schneiden dann alle an der Fuge.
    t.v.forEach((v, i, all) => {
      const first = v[2] && v[2][0];
      if (first) v[0] = Math.min(v[0], first[0]);
      v[0] = Math.max(0, v[0] - CUT_LEAD_MS);
      if (i > 0) all[i - 1][1] = Math.min(all[i - 1][1], v[0]);
    });
    t.prepared = true;
  }
  return t;
}

// Welcher Vers (0-basiert, -1 = Basmala/Einleitung davor) und welches Wort läuft bei ms?
export function locate(timing, ms) {
  const vs = timing.v;
  if (!vs.length || ms < vs[0][0]) return { v: -1, w: -1, after: false };
  let v = vs.findIndex(x => ms < x[1]);
  if (v < 0) v = vs.length - 1;
  if (ms < vs[v][0]) v = Math.max(0, v - 1); // in einer Lücke zwischen zwei Versen
  let w = -1;
  const words = vs[v][2];
  if (words) for (let i = 0; i < words.length; i++) if (words[i] && ms >= words[i][0]) w = i;
  const after = Boolean(words && w === words.length - 1 && words[w] && ms > words[w][1] + 300);
  // 4. Feld = Versgrenzen der Quelle unzuverlässig: dann nichts markieren
  return { v, w, after, unsure: Boolean(vs[v][3]) };
}

// Startzeit eines Verses in Sekunden. Vers 1 beginnt bei 0, damit die Basmala mitläuft.
export const verseStart = (timing, a) => (a <= 1 ? 0 : timing.v[a - 1][0] / 1000);

export function createPlayer(audio, { store, onUpdate = () => {}, setMediaSession = () => {}, onError = () => {}, onVerseDone = () => {} }) {
  // onVerseDone(mode, s, a): Vers bis zum Ende gehört – nicht bei Sprüngen
  // store(): liefert das gespeicherte Objekt (wird direkt verändert) · store.save(): sichert es
  const s = {
    session: null, timing: null, loading: false, token: 0, want: false, sleepAt: 0, sleepTimer: 0, edgeTimer: 0, loopVerse: false, counted: "",
    last: { v: -2, w: -2 }, hold: null, guard: null, raf: 0, prevMs: 0,
    alive: 0, seenT: -1, seenAt: 0, tries: 0, pauses: 0, reloadAt: 0
  };
  const q = () => store();

  const emit = () => onUpdate(snapshot());
  // Browser runden currentTime auf Mikrosekunden (16.319 → 16.318999): auf ganze ms runden,
  // sonst landet ein exakter Versanfang im vorigen Vers
  const nowMs = () => Math.round(audio.currentTime * 1000);
  function snapshot() {
    const ses = s.session;
    const pos = ses && s.timing ? locate(s.timing, nowMs()) : { v: -1, w: -1, after: false, unsure: false };
    return { session: ses ? { ...ses } : null, playing: !audio.paused, pos, sleepLeft: s.sleepAt ? Math.max(0, s.sleepAt - Date.now()) : 0, loading: s.loading,
      loop: loopState(), verses: s.timing ? s.timing.v.length : 0 };
  }

  // Metadaten abwarten – mit Zeitlimit, damit nichts ewig „lädt“
  const whenReady = () => new Promise(res => {
    if (audio.readyState >= 1) return res(true);
    const done = ok => { clearTimeout(t); audio.removeEventListener("loadedmetadata", okH); audio.removeEventListener("error", errH); res(ok); };
    const okH = () => done(true), errH = () => done(false);
    const t = setTimeout(() => done(audio.readyState >= 1), 20000);
    audio.addEventListener("loadedmetadata", okH); audio.addEventListener("error", errH);
  });

  async function open(mode, surah, ayah, autoplay = true, hold = null) {
    const token = ++s.token;
    s.loading = true;
    s.want = autoplay;
    emit();
    const reciter = q().reciter;
    let timing;
    try { timing = await loadTiming(reciter, surah); }
    catch (e) {
      if (token === s.token) { s.loading = false; s.want = false; emit(); onError(lt("qErrData")); }
      return false;
    }
    if (token !== s.token) return true; // inzwischen etwas anderes gewählt
    const prev = s.session ? { session: s.session, timing: s.timing, src: audio.src, time: audio.currentTime, hold: s.hold } : null;
    s.session = { mode, s: surah, a: Math.max(1, Math.min(ayah || 1, timing.v.length)), reciter };
    s.timing = timing;
    s.loopVerse = false; // „nur dieser Vers“ gilt nur für die laufende Wiedergabe
    s.counted = "";
    s.last = { v: -2, w: -2 };
    s.hold = hold;
    syncLoop();
    const src = new URL(timing.audio, location.href).href;
    if (audio.src !== src) audio.src = src;
    else if (audio.error || audio.networkState === 3) audio.load(); // nach Ladefehler neu versuchen
    // iOS: play() möglichst früh (noch während der Nutzeraktion) anstoßen
    if (s.want) audio.play().catch(() => {});
    const ok = await whenReady();
    if (token !== s.token) return true;
    s.loading = false;
    if (!ok) {
      s.want = false;
      if (prev && prev.src && prev.src !== audio.src) {
        // vorherige Wiedergabe wiederherstellen (pausiert), damit Leiste und Ton zusammenpassen
        s.session = prev.session; s.timing = prev.timing; s.hold = prev.hold;
        audio.src = prev.src;
        if (await whenReady()) seekTo(prev.time, s.session.a);
      }
      emit(); onError(lt("qErrAudio")); return false;
    }
    onError(null);
    seekTo(verseStart(timing, s.session.a), s.session.a);
    remember();
    setMediaSession(s.session);
    if (s.want && audio.paused) await audio.play().catch(() => {});
    emit();
    return true;
  }

  // Dauerschleife: 0 aus · 1 ganze Sure · 2 nur dieser Vers.
  // Beim Lernen wird „dieser Vers“ gemerkt (rep 0), beim Hören gilt es nur für die laufende Wiedergabe.
  const loopsVerse = () => (s.session?.mode === "learn" ? q().rep === 0 : s.loopVerse);
  const loopState = () => (loopsVerse() ? 2 : q().repSurah ? 1 : 0);
  // Dauerschleife macht der Browser selbst (audio.loop): So endet die Aufnahme nie. Würde die App sie am Ende
  // neu starten, kann iOS sie bei gesperrtem Bildschirm genau dann anhalten – die Schleife bliebe zufällig stehen.
  function syncLoop() { audio.loop = Boolean(s.session) && loopState() > 0; }
  // Vers bis zum Ende gehört – in der Vers-Schleife nur beim ersten Durchgang zählen
  function verseDone(ses) {
    const k = `${ses.s}:${ses.a}`;
    if (s.counted === k) return;
    s.counted = k;
    onVerseDone(ses.mode, ses.s, ses.a);
  }

  // Kurz nach einem Sprung nicht auf einen früheren Vers zurückfallen (Safari landet manchmal knapp davor)
  function seekTo(sec, a) {
    s.guard = { a, until: Date.now() + 600 };
    audio.currentTime = sec;
    s.prevMs = sec * 1000;
  }

  // Stand sichern – nur im passenden Modus. Nach einem Rezitator-Wechsel wird der alte Stand
  // nicht überschrieben, bis die neue Wiedergabe ihn wieder erreicht hat.
  function remember() {
    const ses = s.session;
    if (!ses) return;
    if (s.hold && ses.s === s.hold.s && ses.a < s.hold.a) return;
    s.hold = null;
    if (ses.mode === "listen" || ses.mode === "free") q().listen = { s: ses.s, a: ses.a };
    else if (ses.mode === "learn") q().learn = { s: ses.s, a: ses.a };
    store.save();
  }

  function tick() {
    const ses = s.session;
    if (!ses || !s.timing || s.loading) return;
    const ms = nowMs();
    // Browser hat die Aufnahme selbst von vorn begonnen (audio.loop)
    const lastV = s.timing.v.length;
    if (audio.loop && ses.a === lastV && ms < s.prevMs - 500 && ms < s.timing.v[lastV - 1][0] - 500) {
      s.prevMs = ms;
      surahDone(ses);
      if (loopsVerse()) { seekTo(verseStart(s.timing, ses.a), ses.a); scheduleEdge(); s.last = { v: -2, w: -2 }; return emit(); }
      fromStart(ses);
    }
    s.prevMs = ms;
    const pos = locate(s.timing, ms);
    let vIdx = Math.max(0, pos.v);
    if (s.guard && Date.now() < s.guard.until && vIdx + 1 < s.guard.a) vIdx = s.guard.a - 1;
    // Dauerschleife „dieser Vers“: am Versende zurück an den Anfang
    if (loopsVerse() && pos.v >= 0 && !s.timing.v[ses.a - 1][3]) {
      const end = s.timing.v[ses.a - 1][1];
      const crossed = vIdx + 1 > ses.a || ms >= end - 15;
      if (crossed && vIdx + 1 >= ses.a && vIdx + 1 <= ses.a + 1) {
        verseDone(ses);
        seekTo(verseStart(s.timing, ses.a), ses.a);
        scheduleEdge();
        s.last = { v: -2, w: -2 }; // nach dem Sprung sicher neu zeichnen
        return emit();
      }
    }
    if (pos.v >= 0 && vIdx + 1 !== ses.a) {
      if (vIdx === ses.a) verseDone(ses); // regulär in den nächsten Vers übergegangen
      ses.a = vIdx + 1;
      s.counted = "";
      remember();
      setMediaSession(ses);
    }
    // Nächste Sure schon vorladen, damit es bei gesperrtem Bildschirm ohne Pause weitergeht
    if (ses.mode === "listen" && !q().repSurah && ses.s < SURAHS && audio.duration - audio.currentTime < 60) loadTiming(q().reciter, ses.s + 1).catch(() => {});
    if (pos.v !== s.last.v || pos.w !== s.last.w) { s.last = { v: pos.v, w: pos.w }; emit(); }
    checkSleep();
  }

  // Genaues Versende auch bei gesperrtem Bildschirm (timeupdate kommt nur ~4×/s)
  function scheduleEdge() {
    clearTimeout(s.edgeTimer);
    const ses = s.session;
    if (!ses || !loopsVerse() || audio.paused || !s.timing) return;
    const end = s.timing.v[ses.a - 1][1] / 1000;
    const wait = (end - audio.currentTime) / (audio.playbackRate || 1) * 1000 - 10;
    if (wait > 0) s.edgeTimer = setTimeout(() => { tick(); scheduleEdge(); }, wait);
  }

  // Bei sichtbarer Seite flüssig mitlesen (timeupdate allein hinkt bis 250 ms hinterher)
  function frame() {
    tick();
    if (!audio.paused && typeof requestAnimationFrame === "function") s.raf = requestAnimationFrame(frame);
  }

  async function ended() {
    const ses = s.session;
    if (!ses) return;
    surahDone(ses);
    if (loopsVerse() && !s.timing.v[ses.a - 1][3]) {
      seekTo(verseStart(s.timing, ses.a), ses.a);
      return audio.play().catch(() => {});
    }
    if (q().repSurah) return loopSurah();
    if (ses.mode !== "listen") { s.want = false; emit(); return; }
    // Weiterhören: mit der nächsten Sure weiter
    if (ses.s < SURAHS) await open(ses.mode, ses.s + 1, 1);
    else { s.want = false; q().listen = { s: 1, a: 1, done: true }; store.save(); emit(); }
  }

  // Letzter Vers der Sure zu Ende; beim Hören die Sure abhaken
  function surahDone(ses) {
    verseDone(ses);
    if (ses.mode !== "learn") { (q().heard ||= {})[ses.s] = Date.now(); store.save(); }
  }

  // Sure beginnt in der Dauerschleife wieder bei Vers 1 (mit Basmala)
  function fromStart(ses) {
    ses.a = 1;
    s.hold = s.guard = null;
    s.counted = "";
    s.last = { v: -2, w: -2 };
    remember(); setMediaSession(ses);
    emit();
  }
  // Nur falls der Browser nicht selbst wiederholt hat (z. B. Schleife im Moment des Endes eingeschaltet)
  function loopSurah() {
    fromStart(s.session);
    seekTo(0, 1);
    s.want = true;
    return audio.play().catch(() => {});
  }

  // Absicherung, solange gehört werden soll (s.want): bleibt der Ton von selbst stehen, geht es weiter.
  //  - an der Nahtstelle der Dauerschleife angehalten → wieder abspielen
  //  - Ladefehler oder 15 s kein Fortschritt (Funkloch) → neu laden, ab Anfang des Verses
  // Eine Pause mitten im Vers (Anruf, Kopfhörer abgezogen) bleibt eine Pause.
  const STALL_MS = 15000, RETRY_MS = 3000, MAX_TRIES = 200; // Laden: alle 3 s, höchstens etwa 10 min
  function keepAlive() {
    if (!s.want || !s.session) { clearInterval(s.alive); s.alive = 0; return; }
    if (s.loading) return;
    const t = audio.currentTime, now = Date.now();
    if (!audio.paused && t !== s.seenT && !audio.error) { s.seenT = t; s.seenAt = now; s.tries = 0; return; }
    if (s.tries >= MAX_TRIES) return;
    if (audio.error ? now - s.reloadAt >= RETRY_MS : !audio.paused && now - s.seenAt > STALL_MS) {
      s.tries++; s.seenAt = s.reloadAt = now;
      reload();
    } else resumeSeam();
  }
  function resumeSeam() {
    const t = audio.currentTime, seam = t < 1.5 || t > audio.duration - 1.5;
    if (!s.want || !s.session || s.loading || audio.error || !audio.paused || audio.ended || !loopState() || !seam || s.tries >= MAX_TRIES) return;
    s.tries++;
    audio.play().catch(() => {});
  }
  async function reload() {
    const ses = s.session, loopVerse = s.loopVerse, pauses = s.pauses;
    audio.load();
    const p = open(ses.mode, ses.s, ses.a, true, s.hold), token = s.token;
    const ok = await p;
    if (token !== s.token) return; // inzwischen etwas anderes gewählt
    s.loopVerse = loopVerse; syncLoop(); scheduleEdge();
    if (!ok && s.session && s.pauses === pauses) s.want = true; // noch kein Netz: weiter versuchen
    if (s.want) watchAlive();
    emit();
  }
  function watchAlive() {
    s.seenAt = Date.now();
    if (!s.alive) { s.alive = setInterval(keepAlive, 1000); s.alive.unref?.(); }
  }

  function checkSleep() {
    if (s.sleepAt && Date.now() >= s.sleepAt) {
      s.sleepAt = 0; clearInterval(s.sleepTimer);
      s.want = false;
      audio.pause();
      emit();
    }
  }

  audio.addEventListener("timeupdate", tick);
  audio.addEventListener("seeked", () => { tick(); scheduleEdge(); });
  audio.addEventListener("play", () => { watchAlive(); scheduleEdge(); cancelRaf(); frame(); emit(); });
  audio.addEventListener("pause", () => { clearTimeout(s.edgeTimer); cancelRaf(); emit(); resumeSeam(); });
  audio.addEventListener("ended", ended);
  function cancelRaf() { if (s.raf && typeof cancelAnimationFrame === "function") cancelAnimationFrame(s.raf); s.raf = 0; }

  // Nach einem Ladefehler neu laden statt stumm play() zu rufen
  const play = () => {
    const ses = s.session;
    s.want = true; s.tries = 0;
    if (ses && (audio.error || audio.networkState === 3)) return reload();
    return audio.play().catch(() => {});
  };

  // iOS gibt Ton nur frei, wenn play() direkt in der Tipp-Aktion kommt. Danach dürfen Laden und
  // Weiterschalten auch später (nach Netzwerk-Warten) abspielen.
  let primed = false;
  const SILENT = "data:audio/mpeg;base64,SUQzBAAAAAAAI1RTU0UAAAAPAAADTGF2ZjYwLjE2LjEwMAAAAAAAAAAAAAAA//NwwAAAAAAAAAAAAEluZm8AAAAPAAAABgAAAykAWlpaWlpaWlpaWlpaWlpaWnt7e3t7e3t7e3t7e3t7e3t7nJycnJycnJycnJycnJycnL29vb29vb29vb29vb29vb293t7e3t7e3t7e3t7e3t7e3t7/////////////////////AAAAAExhdmM2MC4zMQAAAAAAAAAAAAAAACQCowAAAAAAAAMpso+sIAAAAAAAAAAAAAAAAAD/80DEAAAAA0gAAAAATEFNRTMuMTAwVVVVVVVVVVVVVUxBTUUzLjEwMFVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVf/zQsRbAAADSAAAAABVVVVVVVVVVVVVVVVVVVVVVVVVVUxBTUUzLjEwMFVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVf/zQMSkAAADSAAAAABVVVVVVVVVVVVVVVVVVVVVVVVVTEFNRTMuMTAwVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVV//NCxKMAAANIAAAAAFVVVVVVVVVVVVVVVVVVVVVVVVVVTEFNRTMuMTAwVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVV//NAxKQAAANIAAAAAFVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVX/80LEowAAA0gAAAAAVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVVU=";
  function prime() {
    if (primed || !audio.paused || audio.src) return;
    primed = true;
    audio.src = SILENT;
    audio.play().catch(() => {});
  }

  return {
    snapshot,
    tick,
    prime,
    get session() { return s.session; },
    // läuft oder soll laufen – auch im kurzen „pausiert“ zwischen zwei Suren
    get active() { return s.want || !audio.paused; },
    get timing() { return s.timing; },
    // Fortlaufend weiterhören ab dem gespeicherten Hör-Stand
    resume: () => { const l = q().listen || { s: 1, a: 1 }; return open("listen", l.s, l.a); },
    listenFrom: (surah, ayah) => open("listen", surah, ayah),
    free: (surah, ayah = 1) => open("free", surah, ayah),
    learn: (surah, ayah = 1) => open("learn", surah, ayah),
    toggle() {
      if (!s.session) return this.resume();
      if (audio.paused) return play();
      s.pauses++; s.want = false; audio.pause();
    },
    pause: () => { s.pauses++; s.want = false; audio.pause(); },
    // Zu einem Vers der laufenden Sure springen (bewusste Wahl: Stand folgt sofort)
    seekVerse(a) {
      if (!s.session || !s.timing || s.loading) return;
      s.hold = null;
      s.session.a = Math.max(1, Math.min(a, s.timing.v.length));
      s.counted = "";
      seekTo(verseStart(s.timing, s.session.a), s.session.a);
      remember(); setMediaSession(s.session);
      if (audio.paused) play();
      emit();
    },
    seekWord(a, w) {
      if (!s.session || !s.timing || s.loading) return;
      const t = s.timing.v[a - 1]?.[2]?.[w];
      if (!t) return this.seekVerse(a);
      s.hold = null;
      s.session.a = a; s.counted = "";
      seekTo(t[0] / 1000, a);
      remember(); setMediaSession(s.session);
      if (audio.paused) play();
      emit();
    },
    next() { if (s.session && s.timing && !s.loading) { if (s.session.a < s.timing.v.length) this.seekVerse(s.session.a + 1); else if (s.session.mode !== "learn" && s.session.s < SURAHS) open(s.session.mode, s.session.s + 1, 1); } },
    prev() { if (s.session && !s.loading) this.seekVerse(s.session.a - 1); },
    // Rezitator wechseln: laufende Sure startet mit der neuen Stimme von vorn (nie gemischte Stimmen).
    // Der gespeicherte Stand bleibt dabei erhalten, bis die Wiedergabe ihn wieder erreicht.
    async setReciter(id) {
      if (q().reciter === id) return;
      const ses = s.session, keepPlaying = s.want || !audio.paused, before = q().reciter;
      q().reciter = id; store.save();
      if (!ses) return emit();
      const stored = ses.mode === "learn" ? q().learn : q().listen;
      const hold = stored && stored.s === ses.s ? { s: stored.s, a: stored.a } : null;
      if (!(await open(ses.mode, ses.s, 1, keepPlaying, hold)) && q().reciter === id) {
        q().reciter = before; store.save(); emit(); // Wechsel fehlgeschlagen: alter Rezitator bleibt
      }
    },
    // Ein Tipp weiter: aus → ganze Sure → nur dieser Vers → aus. Rückgabe: neuer Zustand
    cycleLoop() {
      const next = (loopState() + 1) % 3;
      q().repSurah = next === 1;
      if (s.session?.mode === "learn") q().rep = next === 2 ? 0 : 1;
      else s.loopVerse = next === 2;
      syncLoop(); store.save(); scheduleEdge(); emit();
      return next;
    },
    sleep(minutes) {
      clearInterval(s.sleepTimer);
      s.sleepAt = minutes ? Date.now() + minutes * 60e3 : 0;
      if (minutes) s.sleepTimer = setInterval(() => { checkSleep(); emit(); }, 1000);
      emit();
    },
    stop() { s.want = false; audio.pause(); s.session = null; s.timing = null; syncLoop(); emit(); }
  };
}
