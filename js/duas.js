// Tab „Lernen“ – Bereich Duas: schlaue Suche, Themen, Lernansicht, „auswendig gelernt“.
import { ICON } from "./icons.js";
import { lt, learnLang, topicName, TOPIC_NAMES, TOPIC_SYN } from "./learn-i18n.js";
import { loadTiming } from "./quran.js";

const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// Häufige Themen oben als Chips
export const TOPICS = ["Morgen & Abend", "Schlaf", "Gesundheit", "Sorgen & Angst", "Familie", "Vergebung", "Schutz",
  "Dankbarkeit", "Gebet", "Reise", "Essen", "Tod & Trauer", "Schwierigkeiten", "Alltag"];

// Schlaue Suche: Suchwort → passende Themen (auch verwandte Wörter)
const SYNONYMS = {
  "Gesundheit": ["gesund", "krank", "krankheit", "heil", "heilung", "schmerz", "arzt", "genes", "leid", "wohlergehen", "kranken"],
  "Sorgen & Angst": ["sorge", "angst", "kummer", "traurig", "trauer", "not", "bedräng", "stress", "depress", "furcht", "unruhe", "beistand", "hilfe"],
  "Schwierigkeiten": ["schwer", "problem", "schulden", "geduld", "standhaft", "beistand", "hilfe", "erleichter", "stärke", "kraft"],
  "Familie": ["eltern", "mutter", "vater", "familie", "verwandt", "geschwister", "bruder", "schwester", "kinder"],
  "Ehe": ["ehe", "heirat", "hochzeit", "frau", "mann", "partner", "ehefrau", "ehemann"],
  "Kinder": ["kind", "kinder", "sohn", "tochter", "baby", "geburt", "nachkommen", "schwanger"],
  "Vergebung": ["vergeb", "verzeih", "reue", "sünde", "fehler", "istighfar", "bereuen"],
  "Schutz": ["schutz", "schütz", "satan", "teufel", "böse", "neid", "böser blick", "zauber", "gefahr", "angriff"],
  "Dankbarkeit": ["dank", "dankbar", "segen", "lob", "alhamdulillah"],
  "Schlaf": ["schlaf", "nacht", "traum", "albtraum", "bett", "einschlafen"],
  "Aufwachen": ["aufwach", "aufsteh", "morgen"],
  "Morgen & Abend": ["morgen", "abend", "adhkar", "tag"],
  "Reise": ["reise", "fahrt", "unterwegs", "auto", "flug", "verkehrsmittel", "stadt", "ankunft"],
  "Essen": ["essen", "trinken", "mahlzeit", "speise", "fasten", "iftar", "gastgeber"],
  "Gebet": ["gebet", "salah", "beten", "niederwerfung", "sujud", "ruku", "tashahhud", "witr"],
  "Waschung": ["waschung", "wudu", "wudhu", "reinigung"],
  "Moschee": ["moschee"],
  "Gebetsruf": ["adhan", "gebetsruf", "muezzin", "iqama"],
  "Tod & Trauer": ["tod", "sterben", "verstorben", "beerdigung", "grab", "trauer", "beileid"],
  "Freude": ["freude", "gute nachricht", "glück", "froh"],
  "Wetter": ["regen", "wind", "donner", "sturm", "wetter", "wolke"],
  "Haus": ["haus", "zuhause", "wohnung", "eintreten", "verlassen"],
  "Kleidung": ["kleid", "anziehen", "ausziehen", "neue kleidung"],
  "Toilette": ["toilette", "wc", "bad"],
  "Gäste & Begegnung": ["gast", "besuch", "treffen", "gruß", "salam", "begegnung", "versammlung", "niesen"],
  "Hadsch & Umra": ["hadsch", "hajj", "umra", "umrah", "kaaba", "arafa", "talbiya"],
  "Gedenken (Dhikr)": ["dhikr", "gedenken", "tasbih", "subhanallah", "allahu akbar"],
  "Alltag": ["alltag", "markt", "arbeit", "wissen", "lernen", "entscheidung", "istikhara"]
};
// Kleinbuchstaben ohne Akzente (auch tr ı, bs đ, arabische Vokal-/Hamza-Zeichen), damit Suchwörter ohne Sonderzeichen passen
const norm = s => String(s).toLowerCase().normalize("NFKD").replace(/[̀-ͯ\u064B-\u065F\u0670\u0640]/g, "").replace(/ß/g, "ss").replace(/ı/g, "i").replace(/đ/g, "dj");

