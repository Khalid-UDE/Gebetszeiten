// Tab „Lernen“ – Bereich „Wunder des Korans“: Einträge mit Versen, Erklärung und ehrlicher Einordnung
// (klassisch anerkannt · verbreitete Deutung · umstritten).
import { lt } from "./learn-i18n.js";
import { loadSurah } from "./quran.js";

const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const AR = "٠١٢٣٤٥٦٧٨٩";
const arNum = n => String(n).replace(/\d/g, d => AR[d]);

// Verse zu Bereichen zusammenfassen: [[30,2],[30,3],[30,4]] → "30:2–4"
export function verseLabel(vs) {
  const out = [];
  for (const [s, a] of vs) {
    const last = out.at(-1);
    if (last && last.s === s && last.to === a - 1) last.to = a; else out.push({ s, from: a, to: a });
  }
  return out.map(r => `${r.s}:${r.from}${r.to > r.from ? `–${r.to}` : ""}`).join(", ");
}

export function initWunder({ store, save }) {
  let data = null, kat = "", openId = null;
  const S = () => { const st = store(); st.wunder ||= { read: {} }; return st.wunder; };

  // Suren im Speicher halten (mehrere Einträge zitieren dieselben Suren)
  const cache = new Map();
  const surah = s => {
    if (!cache.has(s)) cache.set(s, loadSurah(s).then(d => new Map(d.v.map(v => [v.a, v]))).catch(e => { cache.delete(s); throw e; }));
    return cache.get(s);
  };

  async function load() {
    if (!data) data = await fetch("data/wunder/wunder.json").then(r => { if (!r.ok) throw new Error(r.status); return r.json(); });
    return data;
  }

  // Kategorie-Name: übersetzt, sonst wie in den Daten
  const katName = k => { const s = lt(`wKat_${k}`); return s === `wKat_${k}` ? k : s; };
  const badge = st => `<span class="wbadge w-${esc(st)}">${esc(lt(`wStatus_${st}`))}</span>`;

  function renderHome() {
    $("wHome").hidden = false; $("wDetail").hidden = true;
    const s = S();
    const kats = [...new Set(data.items.map(i => i.kat))];
    $("wIntro").textContent = data.intro;
    $("wKats").innerHTML = [["", lt("wAll")], ...kats.map(k => [k, katName(k)])].map(([k, l]) =>
      `<button type="button" class="chip mini" data-wkat="${esc(k)}" aria-pressed="${k === kat}">${esc(l)}</button>`).join("");
    const readN = data.items.filter(i => s.read[i.id]).length;
    $("wCount").textContent = lt("wunderRead", { n: readN, t: data.items.length });
    $("wList").innerHTML = data.items.filter(i => !kat || i.kat === kat).map(i => `<li><button type="button" class="dcard" data-wopen="${esc(i.id)}">
        <span class="dtitle">${esc(i.title)}${s.read[i.id] ? ' <span class="dbadge">✓</span>' : ""}</span>
        <span class="dsub">${esc(i.text.slice(0, 120))}${i.text.length > 120 ? " …" : ""}</span>
        <span class="wrow">${badge(i.status)}<span class="dref">${esc(lt("quranRef", { k: verseLabel(i.verses) }))}</span></span>
      </button></li>`).join("");
  }

  async function openItem(id, scroll = true) {
    const it = data.items.find(i => i.id === id);
    if (!it) return;
    openId = id;
    $("wHome").hidden = true; $("wDetail").hidden = false;
    const read = Boolean(S().read[id]);
    // Text sofort zeigen, Verse nachladen (Suren-Dateien sind teils groß)
    $("wDetail").innerHTML = `
      <button type="button" class="btn link qback" data-wback>${lt("wBack")}</button>
      <div><h2 class="dhead">${esc(it.title)}</h2><span class="wrow">${badge(it.status)}<span class="small muted">${esc(katName(it.kat))}</span></span></div>
      <section class="panel dpart">
        <span class="t small muted">${lt("wVerses")} · ${esc(lt("quranRef", { k: verseLabel(it.verses) }))}</span>
        <div id="wVerses"><p class="small muted">…</p></div>
        <span class="small muted">${lt("deBub")}</span>
      </section>
      <p>${esc(it.text)}</p>
      <div class="hint wwhy w-${esc(it.status)}"><strong>${lt("wWhy")}:</strong> ${esc(it.einordnung)}</div>
      ${it.quellen?.length ? `<div class="small muted"><strong>${lt("wSources")}:</strong><ul class="wsrc">${it.quellen.map(q => `<li>${esc(q)}</li>`).join("")}</ul></div>` : ""}
      <button type="button" class="btn ${read ? "outline" : "primary"}" data-wread="${esc(id)}">${read ? `✓ ${lt("wRead")}` : lt("wMarkRead")}</button>`;
    if (scroll) window.scrollTo(0, 0);
    try {
      const surahs = await Promise.all([...new Set(it.verses.map(v => v[0]))].map(async s => [s, await surah(s)]));
      if (openId !== id || !$("wVerses")) return;
      const byS = new Map(surahs);
      $("wVerses").innerHTML = it.verses.map(([s, a]) => { const v = byS.get(s)?.get(a); return v ? `
          <p class="dar big" lang="ar" dir="rtl">${esc(v.w.join(" "))} ﴿${arNum(a)}﴾</p>
          <p class="wde"><span class="qdn">${s}:${a}</span> ${esc(v.de)}</p>` : ""; }).join("");
    } catch { if ($("wVerses")) $("wVerses").innerHTML = `<p class="small muted">${lt("wLoadErr")}</p>`; }
  }

  $("wView").addEventListener("click", e => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.wkat !== undefined) { kat = b.dataset.wkat; return renderHome(); }
    if (b.dataset.wopen) return openItem(b.dataset.wopen);
    if ("wback" in b.dataset) { openId = null; renderHome(); window.scrollTo(0, 0); return; }
    if (b.dataset.wread) {
      const r = S().read, id = b.dataset.wread;
      if (r[id]) delete r[id]; else r[id] = Date.now();
      save(); return openItem(id);
    }
  });

  return {
    // Sprache gewechselt: offene Ansicht neu zeichnen (ohne zu scrollen)
    relang() { if (!data) return; if (!$("wDetail").hidden && openId) openItem(openId, false); else if ($("wDetail").hidden) renderHome(); },
    async shown() {
      try { await load(); if ($("wDetail").hidden) renderHome(); } catch { $("wList").innerHTML = `<li class="empty">${lt("wLoadErr")}</li>`; }
    },
    counts: async () => { try { await load(); return { n: data.items.filter(i => S().read[i.id]).length, t: data.items.length }; } catch { return null; } }
  };
}
