const { test } = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { runInNewContext } = require("node:vm");

const window = {};
for (const name of ["room-ambience.js", "room-candle.js"]) runInNewContext(readFileSync(join(__dirname, "..", name), "utf8"), { window });
const { placeOf, PLACES } = window.roomAmbienceMath;

test("ortam sesi bulunulan yere göre seçilir", () => {
  assert.equal(placeOf(null, "", true), "lobby");
  assert.equal(placeOf(null, "", false), "");
  assert.equal(placeOf({}, "hrafnvik", false), "snow");
  assert.equal(placeOf({}, "", false), "still");
  assert.equal(placeOf({ vision: { air: "ember", art: "scene-hrafnvik-salon.jpg" } }, "hrafnvik", false), "hearth");
});

test("yolun dışında içerinin değil, gidilen yerin sesi gelir", () => {
  const outside = art => placeOf({ vision: { air: "ember", off: true, framed: true, art } }, "", false);
  assert.equal(outside("scene-dis-kiyi.jpg"), "harbour");
  assert.equal(outside("scene-dis-yangin-liman.jpg"), "blaze");
  assert.equal(outside("scene-dis-kar.jpg"), "snow");
  assert.equal(outside("scene-dis-magara.jpg"), "cavern");
  assert.equal(outside("scene-dis-kir.jpg"), "open");
  assert.equal(placeOf({ vision: { air: "ember", off: true, framed: false } }, "", false), "open");
});

test("her yerin karışımı ölçülü", () => {
  for (const mix of Object.values(PLACES)) for (const weight of Object.values(mix)) assert.ok(weight > 0 && weight <= 1);
});

test("DM düşünürken ortam sesi mikrofon açık kalsa da kesilmez", () => {
  const { levelOf, DUCK } = window.roomAmbienceMath;
  assert.equal(levelOf({ floor: true }), DUCK.floor);
  assert.equal(levelOf({ floor: true, thinking: true }), DUCK.thinking);
  assert.equal(levelOf({ voice: true, thinking: true }), DUCK.voice);
  assert.equal(levelOf({}), 1);
  assert.ok(DUCK.thinking >= .5);
});

test("mumlar bronz mumlukların üstünde, resmin içinde yanar", () => {
  const { CANDLES, FULL } = window.roomCandleMath;
  assert.equal(CANDLES.length, 4);
  for (const [x, foot, size] of CANDLES) assert.ok(x > 10 && x < 280 && foot - FULL * size - 50 > 0);
});

test("masadaki kişi sayısı kadar mum yanar", () => {
  const { burning } = window.roomCandleMath;
  assert.deepEqual([undefined, "0", "1", "2", "3", "4", "9"].map(burning), [0, 0, 1, 2, 3, 4, 4]);
});

test("mum ağır ağır erir, dibe varmaz; alev taşmaz", () => {
  const { height, breath, FULL, STUB, BURN_MS } = window.roomCandleMath;
  assert.equal(height(0), FULL);
  assert.ok(height(BURN_MS / 2) < FULL && height(BURN_MS * 5) === STUB);
  for (let t = 0; t < 200; t += .37) assert.ok(Math.abs(breath(t)) <= 1);
});
