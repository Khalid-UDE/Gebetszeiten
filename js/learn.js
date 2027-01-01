// Tab „Lernen“ – Bereich Koran: Suren-Liste, Lese-Ansicht mit Mitlesen, Player, Stände.
import { RECITERS, SURAHS, PAGES, createPlayer, loadChapters, loadSurah } from "./quran.js";
import { initDuas } from "./duas.js";
import { ICON } from "./icons.js";
import { initHadith } from "./hadith.js";
import { initWunder } from "./wunder.js";
import { initToday } from "./today.js";
import { logActivity } from "./activity.js";
import { lt, setLearnLang, learnLang } from "./learn-i18n.js";

const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const AR = "٠١٢٣٤٥٦٧٨٩";
const arNum = n => String(n).replace(/\d/g, d => AR[d]);
const BASMALA = "بِسْمِ ٱللَّهِ ٱلرَّحْمَـٰنِ ٱلرَّحِيمِ";
const MODE = { listen: "qModeListen", free: "qModeFree", learn: "qModeLearn" };
const modeName = m => (MODE[m] ? lt(MODE[m]) : "");
const SLEEP = [15, 30, 45, 60];
const LOOP_TEXT = ["qLoopOff", "qLoopSurah", "qLoopVerse"];


export function initLearn({ getStore, save, showTab = () => {}, isShown = () => true, getLang = () => "std", locale = () => "de-DE" }) {
  setLearnLang(getLang()); // vor dem ersten Text der Leiste
  const store = () => {
    const st = getStore();
    st.quran ||= {};
    const q = st.quran;
    if (!RECITERS.some(r => r.id === q.reciter)) q.reciter = RECITERS[0].id; // Standard: Maher; auch für entfernte Rezitatoren (Alafasy, As-Sudais)
    q.listen ||= { s: 1, a: 1 };
    q.learn ||= { s: 1, a: 1 };
    q.learned ||= {};
    q.heard ||= {};
    q.page ||= 0;
    q.showDe ??= true;
    q.showTr ??= false;
    if (q.rep !== 0) q.rep = 1; // Lernen: 0 = Vers in Dauerschleife, 1 = ohne (frühere 3×/5× entfallen)
    q.mark ??= null; // Lesezeichen {s, a, t} – setzt nur der Nutzer selbst (nicht automatisch)
    q.memorized ||= {}; // Verse, die der Nutzer selbst als „sitzt“ bestätigt hat: "s:a" → Zeitpunkt
    return q;
  };
  store.save = save;

  const audio = $("qAudio");
  let lastSesS = 0;
  let chapters = [], view = { s: 0, data: null }, paintState = { s: 0, v: -2, w: -2, after: false }, userScrollAt = 0, sleepOpen = false;
  let loopNote = "", loopTimer = 0, openTok = 0, quranY = 0;
  let errorText = "", errorTimer = 0, pendingFollow = 0;

  const player = createPlayer(audio, { store, onUpdate, setMediaSession, onError, onVerseDone: countActivity });
  // Leiste einmal aufbauen; danach nur Texte/Zustände ändern (sonst gehen Tipps verloren)
  $("qbPrev").innerHTML = ICON.prev;
  $("qbNext").innerHTML = ICON.next;
  $("qbPlay").innerHTML = `<span class="ico-play">${ICON.play}</span><span class="ico-pause" hidden>${ICON.pause}</span>`;
  for (const id of ["qbLoop", "qlLoop"]) $(id).innerHTML = `<span>${ICON.loop}</span><span hidden>${ICON.loop1}</span>`;
  function renderLoop(id, loop) {
    const b = $(id);
    b.setAttribute("aria-pressed", String(loop > 0));
    b.setAttribute("aria-label", lt(LOOP_TEXT[loop]));
    b.firstElementChild.hidden = loop === 2;
    b.lastElementChild.hidden = loop !== 2;
  }
  $("qbSleep").innerHTML = `${ICON.moon}<span id="qbSleepLeft"></span>`;
  // Texte der Leiste (auch bei Sprachwechsel)
  function barTexts() {
    $("qbSleepMenu").innerHTML = SLEEP.map(m => `<button type="button" class="chip mini" data-sleep="${m}">${lt("qMin", { n: m })}</button>`).join("") +
      `<button type="button" class="chip mini" data-sleep="0">${lt("qSleepOff")}</button>`;
  }
  barTexts();
  $("qLearnCard").addEventListener("click", e => {
    const b = e.target.closest("button");
    if (!b) return;
    player.prime();
    if (b.id === "qlLoop") player.cycleLoop();
    else if (b.id === "qlPlay") player.toggle();
    else if (b.id === "qlPrev") player.prev();
    else if (b.id === "qlNext") player.next();
    else if (b.id === "qlGot" && player.session) {
      // Nutzer bestätigt: dieser Vers sitzt (auswendig)
      const q = store(), k = `${player.session.s}:${player.session.a}`;
      if (q.memorized[k]) delete q.memorized[k]; else q.memorized[k] = Date.now();
      save(); renderMode(player.snapshot()); refreshToday();
    }
  });
  // Platz unten so groß wie die Leiste, damit nichts verdeckt wird
  if ("ResizeObserver" in window) new ResizeObserver(() => document.body.style.setProperty("--qbar-h", `${$("qBar").offsetHeight}px`)).observe($("qBar"));

  function onError(msg) {
    if (!msg) { if (errorText) { errorText = ""; clearTimeout(errorTimer); renderBar(player.snapshot()); } return; }
    errorText = msg;
    clearTimeout(errorTimer);
    errorTimer = setTimeout(() => { errorText = ""; renderBar(player.snapshot()); }, 6000);
    renderBar(player.snapshot());
  }
  const chName = n => chapters[n - 1]?.name || lt("qSurahN", { n });
  const posText = (s, a) => lt("qPos", { s: chName(s), a });
  const recName = id => RECITERS.find(r => r.id === id)?.name || id;

  // ---------- Mediensteuerung (Sperrbildschirm) ----------
  function setMediaSession(ses) {
    if (!("mediaSession" in navigator) || !ses) return;
    try {
      navigator.mediaSession.metadata = new MediaMetadata({
        title: posText(ses.s, ses.a),
        artist: recName(ses.reciter),
        album: modeName(ses.mode),
        artwork: [{ src: "icons/icon-512.png", sizes: "512x512", type: "image/png" }]
      });
      const h = { play: () => { if (audio.paused) player.toggle(); }, // „Play“ vom Auto/Kopfhörer darf nie anhalten
        pause: () => player.pause(), previoustrack: () => player.prev(), nexttrack: () => player.next() };
      for (const [k, f] of Object.entries(h)) try { navigator.mediaSession.setActionHandler(k, f); } catch { /* nicht unterstützt */ }
    } catch { /* ältere Browser */ }
  }

  // ---------- Übersicht ----------
  function renderHome() {
    const q = store();
    const L = q.listen, R = q.learn;
    $("qListenPos").textContent = L.done ? lt("qAllHeard") : posText(L.s, L.a);
    $("qLearnPos").textContent = posText(R.s, R.a);
    renderMarkPos();
    $("qReciters").innerHTML = RECITERS.map(r =>
      `<button type="button" class="chip" data-reciter="${r.id}" aria-pressed="${r.id === q.reciter}">${esc(r.name)}</button>`).join("");
    $("qRecNote").textContent = lt("qRecNote");
    $("qPage").textContent = lt("pageOf", { p: q.page, t: PAGES });
    $("qPageBar").style.width = `${(q.page / PAGES) * 100}%`;
    $("qLearnedCount").textContent = lt("qHeardLearned", { h: Object.keys(q.heard).length, l: Object.keys(q.learned).length });
    renderList();
  }

  // Lesezeichen: Stand in der Übersicht
  function renderMarkPos() {
    const m = store().mark;
    $("qReadPos").textContent = m ? posText(m.s, m.a) : lt("qNoMark");
    $("qReadHint").hidden = Boolean(m);
  }
  // Lesezeichen in der Lese-Ansicht anzeigen (genau ein Vers)
  function markBookmark() {
    if (!view.data) return;
    const m = store().mark;
    $("qText").querySelectorAll(".qbm").forEach(b => {
      const a = +b.dataset.bm, on = Boolean(m && m.s === view.s && m.a === a);
      b.setAttribute("aria-pressed", String(on));
      b.setAttribute("aria-label", lt(on ? "qMarkDel" : "qMarkSet", { n: a }));
      b.innerHTML = on ? ICON.markOn : ICON.mark;
      b.closest(".qv").classList.toggle("bm", on);
    });
  }

  function renderList() {
    const q = store();
    const f = $("qFilter").value.trim().toLowerCase();
    const norm = s => s.toLowerCase().replace(/[^a-z0-9]/g, "");
    $("qList").innerHTML = chapters.filter(c => !f || String(c.n) === f || norm(c.name).includes(norm(f)) || c.ar.includes(f)).map(c =>
      `<li><button type="button" class="qrow" data-open="${c.n}">
        <span class="qn">${c.n}</span>
        <span class="qname">${esc(c.name)}<small>${lt("qVerses", { n: c.verses })}${q.heard[c.n] ? ` · <span class="ok">✓ ${lt("qIsHeard")}</span>` : ""}${q.learned[c.n] ? ` · <span class="ok">✓ ${lt("qIsLearned")}</span>` : ""}</small></span>
        <span class="qar" lang="ar">${esc(c.ar)}</span>
      </button></li>`).join("") || `<li class="empty">${lt("qNoSurah")}</li>`;
  }

  // ---------- Lese-Ansicht ----------
  async function openReader(n, focusAyah) {
    const my = ++openTok;
    const data = await loadSurah(n);
    if (my !== openTok) return; // inzwischen etwas anderes geöffnet oder verlassen
    view = { s: n, data };
    paintState = { s: n, v: -2, w: -2, after: false };
    const q = store();
    const c = chapters[n - 1];
    $("qHome").hidden = true;
    $("qReader").hidden = false;
    $("qrTitle").textContent = c.name;
    $("qrAr").textContent = c.ar;
    readerTexts();
    $("qShowDe").setAttribute("aria-pressed", String(q.showDe));
    $("qShowTr").setAttribute("aria-pressed", String(q.showTr));
    const showBasmala = c.bismillah && n !== 1;
    $("qText").innerHTML = (showBasmala ? `<p class="qbasmala" id="qBasmala" lang="ar" dir="rtl">${BASMALA}</p>` : "") +
      data.v.map(v => `<div class="qv" id="qv${v.a}" data-a="${v.a}">
        <p class="qar" lang="ar" dir="rtl">${v.w.map((w, i) => i === v.w.length - 1
          ? `<span class="qtail"><span class="w" data-w="${i}">${esc(w)}</span>&nbsp;<button type="button" class="qnum" data-verse="${v.a}" aria-label="${esc(lt("qPlayVerse", { n: v.a }))}">﴿${arNum(v.a)}﴾</button><button type="button" class="qbm" data-bm="${v.a}" aria-pressed="false"></button></span>`
          : `<span class="w" data-w="${i}">${esc(w)}</span> `).join("")}</p>
        <p class="qtr" ${q.showTr ? "" : "hidden"}>${esc((v.tr || []).join(" "))}</p>
        <p class="qde" ${q.showDe ? "" : "hidden"}><span class="qdn">${v.a}</span> ${esc(v.de)}</p>
      </div>`).join("") +
      `<p class="foot">${esc(data.de)} · <span id="qTextSrc">${esc(lt("qTextSrc"))}</span></p>`;
    window.scrollTo(0, 0);
    markBookmark();
    paint(player.snapshot());
    renderMode(player.snapshot());
    if (focusAyah > 1) document.getElementById(`qv${focusAyah}`)?.scrollIntoView({ block: "center" });
  }

  // Texte der Lese-Ansicht, die von der Sprache abhängen (auch bei Sprachwechsel)
  function readerTexts() {
    const c = chapters[view.s - 1];
    if (!c) return;
    $("qrMeta").textContent = `${lt("qVerses", { n: c.verses })} · ${lt("qPageN", { p: `${c.pages[0]}${c.pages[1] !== c.pages[0] ? "–" + c.pages[1] : ""}` })} · ${lt(c.place === "makkah" ? "qMakki" : "qMadani")}`;
    for (const [cls, n, key] of [["prev", view.s - 1, "qPrevSurah"], ["next", view.s + 1, "qNextSurah"]])
      document.querySelectorAll(`#qReader .qnav-${cls}`).forEach(b => {
        b.hidden = !chapters[n - 1]; // vor Al-Fatihah und nach An-Nas gibt es nichts
        if (b.hidden) return;
        b.dataset.open = n;
        b.querySelector("strong").textContent = chName(n);
        b.setAttribute("aria-label", `${lt(key)}: ${chName(n)}`);
      });
    markToggles();
  }

  function markToggles() {
    const q = store();
    for (const [id, m, label, tick] of [["qrHeard", q.heard, "qHeard", "qHeardTick"], ["qrLearned", q.learned, "qLearned", "qLearnedTick"]]) {
      $(id).setAttribute("aria-pressed", String(Boolean(m[view.s])));
      $(id).innerHTML = m[view.s] ? `${ICON.check} ${lt(label)}` : lt(tick);
    }
  }

  // Zurück zur Liste – dort, wo die zuletzt geöffnete Sure steht (toList = false: ganz nach oben)
  function closeReader(toList = true) {
    const from = view.s;
    openTok++;
    setTimeout(() => renderBar(player.snapshot()));
    $("qReader").hidden = true;
    $("qHome").hidden = false;
    view = { s: 0, data: null };
    if (toList) $("qFilter").value = ""; // Suche leeren, damit auch die Nachbar-Suren dastehen
    renderHome();
    window.scrollTo(0, 0);
    const row = toList && $("qList").querySelector(`[data-open="${from}"]`);
    if (row) { row.classList.add("here"); row.scrollIntoView({ block: "center" }); }
  }

  // Mitlesen: nur geänderte Wörter neu einfärben
  function paint(snap) {
    if (!view.data) return;
    const ses = snap.session;
    const active = ses && ses.s === view.s && player.timing;
    const box = $("qText");
    const target = active ? snap.pos : { v: -2, w: -1, after: false };
    const unsure = active && target.unsure;
    const byWords = false; // einheitlich Vers für Vers
    const prev = paintState;
    const jumpBack = target.v < prev.v || (target.v === prev.v && target.w < prev.w) || !active;
    if (jumpBack || prev.v < -1) box.querySelectorAll(".w.done,.w.now,.qv.now").forEach(el => el.classList.remove("done", "now"));
    $("qBasmala")?.classList.toggle("now", Boolean(active && target.v === -1 && snap.playing));
    // Basmala (eigene Zeile vor Vers 1, außer bei al-Fatiha): nach dem Rezitieren grün wie gehörte Verse
    $("qBasmala")?.classList.toggle("done", Boolean(active && target.v >= 0));
    if (active && target.v >= 0) {
      const from = jumpBack || prev.v < 0 ? 0 : prev.v;
      for (let v = from; v < target.v; v++) document.getElementById(`qv${v + 1}`)?.querySelectorAll(".w").forEach(el => { el.classList.add("done"); el.classList.remove("now"); });
      const cur = document.getElementById(`qv${target.v + 1}`);
      if (cur && unsure) {
        // Zeitstempel der Quelle hier unzuverlässig: lieber nichts markieren
        cur.querySelectorAll(".w").forEach(el => el.classList.remove("now", "done"));
      } else if (cur) {
        document.getElementById(`qv${prev.v + 1}`)?.classList.remove("now");
        cur.classList.add("now");
        const ws = cur.querySelectorAll(".w");
        if (byWords) ws.forEach((el, i) => {
          el.classList.toggle("done", i < target.w || (target.after && i === target.w));
          el.classList.toggle("now", i === target.w && !target.after);
        });
        else ws.forEach(el => { el.classList.remove("done"); el.classList.add("now"); }); // Vers für Vers: aktueller Vers gold
        if (target.v !== prev.v && snap.playing && Date.now() - userScrollAt > 5000) cur.scrollIntoView({ block: "center", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
      }
    }
    paintState = { s: view.s, v: target.v, w: target.w, after: target.after };
  }

  // ---------- Player-Leiste ----------
  // Modus der Lese-Ansicht sichtbar machen und Lern-Karte zeigen
  function renderMode(snap) {
    if (!view.data) return;
    const ses = snap.session && snap.session.s === view.s ? snap.session : null;
    const mode = ses?.mode || "";
    $("qrFree").setAttribute("aria-pressed", String(mode === "free"));
    $("qrListenHere").setAttribute("aria-pressed", String(mode === "listen"));
    $("qrLearn").setAttribute("aria-pressed", String(mode === "learn"));
    const learning = mode === "learn";
    $("qText").classList.toggle("learning", learning);
    $("qLearnCard").hidden = !learning;
    if (!learning) return;
    $("qlVerse").textContent = lt("qlVerseOf", { a: ses.a, t: snap.verses });
    $("qlRound").textContent = snap.loop ? lt(LOOP_TEXT[snap.loop]) : "";
    renderLoop("qlLoop", snap.loop);
    const qp = $("qlPlay");
    if (qp.dataset.st !== String(snap.playing)) { qp.dataset.st = String(snap.playing); qp.innerHTML = snap.playing ? ICON.pause : ICON.play; }
    $("qlPlay").setAttribute("aria-label", lt(snap.playing ? "qPause" : "qPlay"));
    const q = store();
    const got = Boolean(q.memorized[`${ses.s}:${ses.a}`]);
    $("qlGot").setAttribute("aria-pressed", String(got));
    $("qlGot").textContent = lt(got ? "qlGotDone" : "qlGot");
  }

  function renderBar(snap) {
    const ses = snap.session;
    // Beim Lernen in der geöffneten Sure übernimmt die Lern-Karte die Bedienung – Leiste ausblenden
    const learnCardShown = ses && ses.mode === "learn" && view.data && ses.s === view.s && isShown() && !$("qView").hidden && !$("qReader").hidden;
    $("qBar").hidden = (!ses && !errorText) || learnCardShown;
    document.body.classList.toggle("has-qbar", !$("qBar").hidden);
    if ("mediaSession" in navigator) try { navigator.mediaSession.playbackState = ses ? (snap.playing ? "playing" : "paused") : "none"; } catch { /* alt */ }
    if (!ses) { $("qbTitle").textContent = errorText; $("qbSub").textContent = ""; return; }
    $("qbPlay").querySelector(".ico-play").hidden = snap.playing;
    $("qbPlay").querySelector(".ico-pause").hidden = !snap.playing;
    $("qbPlay").setAttribute("aria-label", lt(snap.playing ? "qPause" : "qPlay"));
    $("qbTitle").innerHTML = `<span class="qbn">${esc(chName(ses.s))}</span><span class="qbv">&nbsp;· ${esc(lt("qVerseN", { n: ses.a }))}</span>`;
    const unsureLearn = snap.pos.unsure && ses.mode === "learn";
    $("qbSub").textContent = errorText || loopNote || `${modeName(ses.mode)} · ${recName(ses.reciter)}${snap.loading ? ` · ${lt("qLoadingSub")}` : ""}${
      unsureLearn ? ` · ${lt("qUnsureLearn")}` : snap.pos.unsure ? ` · ${lt("qUnsure")}` : ""}`;
    const left = snap.sleepLeft;
    $("qbSleepLeft").textContent = left ? lt("qMin", { n: Math.ceil(left / 60000) }) : "";
    $("qbSleep").setAttribute("aria-label", left ? lt("qSleepLeft", { n: Math.ceil(left / 60000) }) : lt("qSleep"));
    $("qbSleep").setAttribute("aria-pressed", String(Boolean(left)));
    renderLoop("qbLoop", snap.loop);
    $("qbSleepMenu").hidden = !sleepOpen;
  }

  // Tagesziele: gehörte Verse zählen, die bis zum Ende gehört wurden (auch im Lernmodus). Springen zählt nicht.
  // „Verse gelernt“ zählt NICHT automatisch – nur, wenn der Nutzer „Sitzt ✓“ tippt oder die Sure abhakt.
  function countActivity() {
    logActivity(getStore(), "qh");
    save();
    if (seg === "today" && isShown()) today.render();
  }

  function onUpdate(snap) {
    renderBar(snap);
    paint(snap);
    renderMode(snap);
    if (view.data) markToggles(); // z. B. nach automatischem „gehört“
    // Hören läuft in die nächste Sure: Lese-Ansicht folgt, wenn sie die laufende Sure zeigte
    const ss = snap.session?.s || 0;
    // nur folgen, wenn die Wiedergabe von selbst in die nächste Sure läuft (nicht bei Wiederherstellung)
    if (ss && lastSesS && ss === lastSesS + 1 && view.data && (view.s === lastSesS || pendingFollow === lastSesS)) {
      // nur sichtbar umblättern; sonst beim nächsten Öffnen des Tabs (auch über mehrere Suren hinweg)
      if (isShown()) { pendingFollow = 0; openReader(ss); } else pendingFollow = ss;
    }
    lastSesS = ss;
    if (!$("qHome").hidden) {
      const q = store();
      $("qListenPos").textContent = q.listen.done ? lt("qAllHeard") : posText(q.listen.s, q.listen.a);
      $("qLearnPos").textContent = posText(q.learn.s, q.learn.a);
    }
  }

  // ---------- Bedienung ----------
  // Beim Vorlesen einer Dua den Koran-Player anhalten (und umgekehrt)
  const refreshToday = () => { if (seg === "today" && isShown()) today.render(); };
  const duas = initDuas({ store: getStore, save, beforePlay: () => player.pause(), onActivity: refreshToday });
  audio.addEventListener("play", () => { const d = $("dAudio"); if (!d.paused) d.pause(); });
  const hadith = initHadith({ store: getStore, save, onActivity: refreshToday });
  const wunder = initWunder({ store: getStore, save });
  const today = initToday({ store: getStore, save, locale, cards: todayCards, onGo: goFromToday, hide: () => (HADITH_LIVE ? [] : ["h"]) });
  // Hadithe erst freischalten, wenn Daten und Doppelungen unabhängig geprüft sind
  const HADITH_LIVE = true;
  const hBtn = document.querySelector('[data-seg="hadith"]');
  if (!HADITH_LIVE && hBtn) hBtn.hidden = true;
  const SEGS = ["today", "quran", ...(HADITH_LIVE ? ["hadith"] : []), "duas", "wunder"];
  let seg = SEGS.includes(getStore().learnSeg) ? getStore().learnSeg : "today";
  function showSeg(sg) {
    if (isShown() && seg === "quran" && sg !== "quran") quranY = scrollY;
    const back = seg !== sg;
    seg = sg;
    if (getStore().learnSeg !== sg) { getStore().learnSeg = sg; save(); }
    $("tView").hidden = sg !== "today";
    $("qView").hidden = sg !== "quran";
    $("hView").hidden = sg !== "hadith";
    $("dView").hidden = sg !== "duas";
    $("wView").hidden = sg !== "wunder";
    document.querySelectorAll("[data-seg]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.seg === sg)));
    if (sg === "duas") duas.shown();
    if (sg === "hadith") hadith.shown();
    if (sg === "wunder") wunder.shown();
    if (sg === "today") today.render();
    renderBar(player.snapshot());
    window.scrollTo(0, sg === "quran" && back ? quranY : 0);
  }

  // ---------- Heute: Weiter-Karten ----------
  async function todayCards() {
    const q = store();
    const out = [
      { go: "listen", label: lt("cListen"), value: q.listen.done ? "–" : posText(q.listen.s, q.listen.a), pct: (Object.keys(q.heard).length / 114) * 100 },
      { go: "learn", label: lt("cLearn"), value: posText(q.learn.s, q.learn.a), pct: (Object.keys(q.learned).length / 114) * 100 },
      { go: "read", label: lt("cRead"), value: q.mark ? posText(q.mark.s, q.mark.a) : lt("qNoMark"), pct: markPct(q.mark) },
      { go: "page", label: lt("cPage"), value: lt("pageOf", { p: q.page, t: PAGES }), pct: (q.page / PAGES) * 100 }
    ];
    if (HADITH_LIVE) try {
      await hadith.loadIndex();
      const p = getStore().hadith?.pos, n = hadith.readCount(), t = hadith.total();
      out.push({ go: "hadith", label: lt("cHadith"), value: p ? `${p.coll === "muslim" ? "Muslim" : "Bukhari"} ${p.n} · ${lt("hadithRead", { n, t })}` : lt("hadithNone"), pct: t ? (n / t) * 100 : 0 });
    } catch { /* Hadithe noch nicht verfügbar */ }
    try { const c = await duas.counts(); out.push({ go: "duas", label: lt("cDuas"), value: lt("duasLearned", { n: c.n, t: c.t }), pct: (c.n / c.t) * 100 }); } catch { /* offline */ }
    const w = await wunder.counts();
    if (w) out.push({ go: "wunder", label: lt("cWunder"), value: lt("wunderRead", { n: w.n, t: w.t }), pct: (w.n / w.t) * 100 });
    return out;
  }
  // Anteil bis zum Lesezeichen (nach Versen gezählt)
  function markPct(m) {
    if (!m || !chapters.length) return 0;
    const before = chapters.slice(0, m.s - 1).reduce((n, c) => n + c.verses, 0);
    return ((before + m.a) / chapters.reduce((n, c) => n + c.verses, 0)) * 100;
  }
  // Weiterlesen: zum Lesezeichen (ohne Ton); ohne Lesezeichen am Anfang
  async function resumeReading() {
    const m = store().mark;
    await openReader(m ? m.s : 1, m ? m.a : 1);
    if (m) document.getElementById(`qv${m.a}`)?.scrollIntoView({ block: "start" }); // Versanfang oben (lange Verse)
  }
  async function goFromToday(go) {
    const q = store();
    if (go === "read") { showSeg("quran"); return resumeReading(); }
    player.prime();
    if (go === "listen" || go === "learn") {
      showSeg("quran");
      if (go === "listen") {
        const l = q.listen.done ? { s: 1, a: 1 } : q.listen;
        if (q.listen.done) q.listen = { s: 1, a: 1 };
        const p = player.listenFrom(l.s, l.a); await openReader(l.s, l.a); return p;
      }
      const p = player.learn(q.learn.s, q.learn.a); await openReader(q.learn.s, q.learn.a); return p;
    }
    if (go === "page") { showSeg("quran"); if (view.data) closeReader(false); return; }
    if (go === "hadith") { showSeg("hadith"); return hadith.resume(); }
    showSeg(go);
  }

  // Sprache des Lernen-Tabs
  // (gilt für den Tab und die Player-Leiste #qBar; data-lta = aria-label)
  let drawnLang = getLang();
  function applyLearnLang() {
    setLearnLang(getLang());
    const all = sel => document.querySelectorAll(`#viewLearn ${sel}, #qBar ${sel}`);
    all("[data-lt]").forEach(el => { el.textContent = lt(el.dataset.lt); });
    all("[data-ltph]").forEach(el => { el.placeholder = lt(el.dataset.ltph); });
    all("[data-lta]").forEach(el => { el.setAttribute("aria-label", lt(el.dataset.lta)); });
    // Hinweis: Inhalte (Übersetzungen) gibt es derzeit nur auf Deutsch
    all(".lt-de-note").forEach(el => { el.hidden = learnLang() === "de"; });
  }
  applyLearnLang();

  $("viewLearn").addEventListener("click", async e => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.seg) return showSeg(b.dataset.seg);
    if (b.closest("#dView") || b.closest("#qLearnCard") || b.closest("#hView") || b.closest("#wView") || b.closest("#tView")) return;
    const q = store();
    if (b.dataset.bm) {
      // Lesezeichen setzen; auf dem gesetzten Vers erneut tippen = entfernen
      const a = +b.dataset.bm, m = q.mark;
      q.mark = m && m.s === view.s && m.a === a ? null : { s: view.s, a, t: Date.now() };
      save(); markBookmark(); refreshToday();
      return;
    }
    if (b.id === "qReadGo") return resumeReading();
    player.prime(); // iOS: Ton in der Tipp-Aktion freigeben
    if (b.dataset.open) return openReader(+b.dataset.open);
    if (b.dataset.reciter) { await player.setReciter(b.dataset.reciter); renderHome(); return; }
    if (b.dataset.verse) {
      const a = +b.dataset.verse;
      if (player.session?.s === view.s) player.seekVerse(a);
      else await player.free(view.s, a);
      return;
    }
    switch (b.id) {
      case "qResume": {
        const l = q.listen.done ? { s: 1, a: 1 } : q.listen;
        if (q.listen.done) q.listen = { s: 1, a: 1 };
        const go = player.listenFrom(l.s, l.a);
        await openReader(l.s, l.a);
        return go;
      }
      case "qLearnGo": { const go = player.learn(q.learn.s, q.learn.a); await openReader(q.learn.s, q.learn.a); return go; }
      case "qBack": return closeReader();
      case "qrFree": return player.free(view.s, 1);
      case "qrLearn": {
        // Lernen beginnt immer am Versanfang: in einer neuen Sure bei Vers 1, sonst am gespeicherten Vers
        const a = q.learn.s === view.s ? q.learn.a : 1;
        return player.learn(view.s, a);
      }
      case "qrListenHere": {
        // in dieser Sure: am Hör-Stand weiter, falls er hier liegt, sonst ab Vers 1
        const a = q.listen.s === view.s && !q.listen.done ? q.listen.a : 1;
        return player.listenFrom(view.s, a);
      }
      case "qrLearned": case "qrHeard": {
        // abhaken / enthaken
        const m = b.id === "qrLearned" ? q.learned : q.heard;
        if (m[view.s]) delete m[view.s]; else m[view.s] = Date.now();
        if (b.id === "qrLearned") {
          // ganze Sure gelernt: alle ihre Verse als „sitzt“ zählen (bzw. beim Enthaken wieder entfernen)
          const n = chapters[view.s - 1]?.verses || 0;
          for (let a = 1; a <= n; a++) { const k = `${view.s}:${a}`; if (m[view.s]) q.memorized[k] ||= m[view.s]; else delete q.memorized[k]; }
          refreshToday();
        }
        save(); markToggles();
        return;
      }
      case "qShowDe": case "qShowTr": {
        const key = b.id === "qShowDe" ? "showDe" : "showTr";
        q[key] = !q[key]; save();
        b.setAttribute("aria-pressed", String(q[key]));
        $("qText").querySelectorAll(key === "showDe" ? ".qde" : ".qtr").forEach(p => { p.hidden = !q[key]; });
        return;
      }
      case "qPageMinus": q.page = Math.max(0, q.page - 1); save(); return renderHome();
      case "qPagePlus": q.page = Math.min(PAGES, q.page + 1); save(); return renderHome();
      case "qPagePlus10": q.page = Math.min(PAGES, q.page + 10); save(); return renderHome();
    }
  });
  $("qText").addEventListener("click", e => {
    const w = e.target.closest(".w");
    if (!w) return;
    player.prime();
    const a = +w.closest(".qv").dataset.a, i = +w.dataset.w;
    if (player.session?.s === view.s) player.seekWord(a, i);
    else player.free(view.s, a);
  });
  $("qBar").addEventListener("click", e => {
    const b = e.target.closest("button");
    if (!b) return;
    player.prime();
    if (b.id === "qbLoop") {
      // kurz sagen, was jetzt gilt (Symbol allein erklärt „1“ nicht)
      loopNote = lt(LOOP_TEXT[player.cycleLoop()]);
      clearTimeout(loopTimer);
      loopTimer = setTimeout(() => { loopNote = ""; renderBar(player.snapshot()); }, 2500);
      renderBar(player.snapshot());
    }
    else if (b.dataset.sleep !== undefined) { sleepOpen = false; player.sleep(+b.dataset.sleep); }
    else if (b.id === "qbPlay") player.toggle();
    else if (b.id === "qbPrev") player.prev();
    else if (b.id === "qbNext") player.next();
    else if (b.id === "qbSleep") { sleepOpen = !sleepOpen; renderBar(player.snapshot()); }
    else if (b.id === "qbTitleBtn" && player.session) {
      // zur laufenden Sure springen – auch aus anderen Tabs
      if (!isShown()) showTab("learn");
      if (player.session.s !== view.s) openReader(player.session.s, player.session.a);
      else document.getElementById(`qv${player.session.a}`)?.scrollIntoView({ block: "center" });
    }
  });
  $("qFilter").addEventListener("input", renderList);
  for (const ev of ["wheel", "touchmove"]) addEventListener(ev, () => { userScrollAt = Date.now(); }, { passive: true });

  showSeg(seg);
  loadChapters().then(c => { chapters = c; renderHome(); if (seg === "today") today.render(); }).catch(() => { $("qList").innerHTML = `<li class="empty">${lt("qLoadErr")}</li>`; });

  return {
    isPlaying: () => player.active,
    // Stelle im Koran behalten, wenn man zwischendurch in einen anderen Tab geht
    leave() { if (seg === "quran") quranY = scrollY; },
    restore() { if (seg === "quran") window.scrollTo(0, quranY); },
    refresh: () => renderBar(player.snapshot()),
    shown() {
      if (pendingFollow && view.data) { const n = pendingFollow; pendingFollow = 0; openReader(n); }
      else if (!view.data) renderHome();
      if (seg !== "quran") showSeg(seg);
    },
    setLang() {
      // nur bei echtem Sprachwechsel neu zeichnen – die App ruft das regelmäßig auf (alle 15 s);
      // ein Neuzeichnen würde aufgeklappte Kapitel schließen und Eingaben stören
      if (getLang() === drawnLang) return;
      drawnLang = getLang();
      // alle Bereiche in der neuen Sprache neu zeichnen, ohne Ansicht oder Scroll-Position zu verlieren
      applyLearnLang();
      barTexts();
      if (chapters.length) {
        if (view.data) {
          readerTexts();
          $("qText").querySelectorAll(".qnum").forEach(b => b.setAttribute("aria-label", lt("qPlayVerse", { n: b.dataset.verse })));
          markBookmark();
          const src = $("qTextSrc"); if (src) src.textContent = lt("qTextSrc");
        } else renderHome();
      }
      const snap = player.snapshot();
      renderBar(snap); renderMode(snap); setMediaSession(snap.session);
      duas.relang(); hadith.relang(); wunder.relang();
      if (seg === "today" && isShown()) today.render();
    }
  };
}
