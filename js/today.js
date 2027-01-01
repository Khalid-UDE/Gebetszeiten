// Tab „Lernen“ – Bereich „Heute“: Tagesziele, Serie, Woche und Weiter-Karten. Alles lokal.
import { lt } from "./learn-i18n.js";
import { GOALS, activity, dayKey, dayDone, streak } from "./activity.js";

const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const GOAL_LABEL = { qh: "goalQh", r: "goalR", ql: "goalQl", h: "goalH", d: "goalD" };

export function initToday({ store, save, locale = () => "de-DE", cards = async () => [], onGo = () => {}, hide = () => [] }) {
  // „Verse gelernt“ und „Duas gelernt“ zählen nur, was der Nutzer selbst bestätigt hat (Zeitpunkt des Abhakens)
  function syncConfirmed(a) {
    const st = store();
    const per = {};
    const add = (key, ts) => { if (!ts) return; const k = dayKey(new Date(ts)); (per[k] ||= { ql: 0, d: 0 })[key]++; };
    Object.values(st.quran?.memorized || {}).forEach(ts => add("ql", ts));
    Object.values(st.duas?.learned || {}).forEach(ts => add("d", ts));
    for (const k of new Set([...Object.keys(a.log), ...Object.keys(per)])) {
      const day = (a.log[k] ||= {});
      day.ql = per[k]?.ql || 0; day.d = per[k]?.d || 0;
      delete day.ql_ids; delete day.d_ids;
    }
  }

  async function render() {
    const a = activity(store());
    syncConfirmed(a);
    const today = a.log[dayKey()] || {};
    const n = streak(a);
    $("tStreak").textContent = n > 1 ? lt("streakDays", { n }) : n === 1 ? lt("streakOne") : lt("streakNone");
    $("tStreakHint").textContent = lt("streakHint");
    // Woche: Mo–So der aktuellen Woche
    const now = new Date();
    const mon = new Date(now.getFullYear(), now.getMonth(), now.getDate() - ((now.getDay() + 6) % 7));
    const fmt = new Intl.DateTimeFormat(locale(), { weekday: "narrow" });
    $("tWeek").innerHTML = Array.from({ length: 7 }, (_, i) => {
      const d = new Date(mon.getFullYear(), mon.getMonth(), mon.getDate() + i);
      const k = dayKey(d), done = dayDone(a, k), isToday = k === dayKey(now), future = d > now;
      return `<span class="tday${done ? " done" : ""}${isToday ? " today" : ""}${future ? " future" : ""}" title="${k}"><i></i>${esc(fmt.format(d))}</span>`;
    }).join("");
    $("tGoals").innerHTML = GOALS.filter(g => !hide().includes(g.k)).map(g => {
      const goal = a.goals[g.k], val = today[g.k] || 0;
      const pct = goal ? Math.min(100, (val / goal) * 100) : 0;
      return `<li class="tgoal${goal && val >= goal ? " reached" : ""}${goal ? "" : " off"}">
        <div class="tgoal-top"><span>${lt(GOAL_LABEL[g.k])}</span>
          <button type="button" class="chip mini" data-tgoal="${g.k}" aria-label="${lt("goalEdit")}">${goal ? lt("goalOf", { n: val, g: goal }) : lt("goalOff")}</button></div>
        <div class="qbar-track" aria-hidden="true"><div style="width:${pct}%"></div></div>
      </li>`;
    }).join("");
    const cs = await cards();
    $("tCards").innerHTML = cs.map(c => `<li><button type="button" class="tcard" data-tgo="${esc(c.go)}">
        <span class="lbl">${esc(c.label)}</span><strong>${esc(c.value)}</strong>${c.sub ? `<span class="small muted">${esc(c.sub)}</span>` : ""}
        ${c.pct != null ? `<span class="qbar-track" aria-hidden="true"><span style="width:${Math.min(100, c.pct)}%"></span></span>` : ""}
      </button></li>`).join("");
  }

  $("tView").addEventListener("click", e => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.tgoal) {
      const a = activity(store()), g = GOALS.find(x => x.k === b.dataset.tgoal);
      const i = g.steps.indexOf(a.goals[g.k]);
      a.goals[g.k] = g.steps[(i + 1) % g.steps.length];
      save(); return render();
    }
    if (b.dataset.tgo) return onGo(b.dataset.tgo);
  });

  return { render };
}
