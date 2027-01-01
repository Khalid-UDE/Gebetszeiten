// Tagesaktivität für „Heute“: Zähler je Tag, Ziele, Serie. Alles lokal im Gerät.
export const GOALS = [
  { k: "qh", def: 20, steps: [0, 5, 10, 20, 50, 100] },
  { k: "r", def: 2, steps: [0, 1, 2, 5, 10, 20] },
  { k: "ql", def: 3, steps: [0, 1, 3, 5, 10] },
  { k: "h", def: 3, steps: [0, 1, 3, 5, 10] },
  { k: "d", def: 1, steps: [0, 1, 3, 5] }
];

export function dayKey(d = new Date()) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function activity(st) {
  st.activity ||= {};
  st.activity.log ||= {};
  st.activity.goals ||= {};
  for (const g of GOALS) st.activity.goals[g.k] ??= g.def;
  return st.activity;
}

// Zähler erhöhen; alte Tage (über 400) werden entfernt
export function logActivity(st, key, n = 1, now = new Date()) {
  const a = activity(st);
  const k = dayKey(now);
  const day = (a.log[k] ||= {});
  day[key] = (day[key] || 0) + n;
  const keys = Object.keys(a.log);
  if (keys.length > 400) keys.sort().slice(0, keys.length - 400).forEach(x => delete a.log[x]);
  return day[key];
}

// Nur einmal pro Tag und Sache zählen (z. B. derselbe Hadith mehrmals abgehakt)
export function logOnce(st, key, id, now = new Date()) {
  const a = activity(st);
  const day = (a.log[dayKey(now)] ||= {});
  const ids = (day[`${key}_ids`] ||= []);
  if (ids.includes(id)) return day[key] || 0;
  ids.push(id);
  return logActivity(st, key, 1, now);
}

// Lesezeichen versetzt: heute gelesene Seiten = Abstand zur Seite, an der der Tag begann.
// Alles vor dem Lesezeichen gilt als gelesen, das allererste zählt also ab Seite 1 (Seite 6 = 6 Seiten).
// Zu weit vorn gesetzt korrigiert sich von selbst. Zurückgesetzt: ab dort wird neu gezählt –
// außer es war nur vertippt (gleich danach wieder an oder hinter dem alten Startpunkt).
const SLIP_MS = 10 * 60000;
export function logPage(st, from, to, now = new Date()) {
  const a = activity(st);
  const day = (a.log[dayKey(now)] ||= {});
  if (from === 604 && to < from) day.r0 = -(day.r || 0); // Koran zu Ende gelesen, neuer Durchgang
  day.r0 ??= from ?? 0;
  if (day.rb && to >= day.rb.r0 && now - day.rb.t < SLIP_MS) { day.r0 = day.rb.r0; delete day.rb; }
  if (to < day.r0) { day.rb = { r0: day.rb && now - day.rb.t < SLIP_MS ? day.rb.r0 : day.r0, t: +now }; day.r0 = to; }
  day.r = Math.max(0, to - day.r0);
  return day.r;
}

// Nachtragen: Lesezeichen vorhanden, aber noch nie eine Seite gezählt (das erste galt früher nur als Startpunkt)
export function creditFirstMark(st, mark) {
  const a = activity(st);
  if (!mark?.p || Object.values(a.log).some(d => d.r > 0)) return false;
  const day = (a.log[dayKey(new Date(mark.t || Date.now()))] ||= {});
  day.r0 = 0; day.r = mark.p; delete day.rb;
  return true;
}

// Sure mit n Versen: sind alle Verse abgehakt, gilt sie als gelernt (Zeitpunkt = letzter Haken)
export function completeSurah(q, s, n) {
  if (q.learned[s]) return true;
  let last = 0;
  for (let a = 1; a <= n; a++) {
    const t = q.memorized[`${s}:${a}`];
    if (!t) return false;
    last = Math.max(last, t);
  }
  if (n > 0) q.learned[s] = last;
  return n > 0;
}

// Ein Tag zählt, wenn mindestens ein (eingeschaltetes) Tagesziel erreicht ist
export function dayDone(a, k) {
  const day = a.log[k];
  if (!day) return false;
  return GOALS.some(g => a.goals[g.k] > 0 && (day[g.k] || 0) >= a.goals[g.k]);
}

// Serie: aufeinanderfolgende erledigte Tage bis heute (heute darf noch offen sein)
export function streak(a, now = new Date()) {
  const d = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  let n = 0;
  if (!dayDone(a, dayKey(d))) d.setDate(d.getDate() - 1);
  while (dayDone(a, dayKey(d))) { n++; d.setDate(d.getDate() - 1); }
  return n;
}
