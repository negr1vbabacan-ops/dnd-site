/* Tek sayfa, tek kamera (room-ash.js): çizim tarayıcıda denenir; burada kamera, yol ve hangi ekranın sayfada olduğu. */
const assert = require("node:assert/strict");
const { test } = require("node:test");
const ash = require("../room-ash.js");

test("kamera başta ve sonda tam yerindedir, yakınlaşma oranla ilerler", () => {
  const far = { x: 0, y: 0, h: 1600 }, near = { x: 100, y: 50, h: 100 };
  const start = ash.between(far, near, 0), end = ash.between(far, near, 1);
  for (const key of ["x", "y", "h"]) { assert.ok(Math.abs(start[key] - far[key]) < 1e-6); assert.ok(Math.abs(end[key] - near[key]) < 1e-6); }
  assert.equal(Math.round(ash.between(far, near, .5).h), 400);
  assert.deepEqual(ash.between(far, { x: 40, y: 20, h: 1600 }, .5), { x: 20, y: 10, h: 1600 });
});

test("yol sözün yerinden başlar, maceranın yerinde biter", () => {
  const road = ash.route([800, 1960], [336, 740]);
  assert.deepEqual(road[0], [800, 1960]);
  assert.ok(Math.hypot(road.at(-1)[0] - 336, road.at(-1)[1] - 740) < 1);
});

test("sayfa yalnız oyundan önceki ekranlarda durur", () => {
  const on = (...ids) => ash.stage(id => ids.includes(id));
  assert.equal(on("lore", "lobby-panel"), "map");
  assert.equal(on("intro"), "land");
  for (const id of ["creator", "selves", "solo-lobby"]) assert.equal(on(id), "blank");
  assert.equal(on("lobby-panel"), "");   // çok kişilik bekleme odasında şamdan kalır
  assert.equal(on("table", "scene"), "");
});

test("ekran kartı olmayan bilgisayar adından tanınır", () => {
  const card = (name, hidden = false) => ({ RENDERER: 1, getExtension: () => hidden ? null : { UNMASKED_RENDERER_WEBGL: 2 }, getParameter: key => key === (hidden ? 1 : 2) ? name : "" });
  for (const name of ["ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero)), SwiftShader driver)", "llvmpipe (LLVM 17)", "ANGLE (Microsoft, Microsoft Basic Render Driver)"]) assert.ok(ash.onProcessor(card(name)));
  for (const name of ["ANGLE (NVIDIA, NVIDIA GeForce RTX 4060 Direct3D11)", "ANGLE (Intel, Intel(R) UHD Graphics 620)"]) assert.ok(!ash.onProcessor(card(name)));
  assert.ok(ash.onProcessor(card("SwiftShader", true)));
});
