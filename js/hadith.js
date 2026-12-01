// Tab „Lernen“ – Bereich Hadithe: Sahih al-Bukhari und Sahih Muslim nach Büchern/Kapiteln,
// schlaue Suche, Lese-Tracker. Doppelungen (Nebenketten, Wiederholungen, in beiden Sammlungen) nur einmal.
import { lt, learnLang } from "./learn-i18n.js";
import { logOnce } from "./activity.js";

const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const COLL = { bukhari: "Bukhari", muslim: "Muslim" };
const PAGE = 40;

// Arabisch ohne Vokalzeichen, Latein ohne Akzente – für die Suche
export function normAr(s) {
  return String(s).replace(/[ؐ-ًؚ-ٰٟۖ-ۭـ]/g, "")
    .replace(/[أإآٱ]/g, "ا").replace(/ى/g, "ي").replace(/ة/g, "ه").replace(/[^ء-ي0-9 ]+/g, " ");
}
export function normLat(s) {
  return String(s).toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "").replace(/ß/g, "ss").replace(/[ʿʾ'`’]/g, "");
}

// Deutsche Suchwörter → englische Begriffe der Quelle (die deutsche Übersetzung ist noch nicht vollständig)
const SYN = {
  gebet: ["prayer", "pray", "salat"], beten: ["pray", "prayer"], fasten: ["fast", "fasting", "ramadan"], ramadan: ["ramadan"],
  absicht: ["intention", "intentions"], eltern: ["parents", "mother", "father"], mutter: ["mother"], vater: ["father"],
  waschung: ["ablution", "wudu"], wudu: ["ablution"], almosen: ["charity", "zakat", "sadaqa"], zakat: ["zakat"], spende: ["charity", "sadaqa"],
  wissen: ["knowledge"], glaube: ["faith", "belief", "iman"], paradies: ["paradise"], holle: ["hell", "fire"], feuer: ["fire"],
  ehe: ["marriage", "marry", "wife", "husband"], heirat: ["marriage", "marry"], frau: ["woman", "wife"], kinder: ["children", "child"],
  nachbar: ["neighbor", "neighbour"], geduld: ["patience", "patient"], luge: ["lie", "lying"], wahrheit: ["truth", "truthful"],
  reue: ["repent", "repentance"], vergebung: ["forgive", "forgiveness"], tod: ["death", "die"], krank: ["sick", "illness", "disease"],
  krankheit: ["sick", "illness", "disease"], hadsch: ["hajj", "pilgrimage"], pilgerfahrt: ["hajj", "pilgrimage"], reise: ["journey", "travel"],
  handel: ["trade", "sale", "sell", "buy"], essen: ["eat", "food", "meal"], trinken: ["drink"], kleidung: ["clothes", "garment", "dress"],
  freitag: ["friday", "jumu"], moschee: ["mosque"], koran: ["quran", "qur'an"], engel: ["angel", "angels"], prophet: ["prophet"],
  zorn: ["anger", "angry"], wut: ["anger", "angry"], neid: ["envy", "jealous"], hochmut: ["pride", "arrogance"], sunde: ["sin", "sins"],
  gutes: ["good", "deeds"], taten: ["deeds"], schlaf: ["sleep"], traum: ["dream"], gruss: ["greet", "salam", "greeting"], salam: ["salam", "greet"],
  dua: ["invoke", "invocation", "supplication"], bittgebet: ["invoke", "invocation", "supplication"], dhikr: ["remembrance", "dhikr"],
  barmherzigkeit: ["mercy", "merciful"], gerechtigkeit: ["justice", "just"], schulden: ["debt", "debts"], zins: ["riba", "usury", "interest"],
  waise: ["orphan"], waisen: ["orphan", "orphans"], tiere: ["animal", "animals"], hund: ["dog"], katze: ["cat"], wasser: ["water"]
};

export function hadithStore(st) {
  st.hadith ||= {};
  const h = st.hadith;
  h.coll ||= "bukhari";
  h.read ||= {};
  h.show ||= { ar: true, de: true, en: false };
  h.all ??= false;
  return h;
}

// Kanonische ID für den Tracker: Nebenkette/Wiederholung → Haupt-Hadith; Muslim & Bukhari gemeinsam → Bukhari.
// main = Haupt-Hadith einer Nebenkette (aus demselben Buch), falls bekannt
export function canon(coll, h, main) {
  if (h.of) return main ? canon(coll, main) : h.of;
  if (h.rep) return h.rep;
  if (coll === "muslim" && h.agreed) return h.agreed;
  return h.id;
}

// Treffer bewerten (rein, testbar): Wörter (mit Synonymen) in Deutsch/Englisch/Arabisch
export function scoreHadith(entry, query) {
  // Arabische Eingabe: alle Wörter müssen im Arabischen (ohne Vokalzeichen) vorkommen
  if (/[\u0621-\u064A]/.test(query)) {
    const ws = normAr(query).split(/\s+/).filter(w => w.length > 1);
    if (!ws.length || !ws.every(w => entry.ar.includes(w))) return 0;
    return 5 * ws.length;
  }
  const q = normLat(query).trim();
  const words = q.split(/\s+/).filter(w => w.length > 1);
  if (!words.length) return 0;
  let sc = 0;
  for (const w of words) {
    const alts = [w, ...(SYN[w] || []), ...Object.entries(SYN).filter(([k]) => k.length > 3 && w.length > 3 && (k.startsWith(w) || w.startsWith(k))).flatMap(([, v]) => v)]
      .map(a => a.replace(/[^a-z0-9]/g, "")).filter(Boolean);
    const hitDe = entry.de && entry.de.includes(w);
    const hitEn = alts.some(a => new RegExp(`\\b${a}`).test(entry.en));
    if (hitDe) sc += 4; else if (hitEn) sc += 3; else return 0; // jedes Wort muss vorkommen
  }
  return sc;
}

export function initHadith({ store, save, onActivity = () => {} }) {
  let index = null;
  const books = new Map(); // "coll:b" → Daten
  let view = { coll: "", b: 0, data: null, shown: 0, list: [] };
  let searchIdx = null, searchToken = 0, observer = null, posTimer = 0;
  const S = () => hadithStore(store());

  async function loadIndex() {
    if (!index) index = await fetch("data/hadith/index.json").then(r => { if (!r.ok) throw new Error(r.status); return r.json(); });
    return index;
  }
  async function loadBook(coll, b) {
    const k = `${coll}:${b}`;
    if (!books.has(k)) books.set(k, fetch(`data/hadith/${coll}/${b}.json`).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).then(d => {
      const byId = new Map(d.h.map(h => [h.id, h]));
      for (const h of d.h) h._k = canon(coll, h, h.of ? byId.get(h.of) : null);
      return d;
    }));
    try { return await books.get(k); } catch (e) { books.delete(k); throw e; }
  }

  const bookTitle = (coll, b) => index[coll].books.find(x => x.b === b);
  // Buchtitel: Deutsch (falls vorhanden) nur in deutscher Oberfläche, sonst der englische Titel der Quelle
  const bookName = bk => (learnLang() === "de" ? bk.de || bk.en : bk.en || bk.de) || "";
  // englischer Titel zusätzlich nur, wenn oben der deutsche steht
  const bookMeta = (coll, bt, data) => `${index[coll].title}${learnLang() === "de" ? ` · ${bt ? bt.en : ""}` : ""} · ${lt("hCount", { n: data.h.filter(h => isMain(h, coll)).length })}`;
  // Hauptansicht ohne Doppelungen: keine Nebenketten, keine Wiederholungen,
  // bei Muslim keine Hadithe, die auch Bukhari hat (Muttafaqun ʿalaih – dort einmal gezeigt)
  const isMain = (h, coll) => !h.of && !h.rep && !(coll === "muslim" && h.agreed);
  const isRead = (coll, h) => Boolean(S().read[h._k || canon(coll, h)]);

  // ---------- Übersicht ----------
  function renderHome() {
    const s = S();
    $("hHome").hidden = false; $("hBook").hidden = true;
    document.querySelectorAll("[data-hcoll]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.hcoll === s.coll)));
    const readN = Object.keys(s.read).length;
    $("hCount").textContent = lt("hadithRead", { n: readN, t: index.unique_all ?? "" });
    const p = s.pos;
    $("hResume").hidden = !p;
    if (p) {
      const bt = bookTitle(p.coll, p.b);
      $("hResumePos").textContent = `${COLL[p.coll]} ${p.n} · ${bt ? bookName(bt) : ""}`;
    }
    const perBook = {};
    for (const v of Object.values(s.read)) if (typeof v === "string") perBook[v] = (perBook[v] || 0) + 1;
    $("hBooks").innerHTML = index[s.coll].books.map(bk => `<li><button type="button" class="qrow" data-hbook="${bk.b}">
        <span class="qn">${bk.b}</span>
        <span class="qname">${esc(bookName(bk))}<small>${learnLang() === "de" ? `${esc(bk.en)} · ` : ""}${esc(bk.range || (bk.first != null ? `${bk.first}–${bk.last}` : ""))}${perBook[`${s.coll}:${bk.b}`] ? ` · <span class="ok">✓ ${perBook[`${s.coll}:${bk.b}`]}</span>` : ""}</small></span>
        <span class="qar" lang="ar">${esc(bk.ar || "")}</span>
      </button></li>`).join("");
    $("hCredits").textContent = lt("hCredits");
  }

  // ---------- Buch ----------
  function card(coll, h, chap) {
    const s = S();
    const read = isRead(coll, h);
    const other = coll === "bukhari" ? "muslim" : "bukhari";
    const num = id => String(id).replace(/^[a-z]/, "");
    const notes = [];
    // Verweise als Sprung zum anderen Eintrag (auch in anderem Buch/anderer Sammlung)
    const link = (txt, c, b, id) => b != null ? `<button type="button" class="btn link hjump" data-hopen="${c}:${b}:${esc(id)}">${esc(txt)} ›</button>` : esc(txt);
    if (h.agreed) notes.push(link(lt("hAgreed", { c: COLL[other], n: h.agreed_n || num(h.agreed) }), other, h.agreed_b, h.agreed));
    if (h.of) notes.push(link(lt("hOf", { n: num(h.of) }), coll, h.of_b, h.of));
    if (h.alt?.length) notes.push(esc(lt("hAlt", { list: h.alt.join(", ") })));
    if (h.rep) notes.push(link(lt("hRep", { n: h.rep_n || num(h.rep) }), "bukhari", h.rep_b, h.rep));
    if (h.reps?.length) notes.push(esc(lt("hRepAlso", { list: h.reps.join(", ") })));
    // gemeinsamer Hadith, dessen Gegenstück dort eine Wiederholung ist: sichtbar lassen, verlinken
    for (const id of [...(h.agreed_more || []), ...(h.agreed_see || [])]) {
      const c = id[0] === "m" ? "muslim" : "bukhari";
      notes.push(`<button type="button" class="btn link hjump" data-hfind="${c}:${esc(id)}">${esc(lt("hAgreed", { c: COLL[c], n: id.slice(1) }))} ›</button>`);
    }
    // gleicher Inhalt, aber eigene Überlieferung (z. B. anderer Gefährte): sichtbar lassen, nur verweisen
    if (h.see?.length) notes.push(`${esc(lt("hSee"))} ${h.see.map(id => { const c = id[0] === "m" ? "muslim" : "bukhari"; const n = id.slice(1).replace(/^0-/, "Muqaddima ");
      return `<button type="button" class="btn link hjump" data-hfind="${c}:${esc(id)}">${esc(c === coll ? n : `${COLL[c]} ${n}`)}</button>`; }).join(", ")}`);
    const showEn = s.show.en || (s.show.de && (!h.de || h.de_part)); // Auszug: vollständiger Text auf Englisch dazu
    return `${chap ? `<h3 class="hchap">${esc(chap.en || "")}${chap.ar ? ` <span class="qar" lang="ar">${esc(chap.ar)}</span>` : ""}</h3>` : ""}
      <article class="panel hcard${h.of || h.rep || (coll === "muslim" && h.agreed) ? " hsub" : ""}" id="h-${esc(h.id)}" data-hid="${esc(h.id)}">
        <div class="hhead"><strong>${COLL[coll]} ${esc(h.n)}</strong>${read ? `<span class="ok small">✓ ${lt("hRead")}</span>` : ""}</div>
        ${notes.map(n => `<p class="small muted hnote">${n}</p>`).join("")}
        ${s.show.ar ? `<p class="har" lang="ar" dir="rtl">${esc(h.ar)}</p>` : ""}
        ${s.show.de && h.de ? `<div class="dfield"><p>${esc(h.de)}</p><span class="small muted">${lt(h.de_src === "HadeethEnc" ? "hDeSrcHe" : "hDeSrcOwn")}</span></div>` : ""}
        ${s.show.de && h.de_note ? `<p class="small hint"><strong>${lt("hNote")}:</strong> ${esc(h.de_note)}</p>` : ""}
        ${showEn ? `<div class="dfield">${s.show.de && !h.de ? `<span class="small muted">${lt("hDeMissing")}</span>` : s.show.de && h.de_part && !s.show.en ? `<span class="small muted">${lt("hDePart")}</span>` : ""}<p lang="en">${esc(h.en)}</p>${h.en_note ? `<p class="small hint">${esc(h.en_note)}</p>` : ""}</div>` : ""}
        <button type="button" class="btn ${read ? "outline" : "primary"} hreadbtn" data-hread="${esc(h.id)}">${read ? `✓ ${lt("hRead")}` : lt("hMarkRead")}</button>
      </article>`;
  }

  function renderBookList(upto = 0) {
    const { coll, data } = view;
    const s = S();
    view.list = data.h.filter(h => s.all || isMain(h, coll));
    view.shown = Math.min(view.list.length, Math.max(view.shown || PAGE, upto));
    const chaps = new Map((data.chapters || []).map(c => [c.c, c]));
    let lastC = null, html = "";
    for (const h of view.list.slice(0, view.shown)) {
      const ch = h.c != null && h.c !== lastC ? chaps.get(h.c) : null;
      lastC = h.c ?? lastC;
      html += card(coll, h, ch);
    }
    $("hList").innerHTML = html;
    $("hMore").hidden = view.shown >= view.list.length;
    observe();
  }

  async function openBook(coll, b, focusId) {
    $("hHome").hidden = true; $("hBook").hidden = false;
    $("hList").innerHTML = `<p class="muted">${lt("hLoading")}</p>`;
    $("hMore").hidden = true;
    const data = await loadBook(coll, b);
    view = { coll, b, data, shown: 0, list: [] };
    const bt = bookTitle(coll, b);
    $("hTitle").textContent = bt ? bookName(bt) : `${COLL[coll]} ${b}`;
    $("hMeta").textContent = bookMeta(coll, bt, data);
    $("hTitleAr").textContent = bt?.ar || "";
    const s = S();
    for (const k of ["ar", "de", "en"]) $(`hShow${k[0].toUpperCase()}${k[1]}`).setAttribute("aria-pressed", String(s.show[k]));
    $("hAllBtn").setAttribute("aria-pressed", String(s.all));
    let upto = 0;
    if (focusId) {
      let f = data.h.find(h => h.id === focusId);
      if (f && !s.all && !isMain(f, coll)) { s.all = true; $("hAllBtn").setAttribute("aria-pressed", "true"); } // Nebenkette gezielt geöffnet
      upto = (s.all ? data.h : data.h.filter(h => isMain(h, coll))).findIndex(h => h.id === focusId) + 1;
    }
    renderBookList(upto);
    if (focusId) document.getElementById(`h-${focusId}`)?.scrollIntoView({ block: "start" });
    else window.scrollTo(0, 0);
  }

  // Lesestand: oberster sichtbarer Hadith
  function observe() {
    observer?.disconnect();
    if (!("IntersectionObserver" in window)) return;
    observer = new IntersectionObserver(es => {
      const vis = es.filter(e => e.isIntersecting).map(e => e.target);
      if (!vis.length || $("hBook").hidden) return;
      const el = vis.sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top)[0];
      const h = view.data?.h.find(x => x.id === el.dataset.hid);
      if (!h) return;
      clearTimeout(posTimer);
      posTimer = setTimeout(() => { S().pos = { coll: view.coll, b: view.b, id: h.id, n: h.n }; save(); }, 800);
    }, { rootMargin: "-20% 0px -60% 0px" });
    $("hList").querySelectorAll(".hcard").forEach(el => observer.observe(el));
  }

  // ---------- Suche ----------
  async function buildSearch(progress) {
    if (searchIdx) return searchIdx;
    await loadIndex();
    const out = [];
    const jobs = [];
    for (const coll of ["bukhari", "muslim"]) for (const bk of index[coll].books) jobs.push([coll, bk.b]);
    let done = 0;
    // in kleinen Gruppen laden (Mobilfunk schonen)
    for (let i = 0; i < jobs.length; i += 8) {
      await Promise.all(jobs.slice(i, i + 8).map(async ([coll, b]) => {
        const d = await loadBook(coll, b);
        for (const h of d.h) {
          if (!isMain(h, coll)) continue; // gemeinsame Hadithe nur einmal (bei Bukhari)
          out.push({ coll, b, h, de: normLat(h.de || ""), en: normLat(h.en || ""), ar: normAr(h.ar || "") });
        }
        progress(++done, jobs.length);
      }));
    }
    searchIdx = out;
    return out;
  }

  async function runSearch() {
    const qy = $("hSearch").value.trim();
    const tok = ++searchToken;
    if (!qy) { $("hHint").textContent = ""; $("hResults").innerHTML = ""; $("hResults").hidden = true; $("hBooksWrap").hidden = false; return; }
    $("hResults").hidden = false; $("hBooksWrap").hidden = true;
    const idx = await buildSearch((d, t) => { if (tok === searchToken) $("hHint").textContent = `${lt("hSearchLoading")} ${Math.round(d / t * 100)} %`; });
    if (tok !== searchToken) return;
    // Nummer direkt: „1907“, „Muslim 8a“, „Bukhari 1“
    const m = normLat(qy).match(/^(bu\w*|mu\w*)?\s*(\d+[a-z]?)$/);
    let hits;
    if (m) {
      const coll = m[1]?.startsWith("mu") ? ["muslim"] : m[1] ? ["bukhari"] : ["bukhari", "muslim"];
      hits = [];
      for (const c of coll) for (const [k, p] of books) {
        if (!k.startsWith(c + ":")) continue;
        const d = await p;
        for (const h of d.h) if (String(h.n) === m[2] || (h.alt || []).includes(m[2])) hits.push({ coll: c, b: d.b, h });
      }
    } else {
      hits = idx.map(e => [scoreHadith(e, qy), e]).filter(([sc]) => sc > 0).sort((a, b) => b[0] - a[0]).map(x => x[1]);
    }
    $("hHint").textContent = `${lt("hHits", { n: hits.length })} · ${lt("hSearchAll")}`;
    $("hResults").innerHTML = hits.slice(0, 60).map(({ coll, b, h }) => {
      const txt = h.de || h.en || "";
      return `<li><button type="button" class="dcard" data-hopen="${coll}:${b}:${esc(h.id)}">
        <span class="dtitle">${COLL[coll]} ${esc(h.n)}${h.agreed ? ` · ${lt("hAgreedShort")}` : ""}${isRead(coll, h) ? ` <span class="dbadge">✓</span>` : ""}</span>
        <span class="dsub">${esc(txt.slice(0, 180))}${txt.length > 180 ? " …" : ""}</span>
        <span class="dref">${esc(bookName(bookTitle(coll, b) || {}))}</span>
      </button></li>`;
    }).join("") || `<li class="empty">${lt("hNoHits")}</li>`;
  }

  // ---------- Bedienung ----------
  $("hView").addEventListener("click", async e => {
    const b = e.target.closest("button");
    if (!b) return;
    const s = S();
    if (b.dataset.hcoll) { s.coll = b.dataset.hcoll; save(); return renderHome(); }
    if (b.dataset.hbook) return openBook(s.coll, +b.dataset.hbook);
    if (b.dataset.hopen) { const [c, bk, id] = b.dataset.hopen.split(":"); return openBook(c, +bk, id); }
    if (b.dataset.hfind) {
      // Verweis öffnen: Buch des Ziels über die geladenen Bücher finden
      const [c, id] = b.dataset.hfind.split(":");
      b.disabled = true;
      await buildSearch(() => {});
      for (const [k, p] of books) {
        if (!k.startsWith(c + ":")) continue;
        const d = await p;
        if (d.h.some(h => h.id === id)) return openBook(c, d.b, id);
      }
      b.disabled = false;
      return;
    }
    if (b.dataset.hread) {
      const h = view.data.h.find(x => x.id === b.dataset.hread);
      const k = h._k || canon(view.coll, h);
      if (s.read[k]) delete s.read[k];
      else { s.read[k] = `${view.coll}:${view.b}`; logOnce(store(), "h", k); onActivity(); }
      save();
      const el = $(`h-${h.id}`);
      if (el) el.outerHTML = card(view.coll, h, null);
      observe();
      return;
    }
    switch (b.id) {
      case "hBack": $("hBook").hidden = true; renderHome(); window.scrollTo(0, 0); return;
      case "hMore": view.shown += PAGE; return renderBookList();
      case "hResume": if (s.pos) return openBook(s.pos.coll, s.pos.b, s.pos.id); return;
      case "hShowAr": case "hShowDe": case "hShowEn": {
        const k = b.id.slice(5).toLowerCase();
        s.show[k] = !s.show[k]; save();
        b.setAttribute("aria-pressed", String(s.show[k]));
        return renderBookList();
      }
      case "hAllBtn": s.all = !s.all; save(); b.setAttribute("aria-pressed", String(s.all)); return renderBookList();
    }
  });
  let st = 0;
  $("hSearch").addEventListener("input", () => { clearTimeout(st); st = setTimeout(runSearch, 250); });

  // Sprache gewechselt: offene Ansicht neu zeichnen
  function relang() {
    if (!index) return;
    if (!$("hBook").hidden && view.data) {
      const bt = bookTitle(view.coll, view.b);
      $("hTitle").textContent = bt ? bookName(bt) : `${COLL[view.coll]} ${view.b}`;
      $("hMeta").textContent = bookMeta(view.coll, bt, view.data);
      renderBookList();
    } else if ($("hBook").hidden) {
      renderHome();
      if ($("hSearch").value.trim()) runSearch();
    }
  }

  return {
    relang,
    async shown() {
      try {
        await loadIndex();
        if ($("hBook").hidden) renderHome();
      } catch { $("hBooks").innerHTML = `<li class="empty">${lt("hLoadErr")}</li>`; }
    },
    readCount: () => Object.keys(S().read).length,
    total: () => index?.unique_all,
    resume: () => { const p = S().pos; return p ? openBook(p.coll, p.b, p.id) : null; },
    loadIndex
  };
}
