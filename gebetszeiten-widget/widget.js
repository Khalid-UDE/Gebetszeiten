// Gebetszeiten: gleiche Berechnung wie die App (js/praytimes.js, Methode Muslim World League: Fajr 18°, Isha 17°, Asr Standard).
const KEYS = ["fajr", "sunrise", "dhuhr", "asr", "maghrib", "isha"];
const NAMES = { fajr: "Fajr", sunrise: "Shuruq", dhuhr: "Dhuhr", asr: "Asr", maghrib: "Maghrib", isha: "Isha" };
const FAJR = 18, ISHA = 17, MIN = 60000;

const d2r = d => d * Math.PI / 180, r2d = r => r * 180 / Math.PI;
const sin = d => Math.sin(d2r(d)), cos = d => Math.cos(d2r(d)), tan = d => Math.tan(d2r(d));
const asin = x => r2d(Math.asin(x)), acos = x => r2d(Math.acos(x)), atan2 = (y, x) => r2d(Math.atan2(y, x));
const acot = x => r2d(Math.atan(1 / x));
const fix = (a, b) => { a = a - b * Math.floor(a / b); return a < 0 ? a + b : a; };
const fixAngle = a => fix(a, 360), fixHour = a => fix(a, 24);
function julian(y, m, d) {
  if (m <= 2) { y -= 1; m += 12; }
  const A = Math.floor(y / 100), B = 2 - A + Math.floor(A / 4);
  return Math.floor(365.25 * (y + 4716)) + Math.floor(30.6001 * (m + 1)) + d + B - 1524.5;
}
function sunPos(jd) {
  const D = jd - 2451545.0;
  const g = fixAngle(357.529 + 0.98560028 * D);
  const q = fixAngle(280.459 + 0.98564736 * D);
  const L = fixAngle(q + 1.915 * sin(g) + 0.020 * sin(2 * g));
  const e = 23.439 - 0.00000036 * D;
  const RA = atan2(cos(e) * sin(L), cos(L)) / 15;
  return { eqt: q / 15 - fixHour(RA), decl: asin(sin(e) * sin(L)) };
}
function computeHours(y, m, d, lat, lng) {
  const jd = julian(y, m, d) - lng / (15 * 24);
  const midDay = t => fixHour(12 - sunPos(jd + t).eqt);
  const angleTime = (angle, t, ccw) => {
    const decl = sunPos(jd + t).decl, noon = midDay(t);
    const T = acos((-sin(angle) - sin(decl) * sin(lat)) / (cos(decl) * cos(lat))) / 15;
    return noon + (ccw ? -T : T);
  };
  const asrTime = t => { const decl = sunPos(jd + t).decl; return angleTime(-acot(1 + tan(Math.abs(lat - decl))), t); };
  const t = {
    fajr: angleTime(FAJR, 5 / 24, true), sunrise: angleTime(0.833, 6 / 24, true), dhuhr: midDay(12 / 24),
    asr: asrTime(13 / 24), sunset: angleTime(0.833, 18 / 24), isha: angleTime(ISHA, 18 / 24),
  };
  for (const k in t) t[k] += -lng / 15;
  // hohe Breiten: Winkelmethode
  const night = fixHour(t.sunrise - t.sunset);
  const adj = (time, base, angle, ccw) => {
    const portion = angle / 60 * night, diff = ccw ? fixHour(base - time) : fixHour(time - base);
    return (isNaN(time) || diff > portion) ? base + (ccw ? -portion : portion) : time;
  };
  t.fajr = adj(t.fajr, t.sunrise, FAJR, true);
  t.isha = adj(t.isha, t.sunset, ISHA, false);
  t.maghrib = t.sunset;
  return t;
}

const FORMATS = new Map(), formatOf = (locale, options) => { const key = locale + JSON.stringify(options); if (!FORMATS.has(key)) FORMATS.set(key, new Intl.DateTimeFormat(locale, options)); return FORMATS.get(key); };
const DAY = 86400000;
const dayOf = (ms, zone) => { const p = {}; for (const { type, value } of formatOf("en-US", { timeZone: zone, year: "numeric", month: "numeric", day: "numeric" }).formatToParts(new Date(ms))) p[type] = +value; return Date.UTC(p.year, p.month - 1, p.day) / DAY; };
const sayDay = (day, options) => formatOf("de-DE", { ...options, timeZone: "UTC" }).format(new Date(day * DAY));

