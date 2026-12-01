// Erzeugt news.sql für den Workflow „Rundmeldung senden“: node scripts/news-sql.mjs <Meldung.json>
import { readFileSync, writeFileSync } from "node:fs";
const p = JSON.parse(readFileSync(process.argv[2], "utf8"));
if (!Number.isInteger(p.id) || !p.texts?.de?.title || !p.texts?.de?.body) throw new Error("Meldung unvollständig");
const q = s => "'" + s.replace(/'/g, "''") + "'";
writeFileSync("news.sql", `INSERT OR IGNORE INTO news (id, created, payload) VALUES (${p.id}, ${Date.now()}, ${q(JSON.stringify(p))});\n`);
console.log("Meldung", p.id, "–", p.texts.de.title, "–", p.texts.de.body);
