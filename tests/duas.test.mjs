import test from "node:test";
import assert from "node:assert/strict";

globalThis.location ||= { href: "https://example.org/app/" };
globalThis.localStorage ||= { getItem: () => null, setItem: () => {}, removeItem: () => {} };

test("Koran-Dua: am Stück genau von Fuge zu Fuge, letzter Vers der Sure bis Dateiende", async () => {
  const orig = globalThis.fetch;
  globalThis.fetch = async () => ({ ok: true, json: async () => ({ audio: "https://cdn.example/002.mp3", v: [[0, 1060, null], [1060, 2060, null], [2060, 3060, null], [3060, 4000, null]] }) });
  try {
    const { loadTiming } = await import("../js/quran.js");
    const { segmentsFrom } = await import("../js/duas.js");
    const t = await loadTiming("duatest", 2);
    const mid = segmentsFrom({ src: "quran", parts: [{ key: "2:2" }, { key: "2:3" }] }, "maher", { 2: t });
    assert.deepEqual(mid.map(x => [x.from, x.to]), [[1, 3]], "Vers 2–3 am Stück, nichts doppelt abgezogen");
    const last = segmentsFrom({ src: "quran", parts: [{ key: "2:4" }] }, "maher", { 2: t });
    assert.deepEqual(last.map(x => [x.from, x.to]), [[3, null]]);
  } finally { globalThis.fetch = orig; }
});