// Zeiten eines Kalendertages (Tage seit 1970) in ms, auf die Minute gerundet wie in der App
const rawTimes = (day, pos) => {
  const d = new Date(day * DAY), h = computeHours(d.getUTCFullYear(), d.getUTCMonth() + 1, d.getUTCDate(), pos.lat, pos.lng), out = {};
  for (const k of KEYS) out[k] = day * DAY + Math.round(h[k] * 60) * MIN;
  return out;
};
// Ortstag statt UTC-Tag, auch nahe der Datumsgrenze (Samoa)
const dayTimes = (day, pos, zone) => { const T = rawTimes(day, pos), off = dayOf(T.dhuhr, zone) - day; return off ? rawTimes(day - off, pos) : T; };
// Nächstes Gebet ohne Sonnenaufgang, nach Isha Fajr von morgen. Liegt Isha im Sommer nach Mitternacht, gilt bis dahin noch der Vortag.
const dayView = ctx => {
  const pos = ctx.state.pos;
  if (!pos) return null;
  const z = ctx.timeZone, today = dayOf(ctx.now, z), day = dayTimes(today - 1, pos, z).isha > ctx.now ? today - 1 : today, times = dayTimes(day, pos, z);
  const key = KEYS.find(k => k !== "sunrise" && times[k] > ctx.now);
  return { day, times, pos, key: key ?? "fajr", tomorrow: !key, at: key ? times[key] : dayTimes(day + 1, pos, z).fajr };
};
const clock = (ms, ctx) => ctx.units.hours === 12
  ? formatOf("en-US", { hour: "numeric", minute: "2-digit", hour12: true, timeZone: ctx.timeZone }).format(new Date(ms)).replace(/\s?[AP]M$/, "")
  : formatOf("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: ctx.timeZone }).format(new Date(ms));

const FULL = { maxWidth: "infinity", maxHeight: "infinity" }, LEFT = { maxWidth: "infinity", frameAlign: "leading" };
const GROUND = { light: "#24594E", dark: "#15382F" }, INK = "#FFFFFF", GRAY = "#FFFFFFD0", GOLD = "#F6D27A";
const t = (s, font, weight = "regular", o = {}) => Text(String(s), { font, weight, color: INK, lineLimit: 1, ...o });
const root = { containerBackground: { linear: [GROUND, GROUND] }, tint: GOLD, color: INK, lineGap: 3, padding: 4, ...FULL };

// Motiv: der Lauf der Sonne über dem Horizont. Die sechs Punkte sitzen auf ihren echten Zeiten.
const sunArc = (v, now, w, h, dot = 8) => {
  const T = v.times, c = Math.cos(2 * Math.PI * (T.maghrib - T.dhuhr) / DAY), from = T.fajr, to = T.isha, pad = dot;
  const alt = ms => Math.cos(2 * Math.PI * (ms - T.dhuhr) / DAY) - c, top = 1 - c, low = Math.min(alt(from), alt(to), -0.05);
  const X = ms => pad + (w - 2 * pad) * (ms - from) / (to - from), Y = ms => pad + (h - 2 * pad) * (top - alt(ms)) / (top - low);
  const steps = Array.from({ length: 25 }, (_, i) => from + (to - from) * i / 24), noon = now > from && now < to, sun = dot * 2;
  const trail = (list, paint) => Path({ d: list.map((ms, i) => [i ? "L" : "M", X(ms) / w, Y(ms) / h]), width: w, height: h, lineWidth: 3, lineCap: "round", ...paint });
  const mark = (ms, d, fill) => Circle({ fill, width: d, height: d, offset: { x: X(ms) - d / 2, y: Y(ms) - d / 2 } });
  return ZStack({ align: "topLeading", width: w, height: h, label: "Sonnenlauf von Fajr bis Isha" },
    Path({ d: [["M", 0, Y(T.maghrib) / h], ["L", 1, Y(T.maghrib) / h]], width: w, height: h, stroke: "#FFFFFF66", lineWidth: 1 }),
    Path({ d: [...[T.sunrise, ...steps.filter(ms => ms > T.sunrise && ms < T.maghrib), T.maghrib].map((ms, i) => [i ? "L" : "M", X(ms) / w, Y(ms) / h]), ["Z"]], width: w, height: h, fill: "#FFFFFF2E" }),
    trail(steps, { stroke: "#FFFFFF8C" }),
    KEYS.map(k => mark(T[k], dot, k === v.key && !v.tomorrow ? GOLD : INK)),
    noon ? mark(now, sun, GOLD) : null);
};

// Derselbe Bogen für den Kreis am Sperrbildschirm: ohne Farben. Großer Punkt = Sonne jetzt, nachts das nächste Gebet.
const lockArc = (v, now, w, h) => {
  const T = v.times, c = Math.cos(2 * Math.PI * (T.maghrib - T.dhuhr) / DAY), from = T.fajr, to = T.isha, sun = 6, dot = 3.5, pad = sun / 2;
  const alt = ms => Math.cos(2 * Math.PI * (ms - T.dhuhr) / DAY) - c, top = 1 - c, low = Math.min(alt(from), alt(to), -0.05);
  const X = ms => pad + (w - 2 * pad) * (ms - from) / (to - from), Y = ms => pad + (h - 2 * pad) * (top - alt(ms)) / (top - low);
  const big = now > from && now < to ? now : v.key === "isha" ? T.isha : T.fajr;
  const mark = (ms, d) => Circle({ width: d, height: d, offset: { x: X(ms) - d / 2, y: Y(ms) - d / 2 } });
  return ZStack({ align: "topLeading", width: w, height: h, label: "Sonnenlauf von Fajr bis Isha" },
    Path({ d: [["M", 0, Y(T.maghrib) / h], ["L", 1, Y(T.maghrib) / h]], width: w, height: h, stroke: "secondary", lineWidth: 1, opacity: 0.6 }),
    Path({ d: Array.from({ length: 25 }, (_, i) => { const ms = from + (to - from) * i / 24; return [i ? "L" : "M", X(ms) / w, Y(ms) / h]; }), width: w, height: h, stroke: "secondary", lineWidth: 2, lineCap: "round" }),
    KEYS.map(k => mark(T[k], dot)), mark(big, sun));
};

const until = (v, font) => Text({ date: v.at, style: "relative" }, { font, color: GRAY, lineLimit: 1, fixedSize: true });
const hero = (v, ctx, font = 34, small = 15) => VStack({ align: "leading", spacing: 2 },
  t(NAMES[v.key] + (v.tomorrow ? " morgen" : ""), 15, "semibold", { color: GOLD }),
  t(clock(v.at, ctx), font, "bold", { accentable: true }),
  HStack({ spacing: 4 }, t("in", small, "regular", { color: GRAY }), until(v, small)));
// Alle sechs Zeiten von heute. Nächstes Gebet: Gold und fett, mit Punkt davor; Vergangenes blasser.
const rows = (v, ctx, height, font) => VStack({ spacing: 0, maxWidth: "infinity" }, KEYS.map(k => {
  const next = k === v.key && !v.tomorrow, past = v.times[k] <= ctx.now, look = { color: next ? GOLD : past ? "#FFFFFFBF" : INK };
  return HStack({ spacing: 8, height, maxWidth: "infinity" }, t(NAMES[k], font, next ? "bold" : "regular", { ...look, ...LEFT }),
    Circle({ fill: GOLD, width: 6, height: 6, hidden: !next }), t(clock(v.times[k], ctx), font, next ? "bold" : "semibold", { ...look, monospacedDigit: true }));
}));
const title = (v, ctx) => {
  const old = ctx.now - v.pos.at > 2 * DAY;   // Standort lange nicht erneuert: offen zeigen
  return HStack({ spacing: 8, maxWidth: "infinity" }, t(v.pos.name || v.pos.lat.toFixed(2) + ", " + v.pos.lng.toFixed(2), 15, "semibold", { ...LEFT, minScale: 0.8 }),
    t(old ? "Ort vom " + sayDay(dayOf(v.pos.at, ctx.timeZone), { day: "numeric", month: "short" }) : sayDay(v.day, { weekday: "short", day: "numeric", month: "short" }), 15, "regular", { color: GRAY }));
};
// Die nächsten Tage: fünf Gebete je Tag
const ahead = (v, ctx, n, height) => { const P5 = KEYS.filter(k => k !== "sunrise"), cell = k => ({ width: k === "maghrib" ? 61 : k === "asr" ? 46 : 51, frameAlign: "trailing" });
  return VStack({ spacing: 0, maxWidth: "infinity" },
    HStack({ spacing: 0, height, maxWidth: "infinity" }, t("Tag", 13, "regular", { color: GRAY, ...LEFT }), P5.map(k => t(NAMES[k], 13, "regular", { color: GRAY, ...cell(k) }))),
    Array.from({ length: n }, (_, i) => { const day = v.day + 1 + i, T = dayTimes(day, v.pos, ctx.timeZone);
      return HStack({ spacing: 0, height, maxWidth: "infinity" }, t(sayDay(day, { weekday: "short" }), 13, "semibold", LEFT), P5.map(k => t(clock(T[k], ctx), 13, "regular", { monospacedDigit: true, ...cell(k) }))); })); };
const line = (gap = 12) => Rectangle({ fill: "#FFFFFF33", height: 1, maxWidth: "infinity", margin: { vertical: gap } });

widget = {
  layout: 2,
  initialState: { pos: null, denied: false },
  refreshMinutes: 60,
  async load(ctx) {
    let here;
    try { here = await location.current({ maxAge: 600, place: true }); }
    catch (e) { if (!ctx.state.pos) throw e; ctx.state.pos = null; ctx.state.denied = true; return; }   // ohne Standort lieber keine als falsche Zeiten
    ctx.state.pos = { lat: here.latitude, lng: here.longitude, name: here.place?.city ?? here.place?.name ?? "", at: here.timestamp };
    ctx.state.denied = false;
  },
  actions: { async refresh(ctx) { await widget.load(ctx); } },
  leftOut: { small: ["refresh"], medium: ["refresh"] },
  // Neues Bild zu jeder Gebetszeit, um Mitternacht und für den Sonnenstand alle 30 Minuten von Fajr bis Isha (die nächsten 12 Stunden; danach und in den zwei größten Größen alle 3 Stunden, sonst reicht der Speicher nicht)
  timeline(ctx) {
    const pos = ctx.state.pos;
    if (!pos) return [];
    const day = dayOf(ctx.now, ctx.timeZone), end = ctx.now + 26 * 3600000, at = new Set();
    for (const d of [day - 1, day, day + 1, day + 2]) for (const ms of Object.values(dayTimes(d, pos, ctx.timeZone))) at.add(ms);
    const fine = ctx.now + (ctx.family.startsWith("extra") ? 0 : 12) * 3600000;
    for (const d of [day - 1, day, day + 1]) { const T = dayTimes(d, pos, ctx.timeZone); for (let ms = Math.ceil(T.fajr / (30 * MIN)) * 30 * MIN; ms < T.isha; ms += 30 * MIN) if (ms <= fine) at.add(ms); }
    for (let ms = fine + 3 * 3600000; ms < end; ms += 3 * 3600000) at.add(ms);
    for (let ms = Math.ceil(ctx.now / (30 * MIN)) * 30 * MIN; ms < end; ms += 30 * MIN) if (dayOf(ms, ctx.timeZone) !== dayOf(ms - 30 * MIN, ctx.timeZone)) at.add(ms);
    return [...at].filter(ms => ms > ctx.now && ms < end).sort((a, b) => a - b).map(ms => ({ at: ms, state: {} }));
  },
  render(ctx) {
    const v = dayView(ctx), f = ctx.family, W = ctx.width - 40, H = ctx.height - 40;
    if (!v) return VStack({ ...root, align: "leading", spacing: 6 }, Icon("map-pin", { font: 28, style: "fill", color: GOLD, label: "Standort" }), Spacer({ minLength: 0 }),
      t("Gebetszeiten", 17, "semibold", { ...LEFT, minScale: 0.8 }), t(ctx.loadError || ctx.state.denied ? "Standort fehlt" : "Suche Standort", 15, "regular", { color: GRAY, ...LEFT }));
    if (f === "small") return VStack({ ...root, align: "leading", spacing: 0 }, sunArc(v, ctx.now, W, 48, 6), Spacer({ minLength: 0 }), hero(v, ctx, 28, 13));
    if (f === "medium") return HStack({ ...root, spacing: 16 },
      VStack({ align: "leading", spacing: 0, width: 156, maxHeight: "infinity" }, sunArc(v, ctx.now, 156, 44, 6), Spacer({ minLength: 0 }), hero(v, ctx, 28, 15)),
      rows(v, ctx, H / 6, 13));
    const again = Button({ action: "refresh" }, Icon("arrow-clockwise", { label: "Standort erneuern", font: 17, color: GRAY, width: 32, height: 32, frameAlign: "trailing" }));
    const head = HStack({ spacing: 4, height: 32, maxWidth: "infinity" }, title(v, ctx), again);
    const main = (w, h) => HStack({ spacing: 16, maxWidth: "infinity" }, hero(v, ctx), Spacer({ minLength: 0 }), sunArc(v, ctx.now, w, h));
    if (f === "extraWide") { const half = (W - 32) / 2; return VStack({ ...root, spacing: 8 }, head, HStack({ align: "top", spacing: 32, ...FULL },
      VStack({ spacing: 0, width: half, maxHeight: "infinity" }, main(160, 90), Spacer({ minLength: 0 }), ahead(v, ctx, 6, 24)),
      rows(v, ctx, (H - 40) / 6, 20))); }
    if (f === "extraLarge") return VStack({ ...root, spacing: 0 }, head, Spacer({ height: 4 }), main(132, 78), line(), rows(v, ctx, 32, 15), line(), ahead(v, ctx, 5, 25));
    return VStack({ ...root, spacing: 0 }, head, Spacer({ height: 4 }), main(132, 78), Spacer({ minLength: 0 }), rows(v, ctx, 31, 15));
  },
  extraWide: ctx => widget.render(ctx),
  lockScreen: {
    circular: ctx => { const v = dayView(ctx); return VStack({ spacing: 0 }, v
      ? [lockArc(v, ctx.now, 46, 20), Text(NAMES[v.key], { font: 10, weight: "semibold", lineLimit: 1, minScale: 0.6, maxWidth: 48 }), Text(clock(v.at, ctx), { font: 15, weight: "bold", lineLimit: 1, minScale: 0.6, maxWidth: 48 })]
      : [Icon("map-pin", { font: 17, style: "fill", label: "Standort fehlt" }), Text("Ort?", { font: 13 })]); },
    // Alle sechs Zeiten: 3 Spalten, 2 Zeilen. Das nächste Gebet ist fett, der Rest blasser.
    rectangular: ctx => { const v = dayView(ctx);
      if (!v) return VStack({ align: "leading", spacing: 0, ...LEFT }, Text("Gebetszeiten", { font: 15, weight: "semibold" }), Text("Standort fehlt", { font: 15 }));
      const cell = k => { const next = k === v.key && !v.tomorrow; return VStack({ spacing: 0, maxWidth: "infinity" },
        Text(NAMES[k], { font: 11, weight: next ? "bold" : "regular", minScale: 0.7, ...(next ? {} : { color: "secondary" }), lineLimit: 1 }),
        Text(clock(v.times[k], ctx), { font: 14, weight: next ? "bold" : "medium", ...(next ? {} : { color: "secondary" }), lineLimit: 1, monospacedDigit: true })); };
      return VStack({ spacing: 0, maxWidth: "infinity" }, [0, 3].map(i => HStack({ spacing: 2, maxWidth: "infinity", height: 29 }, KEYS.slice(i, i + 3).map(cell)))); },
    inline: ctx => { const v = dayView(ctx); return Text(v ? NAMES[v.key] + " " + clock(v.at, ctx) : "Standort fehlt"); },
  },
};
