// Tab „Lernen“ – Bereich Koran: Suren-Liste, Lese-Ansicht mit Mitlesen, Player, Stände.
import { RECITERS, SURAHS, PAGES, createPlayer, loadChapters, loadSurah } from "./quran.js";
import { initDuas } from "./duas.js";

const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const AR = "٠١٢٣٤٥٦٧٨٩";
const arNum = n => String(n).replace(/\d/g, d => AR[d]);
const BASMALA = "بِسْمِ ٱللَّهِ ٱلرَّحْمَـٰنِ ٱلرَّحِيمِ";
const MODE = { listen: "Weiterhören", free: "Nur anhören", learn: "Lernen" };
const REPS = [[1, "1×"], [3, "3×"], [5, "5×"], [0, "∞"]];
const SLEEP = [15, 30, 45, 60];

const ICON = {
  play: '<svg width="22" height="22" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M8 5.5v13l11-6.5z"/></svg>',
  pause: '<svg width="22" height="22" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M7 5h3.5v14H7zM13.5 5H17v14h-3.5z"/></svg>',
  prev: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 5v14M18 6l-9 6 9 6z"/></svg>',
  next: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 5v14M6 6l9 6-9 6z"/></svg>',
  moon: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/></svg>',
  check: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>'
};

export function initLearn({ getStore, save, showTab = () => {}, isShown = () => true }) {
  const store = () => {
    const st = getStore();
    st.quran ||= {};
    const q = st.quran;
    q.reciter ||= "yasser";
    q.listen ||= { s: 1, a: 1 };
    q.learn ||= { s: 1, a: 1 };
    q.learned ||= {};
    q.heard ||= {};
    q.page ||= 0;
    q.showDe ??= true;
    q.showTr ??= false;
    q.rep ??= 1;
    return q;
  };
  store.save = save;

  const audio = $("qAudio");
  let lastSesS = 0;
  let chapters = [], view = { s: 0, data: null }, paintState = { s: 0, v: -2, w: -2, after: false }, userScrollAt = 0, sleepOpen = false;
  let errorText = "", errorTimer = 0, pendingFollow = 0;

  const player = createPlayer(audio, { store, onUpdate, setMediaSession, onError });
  // Leiste einmal aufbauen; danach nur Texte/Zustände ändern (sonst gehen Tipps verloren)
  $("qbPrev").innerHTML = ICON.prev;
  $("qbNext").innerHTML = ICON.next;
  $("qbPlay").innerHTML = `<span class="ico-play">${ICON.play}</span><span class="ico-pause" hidden>${ICON.pause}</span>`;
  $("qbSleep").innerHTML = `${ICON.moon}<span id="qbSleepLeft"></span>`;
  $("qbReps").innerHTML = REPS.map(([n, l]) => `<button type="button" class="chip mini" data-rep="${n}">${l}</button>`).join("") +
    `<button type="button" class="chip mini" data-repsurah>Sure ↻</button>`;
  $("qbSleepMenu").innerHTML = SLEEP.map(m => `<button type="button" class="chip mini" data-sleep="${m}">${m} min</button>`).join("") +
    `<button type="button" class="chip mini" data-sleep="0">Aus</button>`;
  $("qlReps").innerHTML = REPS.map(([n, l]) => `<button type="button" class="chip mini" data-rep="${n}">${l}</button>`).join("");
  $("qLearnCard").addEventListener("click", e => {
    const b = e.target.closest("button");
    if (!b) return;
    player.prime();
    if (b.dataset.rep) player.setRepeat(+b.dataset.rep);
    else if (b.id === "qlPlay") player.toggle();
    else if (b.id === "qlPrev") player.prev();
    else if (b.id === "qlNext") player.next();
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
  const chName = n => chapters[n - 1]?.name || `Sure ${n}`;
  const recName = id => RECITERS.find(r => r.id === id)?.name || id;

  // ---------- Mediensteuerung (Sperrbildschirm) ----------
  function setMediaSession(ses) {
    if (!("mediaSession" in navigator) || !ses) return;
    try {
      navigator.mediaSession.metadata = new MediaMetadata({
        title: `${chName(ses.s)} · Vers ${ses.a}`,
        artist: recName(ses.reciter),
        album: MODE[ses.mode],
        artwork: [{ src: "icons/icon-512.png", sizes: "512x512", type: "image/png" }]
      });
      const h = { play: () => player.toggle(), pause: () => player.pause(), previoustrack: () => player.prev(), nexttrack: () => player.next() };
      for (const [k, f] of Object.entries(h)) try { navigator.mediaSession.setActionHandler(k, f); } catch { /* nicht unterstützt */ }
    } catch { /* ältere Browser */ }
  }

  // ---------- Übersicht ----------
  function renderHome() {
    const q = store();
    const L = q.listen, R = q.learn;
    $("qListenPos").textContent = L.done ? "Koran komplett gehört – von vorn" : `${chName(L.s)} · Vers ${L.a}`;
    $("qLearnPos").textContent = `${chName(R.s)} · Vers ${R.a}`;
    $("qReciters").innerHTML = RECITERS.map(r =>
      `<button type="button" class="chip" data-reciter="${r.id}" aria-pressed="${r.id === q.reciter}">${esc(r.name)}</button>`).join("");
    $("qRecNote").textContent = "Text läuft Vers für Vers mit";
    $("qPage").textContent = `Seite ${q.page} von ${PAGES}`;
    $("qPageBar").style.width = `${(q.page / PAGES) * 100}%`;
    $("qLearnedCount").textContent = `${Object.keys(q.heard).length} gehört · ${Object.keys(q.learned).length} gelernt`;
    renderList();
  }

  function renderList() {
    const q = store();
    const f = $("qFilter").value.trim().toLowerCase();
    const norm = s => s.toLowerCase().replace(/[^a-z0-9]/g, "");
    $("qList").innerHTML = chapters.filter(c => !f || String(c.n) === f || norm(c.name).includes(norm(f)) || c.ar.includes(f)).map(c =>
      `<li><button type="button" class="qrow" data-open="${c.n}">
        <span class="qn">${c.n}</span>
        <span class="qname">${esc(c.name)}<small>${c.verses} Verse${q.heard[c.n] ? ` · <span class="ok">✓ gehört</span>` : ""}${q.learned[c.n] ? ` · <span class="ok">✓ gelernt</span>` : ""}</small></span>
        <span class="qar" lang="ar">${esc(c.ar)}</span>
      </button></li>`).join("") || `<li class="empty">Keine Sure gefunden</li>`;
  }

  // ---------- Lese-Ansicht ----------
  async function openReader(n, focusAyah) {
    const data = await loadSurah(n);
    view = { s: n, data };
    paintState = { s: n, v: -2, w: -2, after: false };
    const q = store();
    const c = chapters[n - 1];
    $("qHome").hidden = true;
    $("qReader").hidden = false;
    $("qrTitle").textContent = c.name;
    $("qrAr").textContent = c.ar;
    $("qrMeta").textContent = `${c.verses} Verse · Seite ${c.pages[0]}${c.pages[1] !== c.pages[0] ? "–" + c.pages[1] : ""} · ${c.place === "makkah" ? "mekkanisch" : "medinensisch"}`;
    markToggles();
    $("qShowDe").setAttribute("aria-pressed", String(q.showDe));
    $("qShowTr").setAttribute("aria-pressed", String(q.showTr));
    const showBasmala = c.bismillah && n !== 1;
    $("qText").innerHTML = (showBasmala ? `<p class="qbasmala" id="qBasmala" lang="ar" dir="rtl">${BASMALA}</p>` : "") +
      data.v.map(v => `<div class="qv" id="qv${v.a}" data-a="${v.a}">
        <p class="qar" lang="ar" dir="rtl">${v.w.map((w, i) => i === v.w.length - 1
          ? `<span class="qtail"><span class="w" data-w="${i}">${esc(w)}</span>&nbsp;<button type="button" class="qnum" data-verse="${v.a}" aria-label="Vers ${v.a} abspielen">﴿${arNum(v.a)}﴾</button></span>`
          : `<span class="w" data-w="${i}">${esc(w)}</span> `).join("")}</p>
        <p class="qtr" ${q.showTr ? "" : "hidden"}>${esc((v.tr || []).join(" "))}</p>
        <p class="qde" ${q.showDe ? "" : "hidden"}><span class="qdn">${v.a}</span> ${esc(v.de)}</p>
      </div>`).join("") +
      `<p class="foot">${esc(data.de)} · Text: Quran.com (Uthmani)</p>`;
    window.scrollTo(0, 0);
    paint(player.snapshot());
    renderMode(player.snapshot());
    if (focusAyah > 1) document.getElementById(`qv${focusAyah}`)?.scrollIntoView({ block: "center" });
  }

  function markToggles() {
    const q = store();
    for (const [id, m, label] of [["qrHeard", q.heard, "Gehört"], ["qrLearned", q.learned, "Gelernt"]]) {
      $(id).setAttribute("aria-pressed", String(Boolean(m[view.s])));
      $(id).innerHTML = m[view.s] ? `${ICON.check} ${label}` : `${label} abhaken`;
    }
  }

  function closeReader() {
    setTimeout(() => renderBar(player.snapshot()));
    $("qReader").hidden = true;
    $("qHome").hidden = false;
    view = { s: 0, data: null };
    renderHome();
    window.scrollTo(0, 0);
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
    $("qlVerse").textContent = `Lernen · Vers ${ses.a} von ${snap.verses}`;
    const r = snap.rep;
    $("qlRound").textContent = r.total === 0 ? "Wiederholung ∞" : r.total > 1 ? `Durchgang ${Math.min(r.round, r.total)} von ${r.total}` : "";
    $("qlPlay").textContent = snap.playing ? "⏸" : "▶";
    $("qlPlay").setAttribute("aria-label", snap.playing ? "Pause" : "Abspielen");
    const q = store();
    $("qlReps").querySelectorAll("[data-rep]").forEach(b => b.setAttribute("aria-pressed", String(q.rep === +b.dataset.rep)));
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
    $("qbPlay").setAttribute("aria-label", snap.playing ? "Pause" : "Abspielen");
    $("qbTitle").innerHTML = `<span class="qbn">${esc(chName(ses.s))}</span><span class="qbv">&nbsp;· Vers ${ses.a}</span>`;
    const unsureLearn = snap.pos.unsure && ses.mode === "learn";
    $("qbSub").textContent = errorText || `${MODE[ses.mode]} · ${recName(ses.reciter)}${snap.loading ? " · lädt …" : ""}${
      unsureLearn ? " · hier ungenau, Wiederholen aus" : snap.pos.unsure ? " · Mitlesen hier ungenau" : ""}`;
    const left = snap.sleepLeft;
    $("qbSleepLeft").textContent = left ? `${Math.ceil(left / 60000)} min` : "";
    $("qbSleep").setAttribute("aria-label", left ? `Sleep-Timer: noch ${Math.ceil(left / 60000)} Minuten` : "Sleep-Timer");
    $("qbSleep").setAttribute("aria-pressed", String(Boolean(left)));
    $("qbLearn").hidden = ses.mode !== "learn";
    const q = store();
    $("qbReps").querySelectorAll("[data-rep]").forEach(b => b.setAttribute("aria-pressed", String(q.rep === +b.dataset.rep)));
    $("qbReps").querySelector("[data-repsurah]").setAttribute("aria-pressed", String(Boolean(q.repSurah)));
    $("qbSleepMenu").hidden = !sleepOpen;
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
      $("qListenPos").textContent = q.listen.done ? "Koran komplett gehört – von vorn" : `${chName(q.listen.s)} · Vers ${q.listen.a}`;
      $("qLearnPos").textContent = `${chName(q.learn.s)} · Vers ${q.learn.a}`;
    }
  }

  // ---------- Bedienung ----------
  // Beim Vorlesen einer Dua den Koran-Player anhalten (und umgekehrt)
  const duas = initDuas({ store: getStore, save, beforePlay: () => player.pause() });
  audio.addEventListener("play", () => { const d = $("dAudio"); if (!d.paused) d.pause(); });
  let seg = "quran";
  function showSeg(sg) {
    seg = sg;
    $("qView").hidden = sg !== "quran";
    $("dView").hidden = sg !== "duas";
    document.querySelectorAll("[data-seg]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.seg === sg)));
    if (sg === "duas") duas.shown();
    renderBar(player.snapshot());
    window.scrollTo(0, 0);
  }

  $("viewLearn").addEventListener("click", async e => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.seg) return showSeg(b.dataset.seg);
    if (b.closest("#dView") || b.closest("#qLearnCard")) return;
    const q = store();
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
    if (b.dataset.rep) player.setRepeat(+b.dataset.rep);
    else if ("repsurah" in b.dataset) player.setRepeatSurah(!store().repSurah);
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

  loadChapters().then(c => { chapters = c; renderHome(); }).catch(() => { $("qList").innerHTML = `<li class="empty">Suren konnten nicht geladen werden</li>`; });

  return {
    isPlaying: () => !audio.paused,
    refresh: () => renderBar(player.snapshot()),
    shown() {
      if (pendingFollow && view.data) { const n = pendingFollow; pendingFollow = 0; openReader(n); }
      else if (!view.data) renderHome();
    }
  };
}
