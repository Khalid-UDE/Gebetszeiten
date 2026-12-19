// Jeder Termin wird genau einmal verschickt – auch wenn zwei Cron-Läufe gleichzeitig laufen.
import { test } from "node:test";
import assert from "node:assert/strict";
import { handleCron } from "../worker/src/cron.js";

// Kleine D1-Attrappe für die Abfragen des Crons
function fakeDB(rows) {
  const tick = () => new Promise(r => setTimeout(r, 1));
  return {
    rows,
    prepare(sql) {
      return {
        bind(...a) {
          return {
            async all() {
              await tick();
              return { results: rows.filter(r => r.next_at != null && r.next_at <= a[0]).map(r => ({ ...r })) };
            },
            async run() {
              await tick();
              if (sql.startsWith("UPDATE subs SET next_at")) {
                const r = rows.find(x => x.endpoint === a[3] && x.next_at === a[4]);
                if (!r) return { meta: { changes: 0 } };
                Object.assign(r, { next_at: a[0], next_key: a[1], sent_for: a[2] });
                return { meta: { changes: 1 } };
              }
              if (sql.startsWith("UPDATE subs SET fails")) { rows.find(x => x.endpoint === a[1]).fails = a[0]; return { meta: { changes: 1 } }; }
              if (sql.startsWith("DELETE")) { rows.splice(rows.findIndex(x => x.endpoint === a[0]), 1); return { meta: { changes: 1 } }; }
              return { meta: { changes: 0 } };
            }
          };
        }
      };
    }
  };
}

const FAJR = Date.parse("2026-10-19T04:12:00Z");
// Uhr der Attrappe: startet bei start, sleep() stellt sie vor (kein echtes Warten)
const deps = (sent, start) => {
  const c = { t: start };
  return {
    planNext: async () => ({ at: FAJR + 7 * 36e5, key: "dhuhr" }),
    message: (sub, key) => ({ title: key }),
    logFailure: async () => {},
    pushOptions: () => ({}),
    rowToSub: r => r,
    clock: () => c.t,
    sleep: async ms => { c.t += ms; },
    send: async (s, msg) => { sent.push({ title: msg.title, at: c.t }); return { status: 201 }; }
  };
};

test("zwei gleichzeitige Cron-Läufe senden Fajr nur einmal", async () => {
  const env = { DB: fakeDB([{ endpoint: "https://push.example/1", p256dh: "x", auth: "y", next_at: FAJR, next_key: "fajr", fails: 0 }]) };
  const sent = [];
  await Promise.all([handleCron(env, deps(sent, FAJR + 5e3)), handleCron(env, deps(sent, FAJR + 6e3))]);
  assert.deepEqual(sent.map(x => x.title), ["fajr"]);
  assert.equal(env.DB.rows[0].next_key, "dhuhr");
  assert.equal(env.DB.rows[0].sent_for, FAJR);
});

test("verpasste Termine (älter als 10 min) werden nicht nachgeschickt", async () => {
  const env = { DB: fakeDB([{ endpoint: "https://push.example/2", next_at: FAJR, next_key: "fajr", fails: 0 }]) };
  const sent = [];
  await handleCron(env, deps(sent, FAJR + 20 * 60e3));
  assert.deepEqual(sent, []);
  assert.equal(env.DB.rows[0].next_key, "dhuhr");
});

test("nie zu früh: Cron 40 s vor Fajr wartet bis zur vollen Minute", async () => {
  const env = { DB: fakeDB([{ endpoint: "https://push.example/3", next_at: FAJR, next_key: "fajr", fails: 0 }]) };
  const sent = [];
  await handleCron(env, deps(sent, FAJR - 40e3));
  assert.deepEqual(sent, [{ title: "fajr", at: FAJR }]);
});

test("Termin weiter als 60 s entfernt: noch nicht angefasst", async () => {
  const env = { DB: fakeDB([{ endpoint: "https://push.example/4", next_at: FAJR, next_key: "fajr", fails: 0 }]) };
  const sent = [];
  await handleCron(env, deps(sent, FAJR - 61e3));
  assert.deepEqual(sent, []);
  assert.equal(env.DB.rows[0].next_key, "fajr");
});

