import test from "node:test";
import assert from "node:assert/strict";
import { tzMismatch, placeWarning } from "../js/placecheck.js";
import { distanceKm } from "../js/location.js";

const essen = { lat: 51.4556, lng: 7.0116, name: "Essen", address: { country_code: "de" } };
const at = new Date("2026-12-24T12:00:00Z");

test("Standort-Hinweis: Zeitzone beim Speichern gegen Gerät", () => {
  assert.equal(tzMismatch({ ...essen, tz: "Europe/Berlin" }, "Europe/Berlin", at), false);
  assert.equal(tzMismatch({ ...essen, tz: "Europe/Berlin" }, "Europe/Belgrade", at), true, "gleiche Uhrzeit, aber anderes Land");
  assert.equal(tzMismatch({ ...essen, tz: "Europe/Berlin" }, "Asia/Riyadh", at), true);
});

test("Standort-Hinweis: ältere Orte ohne Zeitzone – Land, sonst Sonnenzeit", () => {
  assert.equal(tzMismatch(essen, "Europe/Berlin", at), false);
  assert.equal(tzMismatch(essen, "Europe/Belgrade", at), true);
  assert.equal(tzMismatch(essen, "Asia/Riyadh", at), true);
  const noAddr = { lat: 51.4556, lng: 7.0116 };
  assert.equal(tzMismatch(noAddr, "Europe/Berlin", at), false);
  assert.equal(tzMismatch(noAddr, "Asia/Riyadh", at), true, "3 h gegen 0,47 h Sonnenzeit");
  assert.equal(tzMismatch({ lat: 7.5, lng: 99.1, address: { country_code: "th" } }, "Asia/Bangkok", at), false);
});

test("Standort-Hinweis: GPS-Abstand, Nähe hebt Zeitzonen-Hinweis auf, „Stimmt so“", () => {
  const bs = { lat: 52.27, lng: 10.52, name: "Braunschweig", tz: "Europe/Berlin", manual: true };
  const oberhausen = { lat: 51.47, lng: 6.85 };
  const w = placeWarning({ place: bs, deviceTz: "Europe/Berlin", gps: oberhausen, ack: null, distanceKm, now: at });
  assert.equal(w.kind, "gps");
  assert.ok(w.km > 200 && w.km < 300);
  assert.equal(placeWarning({ place: bs, deviceTz: "Europe/Berlin", gps: null, ack: null, distanceKm, now: at }), null, "ohne Ortung kein Hinweis in derselben Zeitzone");
  const ack = { tz: "Europe/Berlin", place: { lat: bs.lat, lng: bs.lng }, gps: oberhausen };
  assert.equal(placeWarning({ place: bs, deviceTz: "Europe/Berlin", gps: { lat: 51.5, lng: 6.9 }, ack, distanceKm, now: at }), null);
  assert.equal(placeWarning({ place: bs, deviceTz: "Europe/Berlin", gps: { lat: 48.1, lng: 11.6 }, ack, distanceKm, now: at }).kind, "gps", "woanders hingefahren: wieder Hinweis");
  const e = { ...essen, tz: "Europe/Berlin" };
  assert.equal(placeWarning({ place: e, deviceTz: "Europe/Belgrade", gps: null, ack: null, distanceKm, now: at }).kind, "tz");
  assert.equal(placeWarning({ place: e, deviceTz: "Europe/Belgrade", gps: { lat: 51.46, lng: 7.0 }, ack: null, distanceKm, now: at }), null);
  const tzAck = { tz: "Europe/Belgrade", place: { lat: e.lat, lng: e.lng }, gps: null };
  assert.equal(placeWarning({ place: e, deviceTz: "Europe/Belgrade", gps: null, ack: tzAck, distanceKm, now: at }), null);
  assert.equal(placeWarning({ place: e, deviceTz: "Asia/Riyadh", gps: null, ack: tzAck, distanceKm, now: at }).kind, "tz", "neue Zeitzone: wieder Hinweis");
});

test("Standort-Hinweis: im Land des Orts kein Fehlalarm, ungenaue Ortung zählt nicht", () => {
  const riad = { lat: 24.71, lng: 46.68, name: "Riad", tz: "Europe/Berlin", address: { country_code: "sa" } };
  assert.equal(tzMismatch(riad, "Asia/Riyadh", at), false, "in Berlin gewählt, jetzt wirklich in Riad");
  assert.equal(tzMismatch(riad, "Europe/Berlin", at), false, "bewusst in Berlin gewählt: kein Hinweis");
  const bs = { lat: 52.27, lng: 10.52, name: "Braunschweig", tz: "Europe/Berlin", manual: true };
  assert.equal(placeWarning({ place: bs, deviceTz: "Europe/Berlin", gps: { lat: 51.47, lng: 6.85, acc: 300000 }, ack: null, distanceKm, now: at }), null);
  const e = { lat: 51.4556, lng: 7.0116, name: "Essen", tz: "Europe/Berlin" };
  assert.equal(placeWarning({ place: e, deviceTz: "Asia/Riyadh", gps: { lat: 51.46, lng: 7.0, acc: 300000 }, ack: null, distanceKm, now: at }).kind, "tz", "ungenaue Ortung hebt den Zeitzonen-Hinweis nicht auf");
});
