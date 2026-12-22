const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const context = vm.createContext({ window: {}, document: {}, setTimeout, clearTimeout });
for (const file of ["room-foe.js", "room-pack.js"]) vm.runInContext(readFileSync(join(__dirname, "..", file), "utf8"), context);
const { roomFoe, roomPack } = context.window;
const css = readFileSync(join(__dirname, "../room-pack.css"), "utf8");
const plain = value => JSON.parse(JSON.stringify(value));

test("çubuk yeşil, sarı, kırmızı olur ve ağır yarada çatlar", () => {
  assert.deepEqual([5, 4, 3, 2, 1, 0].map(step => roomFoe.look(step, 5).tone),
    ["strong", "strong", "hurt", "hurt", "grave", "down"]);
  assert.deepEqual([2, 1].map(step => roomFoe.look(step, 5).cracked), [false, true]);
  assert.equal(roomFoe.heavy(5, 4, 5), false);
  assert.equal(roomFoe.heavy(5, 3, 5), true);
});

test("çubuğun yazısında sayı yoktur", () => {
  for (let step = 0; step <= 5; step += 1) assert.doesNotMatch(roomFoe.look(step, 5).words, /\d|%/);
});

test("kaybedilen parça beyaz kalıp erir; hareket azaltma ayarına uyulur", () => {
  assert.match(css, /\.foe-ghost \{ background: #FFF8EC; transition: transform/);
  assert.match(css, /prefers-reduced-motion: reduce[\s\S]*\.foe-bar\.is-heavy/);
});

test("envanter yalnız üzerinde olanı gösterir", () => {
  const sheet = { weapon: [6, 3], weapon_dice: 2, equipment: "Chain Mail, Greatsword, 8 Javelin", potions: 0, slots: 2 };
  const items = plain(roomPack.contents(sheet, { purse: "6 mark", items: [] }));
  assert.deepEqual(items.map(item => [item.name, item.kind, item.count]),
    [["Chain Mail", "zırh", 1], ["Greatsword", "silah", 1], ["Javelin", "silah", 8], ["Kese", "kese", 1]]);
  assert.equal(items[1].look, "Hasar 2d6 + 3");
  assert.ok(plain(roomPack.contents({ ...sheet, potions: 1 }, null)).some(item => item.key === "potion"));
});