// Treffer bewerten: Thema (über Synonyme) zählt stark, Text zählt schwächer
// lang: Suchwörter und Themen-Namen dieser Sprache zusätzlich zu den deutschen verstehen
export function search(items, query, lang = learnLang()) {
  const q = norm(query).trim();
  if (!q) return { items, topics: [] };
  const words = q.split(/\s+/);
  // arabischer Artikel: „المرض“ → auch „مرض“
  const tw = words.flatMap(w => /^ال./.test(w) && w.length > 4 ? [w, w.slice(2)] : [w]);
  const names = TOPIC_NAMES[lang] || {}, extra = TOPIC_SYN[lang] || {};
  const topicSyn = Object.fromEntries([...new Set([...Object.keys(SYNONYMS), ...Object.keys(extra)])].map(t => [t, [...(SYNONYMS[t] || []), ...(extra[t] || [])]]));
  const topics = Object.entries(topicSyn).filter(([t, ws]) => norm(t).includes(q) || (names[t] && norm(names[t]).includes(q)) ||
    tw.some(w => w.length > 2 && ws.some(x => norm(x).startsWith(w) || w.startsWith(norm(x))))).map(([t]) => t);
  const scored = items.map(it => {
    let sc = 0;
    if (it.tags.some(t => topics.includes(t))) sc += 10;
    const text = norm([it.title || "", it.note, it.alsoText || "", ...(it.parts || []).map(p => `${p.de} ${p.tr}`)].join(" "));
    for (const w of words) if (w.length > 1 && text.includes(w)) sc += 3;
    if (it.ref && norm(it.ref).includes(q)) sc += 2;
    if (/^\d+$/.test(q) && [it.n, ...(it.also || []).map(a => a.n)].map(String).includes(q)) sc += 20; // Nummer in Hisnul Muslim
    return [sc, it];
  }).filter(([sc]) => sc > 0).sort((a, b) => b[0] - a[0]);
  return { items: scored.map(x => x[1]), topics };
}

// Vorlesen: Hisnul Muslim – Aufnahmen von hisnmuslim.com (gelesen von Hamad Ad-Duraihim);
// Koran-Duas – am Stück aus der durchgehenden Aufnahme des gewählten Rezitators (wie im Koran-Player),
// vom Beginn des ersten bis zum Ende des letzten Verses. Die Grenzen liegen in der Pause zwischen
// zwei Versen (geprüfte Versgrenzen, data/quran/t) – zwischen den Versen wird nichts geschnitten.
// Nur wenn die Grenzen eines Verses unsicher sind (Markierung), die Einzelvers-Datei von EveryAyah.
const EVERYAYAH = { yasser: "Yasser_Ad-Dussary_128kbps", maher: "Maher_AlMuaiqly_64kbps", abdulbasit: "Abdul_Basit_Murattal_192kbps",
  shuraim: "Saood_ash-Shuraym_128kbps" };
const pad = n => String(n).padStart(3, "0");
export const hasAudio = it => (it.src === "hisn" ? typeof it.n === "number" : (it.parts || []).some(p => p.key));

// Abschnitte {src, from, to} in Sekunden (to = null: bis zum Dateiende).
// Die Grenzen kommen aus loadTiming und liegen dort schon genau an der Fuge zwischen zwei Versen.
// Ist ein Vers der Dua unsicher, die ganze Dua aus EveryAyah (nicht zwei Aufnahmen mischen).
export function segmentsFrom(it, reciter, timings) {
  if (it.src === "hisn") return typeof it.n === "number" ? [{ src: `https://www.hisnmuslim.com/audio/ar/${it.n}.mp3`, from: 0, to: null }] : [];
  const keys = (it.parts || []).filter(p => p.key).map(p => p.key.split(":").map(Number));
  const ok = keys.every(([s, a]) => { const v = timings[s]?.v?.[a - 1]; return v && !v[3]; });
  if (!ok) return keys.map(([s, a]) => ({ src: `https://everyayah.com/data/${EVERYAYAH[reciter] || EVERYAYAH.maher}/${pad(s)}${pad(a)}.mp3`, from: 0, to: null, fallback: true }));
  const out = [];
  for (const [s, a] of keys) {
    const t = timings[s], v = t.v[a - 1];
    const src = new URL(t.audio, location.href).href, last = out[out.length - 1];
    const to = a === t.v.length ? null : v[1] / 1000; // letzter Vers der Sure: bis zum Dateiende (Grenzen sind in loadTiming schon an die Fuge gelegt)
    if (last && last.src === src && last.next === a && last.s === s) Object.assign(last, { to, next: a + 1 }); // Folgevers: am Stück
    else out.push({ src, from: v[0] / 1000, to, s, next: a + 1 });
  }
  return out;
}