// ---------- Rundmeldung ----------
import { handleNews } from "../worker/src/cron.js";

function newsDB(news, subs) {
  const tick = () => new Promise(r => setTimeout(r, 1));
  return {
    subs,
    prepare(sql) {
      const q = {
        async first() { await tick(); return news; },
        bind(...a) {
          return {
            async all() {
              await tick();
              return { results: subs.filter(r => (r.news_id || 0) < a[0] && r.bells.includes("true")).slice(0, a[1]).map(r => ({ ...r })) };
            },
            async run() {
              await tick();
              if (sql.startsWith("UPDATE subs SET news_id")) {
                const r = subs.find(x => x.endpoint === a[1] && (x.news_id || 0) < a[2]);
                if (!r) return { meta: { changes: 0 } };
                r.news_id = a[0];
                return { meta: { changes: 1 } };
              }
              if (sql.startsWith("DELETE")) { subs.splice(subs.findIndex(x => x.endpoint === a[0]), 1); return { meta: { changes: 1 } }; }
              return { meta: { changes: 0 } };
            }
          };
        }
      };
      return q;
    }
  };
}

const NEWS = { id: 1, created: FAJR, payload: JSON.stringify({ tag: "gz-news-1", url: "./#learn", texts: { de: { title: "Neu", body: "B" }, en: { title: "New", body: "B" } } }) };
const newsDeps = (sent, status = 201) => ({
  newsMessage: (lang, p) => { const t = p.texts[lang === "std" ? "de" : lang] || p.texts.de; return { title: t.title, url: p.url }; },
  logFailure: async () => {},
  pushOptions: () => ({}),
  send: async (s, msg) => { sent.push(`${s.endpoint}:${msg.title}`); return { status: typeof status === "function" ? status(s) : status }; }
});
const on = JSON.stringify({ fajr: true }), off = JSON.stringify({ fajr: false });

test("Rundmeldung: jedes Gerät mit Benachrichtigung genau einmal, in seiner Sprache", async () => {
  const subs = [
    { endpoint: "a", lang: "std", bells: on },
    { endpoint: "b", lang: "en", bells: on },
    { endpoint: "c", lang: "tr", bells: on },   // keine türkische Fassung → Deutsch
    { endpoint: "d", lang: "de", bells: off },  // alle Benachrichtigungen aus → nichts
    { endpoint: "e", lang: "de", bells: on, news_id: 1 } // schon erhalten
  ];
  const env = { DB: newsDB(NEWS, subs) };
  const sent = [];
  await Promise.all([handleNews(env, newsDeps(sent), FAJR + 60e3), handleNews(env, newsDeps(sent), FAJR + 61e3)]);
  await handleNews(env, newsDeps(sent), FAJR + 120e3);
  assert.deepEqual(sent.sort(), ["a:Neu", "b:New", "c:Neu"]);
});

test("Rundmeldung: in Paketen, ungültige Abos werden gelöscht, alte Meldungen nicht mehr gesendet", async () => {
  const subs = Array.from({ length: 5 }, (_, i) => ({ endpoint: `s${i}`, lang: "de", bells: on }));
  const env = { DB: newsDB(NEWS, subs) };
  const sent = [];
  assert.equal(await handleNews(env, newsDeps(sent, s => (s.endpoint === "s1" ? 410 : 201)), FAJR + 60e3, 2), 1);
  await handleNews(env, newsDeps(sent), FAJR + 120e3, 2);
  await handleNews(env, newsDeps(sent), FAJR + 180e3, 2);
  assert.equal(sent.length, 5);
  assert.ok(!subs.some(s => s.endpoint === "s1"));
  const late = [];
  const env2 = { DB: newsDB(NEWS, [{ endpoint: "x", lang: "de", bells: on }]) };
  assert.equal(await handleNews(env2, newsDeps(late), FAJR + 4 * 864e5), 0);
  assert.equal(late.length, 0);
});
