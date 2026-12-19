// Cron (jede Minute): fällige Gebete verschicken – jeder Termin genau einmal und nie zu früh.
// Der Cron startet irgendwann innerhalb der Minute; Termine der nächsten 60 s werden deshalb
// vorgemerkt und erst zur exakten Zeit (volle Minute) verschickt.
const MAX_LATE_MS = 10 * 60e3; // ältere verpasste Termine nicht mehr senden
const AHEAD_MS = 60e3;
const sleepMs = ms => new Promise(r => setTimeout(r, ms));

export async function handleCron(env, { planNext, message, logFailure, pushOptions, send, rowToSub, sleep = sleepMs, clock = Date.now }, now = clock()) {
  const { results } = await env.DB.prepare("SELECT * FROM subs WHERE next_at IS NOT NULL AND next_at <= ? ORDER BY next_at LIMIT 500").bind(now + AHEAD_MS).all();
  await Promise.all(results.map(async r => {
    const wait = r.next_at - clock();
    if (wait > 0) await sleep(wait);  // bis zur Gebetszeit warten – nie vorher senden
    const sub = rowToSub(r);
    const late = clock() - r.next_at > MAX_LATE_MS;
    const next = await planNext(env, sub, late ? clock() : r.next_at + 30e3);
    // Termin zuerst beanspruchen: nur wer next_at noch im alten Zustand vorfindet, darf senden.
    // So verschickt ein zweiter, gleichzeitig laufender Durchlauf nichts doppelt.
    const claim = await env.DB.prepare("UPDATE subs SET next_at = ?, next_key = ?, sent_for = ? WHERE endpoint = ? AND next_at = ?")
      .bind(next ? next.at : null, next ? next.key : null, late ? (r.sent_for ?? null) : r.next_at, sub.endpoint, r.next_at).run();
    if (claim.meta?.changes !== 1 || late) return;
    let fails = r.fails || 0;
    try {
      const { status, reason } = await send({ endpoint: sub.endpoint, keys: { p256dh: sub.p256dh, auth: sub.auth } }, message(sub, r.next_key, r.next_at), pushOptions(env));
      if (status >= 300) await logFailure(env, sub.endpoint, status, reason);
      if (status === 404 || status === 410) {
        await env.DB.prepare("DELETE FROM subs WHERE endpoint = ?").bind(sub.endpoint).run();
        return;
      }
      fails = status >= 200 && status < 300 ? 0 : fails + 1;
    } catch (e) {
      console.log("push failed", String(e));
      await logFailure(env, sub.endpoint, 0, String(e.message || e));
      fails++;
    }
    if (fails > 50) await env.DB.prepare("DELETE FROM subs WHERE endpoint = ?").bind(sub.endpoint).run();
    else await env.DB.prepare("UPDATE subs SET fails = ? WHERE endpoint = ?").bind(fails, sub.endpoint).run();
  }));
}

// Rundmeldung (Tabelle news): jede Meldung genau einmal an jedes Gerät mit mindestens einer
// eingeschalteten Gebets-Benachrichtigung – in kleinen Paketen je Minute (Grenze der Worker-Anfragen).
const MAX_NEWS_AGE_MS = 3 * 864e5; // ältere Meldungen nicht mehr verschicken

export async function handleNews(env, { newsMessage, logFailure, pushOptions, send }, now = Date.now(), batch = 20) {
  const n = await env.DB.prepare("SELECT id, created, payload FROM news ORDER BY id DESC LIMIT 1").first();
  if (!n || now - n.created > MAX_NEWS_AGE_MS) return 0;
  const payload = JSON.parse(n.payload);
  const { results } = await env.DB.prepare("SELECT endpoint, p256dh, auth, lang FROM subs WHERE COALESCE(news_id, 0) < ? AND bells LIKE '%true%' LIMIT ?")
    .bind(n.id, batch).all();
  let sent = 0;
  await Promise.all(results.map(async r => {
    // zuerst beanspruchen – ein gleichzeitiger Lauf sendet nichts doppelt
    const claim = await env.DB.prepare("UPDATE subs SET news_id = ? WHERE endpoint = ? AND COALESCE(news_id, 0) < ?").bind(n.id, r.endpoint, n.id).run();
    if (claim.meta?.changes !== 1) return;
    try {
      const { status, reason } = await send({ endpoint: r.endpoint, keys: { p256dh: r.p256dh, auth: r.auth } }, newsMessage(r.lang, payload),
        { ...pushOptions(env), ttl: 86400, urgency: "normal" });
      if (status >= 300) await logFailure(env, r.endpoint, status, reason);
      if (status === 404 || status === 410) await env.DB.prepare("DELETE FROM subs WHERE endpoint = ?").bind(r.endpoint).run();
      else if (status >= 200 && status < 300) sent++;
    } catch (e) {
      await logFailure(env, r.endpoint, 0, String(e.message || e));
    }
  }));
  return sent;
}
