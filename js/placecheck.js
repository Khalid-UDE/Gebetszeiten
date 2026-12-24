// Standort-Hinweis: Stimmt der gespeicherte Ort noch?
// Ohne Standortzugriff: Zeitzone des Geräts (das iPhone stellt sie im Ausland selbst um) gegen die Zeitzone,
// in der der Ort gespeichert wurde. Mit erlaubter Ortung zusätzlich: GPS-Abstand zum gespeicherten Ort.

// Zeitzonen je Land (nur für Orte, die vor diesem Hinweis gespeichert wurden und noch keine Zeitzone haben)
const COUNTRY_TZ = {
  de: ["Europe/Berlin", "Europe/Busingen"], at: ["Europe/Vienna"], ch: ["Europe/Zurich"], nl: ["Europe/Amsterdam"],
  be: ["Europe/Brussels"], lu: ["Europe/Luxembourg"], fr: ["Europe/Paris"], dk: ["Europe/Copenhagen"], pl: ["Europe/Warsaw"],
  cz: ["Europe/Prague"], it: ["Europe/Rome"], es: ["Europe/Madrid", "Africa/Ceuta", "Atlantic/Canary"], gb: ["Europe/London"],
  tr: ["Europe/Istanbul", "Asia/Istanbul"], rs: ["Europe/Belgrade"], xk: ["Europe/Belgrade"], ba: ["Europe/Sarajevo"],
  hr: ["Europe/Zagreb"], me: ["Europe/Podgorica"], mk: ["Europe/Skopje"], al: ["Europe/Tirane"], si: ["Europe/Ljubljana"],
  sa: ["Asia/Riyadh"], ae: ["Asia/Dubai"], qa: ["Asia/Qatar"], eg: ["Africa/Cairo"], ma: ["Africa/Casablanca"],
  tn: ["Africa/Tunis"], jo: ["Asia/Amman"], th: ["Asia/Bangkok"]
};

export const GPS_KM = 25;

// Abstand der Zeitzone (Stunden) zur Sonnenzeit am Ort, z. B. Essen 7° O → 0,47 h
function offsetHours(tz, now) {
  try {
    const parts = new Intl.DateTimeFormat("en-US", { timeZone: tz, timeZoneName: "longOffset" }).formatToParts(now);
    const m = (parts.find(p => p.type === "timeZoneName")?.value || "").match(/GMT([+-])(\d{2}):?(\d{2})?/);
    if (!m) return /^GMT$/.test(parts.find(p => p.type === "timeZoneName")?.value || "") ? 0 : null;
    return (m[1] === "-" ? -1 : 1) * (+m[2] + (+m[3] || 0) / 60);
  } catch { return null; } // ältere Browser: unbekannt
}

// Zeitzone des Geräts passt nicht zum gespeicherten Ort?
// place.tz: Zeitzone beim Speichern des Orts. Fehlt sie (ältere Speicherung): Land oder grobe Sonnenzeit-Probe.
export function tzMismatch(place, deviceTz, now = new Date()) {
  if (!place || !deviceTz) return false;
  const cc = (place.address?.country_code || "").toLowerCase();
  if (COUNTRY_TZ[cc]?.includes(deviceTz)) return false; // Gerät steht in dem Land des Orts
  if (place.tz) return place.tz !== deviceTz;
  if (COUNTRY_TZ[cc]) return true;
  const off = offsetHours(deviceTz, now);
  return off !== null && Math.abs(off - place.lng / 15) > 2;
}

// Darf die Gerätezeitzone als Zeitzone eines älteren Orts übernommen werden? Nur bei sicherem Land.
export const countryKnown = place => Boolean(COUNTRY_TZ[(place?.address?.country_code || "").toLowerCase()]);

// Mit „Stimmt so“ bestätigt: gilt für diesen Ort und diese Zeitzone (und, falls geortet, diese Gegend)
export function acknowledged(ack, place, deviceTz, gps, distanceKm) {
  if (!ack || !place || ack.tz !== deviceTz) return false;
  if (distanceKm(ack.place, place) > 1) return false;
  if (gps && ack.gps && distanceKm(ack.gps, gps) > GPS_KM) return false;
  if (gps && !ack.gps) return false;
  return true;
}

// Welcher Hinweis gilt? null | {kind: "tz"} | {kind: "gps", km}
export function placeWarning({ place, deviceTz, gps, ack, distanceKm, now = new Date() }) {
  if (!place) return null;
  const km = gps ? distanceKm(gps, place) : 0, acc = gps ? (gps.acc || 0) / 1000 : 0;
  const far = Boolean(gps) && km - acc > GPS_KM; // sicher weit weg (ungenaue Ortung, z. B. über IP, zählt nicht)
  if (gps && km + acc <= GPS_KM) return null; // sicher in der Nähe: Ort stimmt, egal welche Zeitzone
  if (!far && !tzMismatch(place, deviceTz, now)) return null;
  if (acknowledged(ack, place, deviceTz, far ? gps : null, distanceKm)) return null;
  return far ? { kind: "gps", km: Math.round(km) } : { kind: "tz" };
}