export async function audioSegments(it, reciter) {
  if (it.src === "hisn") return segmentsFrom(it, reciter, {});
  const timings = {};
  let loadFailed = false;
  for (const s of new Set((it.parts || []).filter(p => p.key).map(p => +p.key.split(":")[0]))) {
    try { timings[s] = await loadTiming(reciter, s); } catch { loadFailed = true; /* dann Einzelverse */ }
  }
  return Object.assign(segmentsFrom(it, reciter, timings), { loadFailed });
}

export function initDuas({ store, save, beforePlay = () => {}, onActivity = () => {} }) {
  const au = $("dAudio");
  let queue = [], qi = 0, loops = 0, loopsWanted = 1, current = null, queueId = null, edge = null, finished = false;
  // Abschnitte je Dua und Rezitator vorab laden (beim Öffnen), damit play() noch in der Nutzeraktion startet (iOS)
  const segCache = new Map();
  const segKey = it => `${it.id}|${store().quran?.reciter}`;
  function prepareSegs(it) {
    const k = segKey(it);
    if (!segCache.has(k)) {
      const e = { val: null, p: null };
      e.p = audioSegments(it, store().quran?.reciter).then(v => {
        e.val = v;
        if (v.loadFailed) segCache.delete(k); // Versgrenzen nicht geladen (z. B. offline): später neu versuchen
        return v;
      });
      segCache.set(k, e);
    }
    return segCache.get(k);
  }
  // Abschnitt starten: Quelle nur wechseln, wenn nötig; erst nach dem Laden an den Anfang springen
  let pendingGo = null;
  // ∞ bei einer ganzen Aufnahme: der Browser wiederholt selbst (endet nie, siehe quran.js)
  const syncLoop = () => { au.loop = loopsWanted === 0 && queue.length === 1 && queue[0].to == null && !queue[0].from; };
  function startSeg(i) {
    qi = i;
    const g = queue[i];
    if (pendingGo) au.removeEventListener("loadedmetadata", pendingGo);
    pendingGo = null;
    const go = () => {
      pendingGo = null;
      if (queue[qi] !== g) return; // inzwischen anderer Abschnitt/andere Dua
      if (Math.abs(au.currentTime - g.from) > 0.05) au.currentTime = g.from;
      au.play().catch(() => {}); watch();
    };
    if (au.src !== g.src || au.readyState < 1 || au.error) {
      if (au.src !== g.src) au.src = g.src; else au.load();
      pendingGo = go;
      au.addEventListener("loadedmetadata", go, { once: true });
      au.play().catch(() => {}); // iOS: noch in der Nutzeraktion anstoßen
    } else go();
  }
  function next() {
    clearTimeout(edge);
    if (qi + 1 < queue.length) return startSeg(qi + 1);
    if (++loops < loopsWanted || loopsWanted === 0) return startSeg(0);
    finished = true; au.pause(); renderAudio();
  }
  // Ende des Abschnitts genau treffen (timeupdate allein ist zu grob): Zeitgeber bis kurz vor das Ende
  function watch() {
    clearTimeout(edge);
    const g = queue[qi];
    if (!g || g.to == null || au.paused) return;
    const left = g.to - au.currentTime;
    if (left <= 0.02) return next();
    edge = setTimeout(watch, Math.max(15, Math.min(500, (left * 1000) / (au.playbackRate || 1) - 10)));
  }
  function playList(list, times) {
    beforePlay();
    queue = list; loops = 0; loopsWanted = times; queueId = `${current}|${store().quran?.reciter}`; finished = false;
    syncLoop();
    if (!queue.length) return;
    startSeg(0);
    renderAudio();
  }
  au.addEventListener("ended", () => next());
  // zusätzlich timeupdate/seeked: Zeitgeber werden bei gesperrtem Bildschirm gedrosselt
  for (const ev of ["playing", "timeupdate", "seeked"]) au.addEventListener(ev, () => watch());
  au.addEventListener("pause", () => clearTimeout(edge));
  for (const ev of ["play", "pause"]) au.addEventListener(ev, () => renderAudio());
  au.addEventListener("error", () => { const b = $("dPlay"); if (b) b.textContent = lt("dNoAudio"); });
  function renderAudio() {
    const b = $("dPlay");
    const st = `${au.paused}:${learnLang()}`;
    if (b && b.dataset.st !== st) b.dataset.st = st, b.innerHTML = au.paused ? `${ICON.playSm}<span>${lt("dPlay")}</span>` : `${ICON.pauseSm}<span>${lt("qPause")}</span>`;
  }
  let chapName = {};
  let data = null, all = [], view = { list: [], idx: -1 }, hide = false, topic = "";
  const q = () => { const st = store(); st.duas ||= { learned: {} }; return st.duas; };

  async function load() {
    if (data) return;
    data = await fetch("data/duas/duas.json").then(r => r.json());
    const chap = Object.fromEntries(data.hisn.chapters.map(c => [c.c, c.de]));
    chapName = chap;
    all = [
      ...data.hisn.items.map(it => ({ ...it, title: chap[it.c] || "", group: chap[it.c] || "",
        alsoText: (it.also || []).map(a => `${chap[a.c] || ""} ${a.note}`).join(" ") })),
      ...data.quran.map(it => ({ ...it, group: "" }))
    ];
    // zusammengeführte Einträge: „auswendig“ vom zweiten Anlass übernehmen
    const L = q().learned;
    for (const it of data.hisn.items) for (const a of it.also || []) if (L[`h${a.n}`]) { L[it.id] ||= L[`h${a.n}`]; delete L[`h${a.n}`]; save(); }
    // Koran-Dua 2:201 steht jetzt nur noch in Hisnul Muslim Nr. 235 (gleicher Dua-Wortlaut)
    if (L["q2-201"]) { L.h235 ||= L["q2-201"]; delete L["q2-201"]; save(); }
    render();
  }

  function card(it) {
    const learned = q().learned[it.id];
    const p = it.parts?.find(x => !x.hinweis);
    return `<li><button type="button" class="dcard" data-dua="${esc(it.id)}">
      <span class="dtitle">${esc(it.title)}${learned ? ` <span class="dbadge">${esc(lt("dBadge"))}</span>` : ""}</span>
      ${p ? `<span class="dar" lang="ar" dir="rtl">${esc(p.ar.length > 90 ? p.ar.slice(0, 90) + " …" : p.ar)}</span>` : ""}
      <span class="dsub">${esc(p ? p.de.slice(0, 110) + (p.de.length > 110 ? " …" : "") : it.note.slice(0, 110))}</span>
      <span class="dref">${esc(it.src === "quran" ? it.ref : `Hisnul Muslim ${[it.n, ...(it.also || []).map(a => a.n)].join(" · ")}`)}</span>
    </button></li>`;
  }

  function render() {
    if (!data) return;
    const query = $("dSearch").value;
    // Quellenangabe: Deutsch wie in den Daten, sonst übersetzt
    $("dCredits").textContent = learnLang() === "de" ? data.credits : lt("dCredits");
    $("dTopics").innerHTML = TOPICS.map(t => `<button type="button" class="chip mini" data-topic="${esc(t)}" aria-pressed="${t === topic}">${esc(topicName(t))}</button>`).join("");
    let list = all.filter(it => it.kind !== "info" || query || topic);
    if (topic) list = list.filter(it => it.tags.includes(topic));
    const res = search(list, query);
    view.list = res.items;
    const learnedCount = all.filter(i => i.kind !== "info" && q().learned[i.id]).length;
    $("dCount").textContent = lt("duasLearned", { n: learnedCount, t: all.filter(i => i.kind !== "info").length });
    $("dHint").textContent = query ? `${lt("hHits", { n: res.items.length })}${res.topics.length ? ` · ${lt("dTopicsHit", { list: res.topics.map(topicName).join(", ") })}` : ""}`
      : topic ? lt("dTopicCount", { n: res.items.length, t: topicName(topic) }) : "";
    if (query || topic) {
      $("dList").innerHTML = res.items.slice(0, 80).map(card).join("") || `<li class="empty">${lt("dNoHits")}</li>`;
    } else {
      // ohne Suche: nach Kapiteln gruppiert
      // gleicher Text an mehreren Stellen (it.also): ein Eintrag, aber unter jedem Anlass aufgeführt
      const groups = [], byC = new Map();
      const add = (key, name, it) => { let g = byC.get(key); if (!g) { g = { name, items: [], c: key === "q" ? Infinity : key }; byC.set(key, g); groups.push(g); } g.items.push(it); };
      for (const it of res.items) add(it.src === "hisn" ? it.c : "q", it.src === "hisn" ? it.group : lt("dFromQuran"), it);
      for (const it of res.items) for (const a of it.also || []) add(a.c, chapName[a.c] || "", it);
      groups.sort((a, b) => (a.c === b.c ? 0 : a.c < b.c ? -1 : 1)); // nach Kapitel-Nr. (nicht nach dem Kapitel des ersten Eintrags), Koran zuletzt
      $("dList").innerHTML = groups.map(g => `<li class="dgroup"><details><summary>${esc(g.name)} <span class="muted small">${g.items.length}</span></summary><ul class="dsublist">${g.items.map(card).join("")}</ul></details></li>`).join("");
    }
  }

  function open(id) {
    const i = view.list.findIndex(x => x.id === id);
    view.idx = i >= 0 ? i : 0;
    if (i < 0) view.list = all;
    showDetail(i >= 0 ? view.list[i] : all.find(x => x.id === id));
  }

  let shownItem = null;
  function showDetail(it, scroll = true) {
    if (!it) return;
    if (hasAudio(it)) prepareSegs(it).p.catch(() => {});
    $("dHome").hidden = true; $("dDetail").hidden = false;
    const learned = Boolean(q().learned[it.id]);
    $("dDetail").innerHTML = `
      <button type="button" class="btn link qback" data-dback>${lt("dBack")}</button>
      <div><h2 class="dhead">${esc(it.title)}</h2><span class="small muted">${esc(it.src === "quran" ? lt("dFromQuran") : lt("dHisnNr", { list: [it.n, ...(it.also || []).map(a => a.n)].join(` ${lt("dAnd")} `) }))}</span></div>
      ${it.note ? `<p class="hint small">${esc(it.note)}</p>` : ""}
      ${(it.also || []).map(a => `<p class="hint small">${esc(lt("dAlso", { c: chapName[a.c] || "", n: a.n }))}${a.note ? ` – ${esc(a.note)}` : ""}</p>`).join("")}
      ${(it.parts || []).map(p => p.hinweis ? `<p class="hint small">${esc(p.de)}</p>` : `<section class="panel dpart${hide ? " dhide" : ""}">
        <p class="dar big" lang="ar" dir="rtl">${esc(p.ar)}</p>
        ${p.rep > 1 ? `<span class="dbadge">${esc(lt("dRepSay", { n: p.rep }))}</span>` : ""}
        <div class="dfield dtr"><span class="t">${lt("dTr")}</span><p>${esc(p.tr || "–")}</p></div>
        <div class="dfield"><span class="t">${lt("dMeaning")}</span><p>${esc(p.de)}</p></div>
        ${p.key ? `<span class="small muted">${esc(lt("quranRef", { k: p.key }))}</span>` : ""}
      </section>`).join("")}
      <p class="small muted">${esc(lt("dSource", { s: it.ref || "–" }))}${(it.also || []).filter(a => a.ref && a.ref !== it.ref).map(a => ` · ${esc(lt("dNr", { n: a.n }))}: ${esc(a.ref)}`).join("")} · ${esc(lt(it.src === "hisn" ? "dDeOwn" : "deBub"))}</p>
      ${hasAudio(it) ? `<div class="daudio">
        <button type="button" class="btn primary" id="dPlay">${ICON.playSm}<span>${lt("dPlay")}</span></button>
        <div class="chips" role="group" aria-label="${esc(lt("dRepeat"))}">${[[1, "1×"], [3, "3×"], [0, "∞"]].map(([n, l]) =>
          `<button type="button" class="chip mini" data-dloop="${n}" aria-pressed="${loopsWanted === n}">${l}</button>`).join("")}</div>
        <span class="small muted">${lt(it.src === "hisn" ? "dReader" : "dRecitation")}</span>
        ${it.audio_note ? `<span class="small muted">${esc(it.audio_note)}</span>` : ""}
      </div>` : ""}
      <div class="dlearn">
        <label class="dtoggle"><input type="checkbox" id="dHide" ${hide ? "checked" : ""}> ${lt("dHide")}</label>
        <button type="button" class="btn ${learned ? "outline" : "primary"}" data-dlearned="${esc(it.id)}">${learned ? `✓ ${lt("dLearned")}` : lt("dLearned")}</button>
      </div>
      <div class="dnav">
        <button type="button" class="btn link" data-dprev ${view.idx <= 0 ? "disabled" : ""}>${lt("dPrev")}</button>
        <button type="button" class="btn link" data-dnext ${view.idx >= view.list.length - 1 ? "disabled" : ""}>${lt("dNext")}</button>
      </div>`;
    $("dHide").onchange = e => { hide = e.target.checked; showDetail(it); };
    if (current !== it.id) { au.pause(); current = it.id; }
    shownItem = it;
    renderAudio();
    if (scroll) window.scrollTo(0, 0);
  }

  function back() { au.pause(); $("dDetail").hidden = true; $("dHome").hidden = false; render(); }

  $("dView").addEventListener("click", async e => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.dua) return open(b.dataset.dua);
    if (b.dataset.topic) { topic = topic === b.dataset.topic ? "" : b.dataset.topic; $("dSearch").value = ""; return render(); }
    if ("dback" in b.dataset) return back();
    if ("dprev" in b.dataset && view.idx > 0) { view.idx--; return showDetail(view.list[view.idx]); }
    if ("dnext" in b.dataset && view.idx < view.list.length - 1) { view.idx++; return showDetail(view.list[view.idx]); }
    if (b.id === "dPlay") {
      const it = view.list[view.idx] || all.find(x => x.id === current);
      if (!au.paused) return au.pause();
      // nur fortsetzen, wenn die geladene Aufnahme wirklich zu dieser Dua gehört
      if (queue.length && queueId === `${it.id}|${store().quran?.reciter}` && au.currentTime > 0 && !au.ended && !finished) return au.play().catch(() => {});
      current = it.id;
      const want = it.id, pre = prepareSegs(it);
      const segs = pre.val || await pre.p;
      if (current !== want) return; // inzwischen andere Dua gewählt
      return playList(segs, loopsWanted);
    }
    if (b.dataset.dloop !== undefined) {
      loopsWanted = +b.dataset.dloop;
      syncLoop();
      b.parentElement.querySelectorAll("[data-dloop]").forEach(x => x.setAttribute("aria-pressed", String(+x.dataset.dloop === loopsWanted)));
      return;
    }
    if (b.dataset.dlearned) {
      const id = b.dataset.dlearned, l = q().learned;
      if (l[id]) delete l[id]; else l[id] = Date.now();
      onActivity(); // „Duas gelernt“ zählt nur das Abhaken als auswendig gelernt
      save();
      return showDetail(view.list[view.idx] || all.find(x => x.id === id));
    }
  });
  $("dSearch").addEventListener("input", () => { topic = ""; render(); });

  // Sprache gewechselt: offene Ansicht neu zeichnen (ohne zu scrollen)
  function relang() {
    if (!data) return;
    if (!$("dDetail").hidden && shownItem) showDetail(shownItem, false); else render();
  }

  return { relang, counts: async () => { await load(); return { n: all.filter(i => i.kind !== "info" && q().learned[i.id]).length, t: all.filter(i => i.kind !== "info").length }; },
    shown: () => load().catch(() => { $("dList").innerHTML = `<li class="empty">${lt("dLoadErr")}</li>`; }) };
}
