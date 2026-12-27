const assert = require("node:assert/strict");
const { existsSync, readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const context = vm.createContext({ window: {}, document: {}, setTimeout, clearTimeout });
for (const file of ["room-glossary.js", "room-tips.js", "room-foe.js", "room-pack.js", "room-sheet.js"]) vm.runInContext(readFileSync(join(__dirname, "..", file), "utf8"), context);
const { roomFoe, roomPack, roomSheet } = context.window;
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
  assert.equal(items[1].damage, "2d6 + 3");
  assert.equal(items[0].damage, "");
  assert.ok(plain(roomPack.contents({ ...sheet, potions: 1 }, null)).some(item => item.key === "potion"));
});

test("aslı bilinmeyen eşya hiçbir işaretle ele verilmez", () => {
  const seen = { name: "Pas rengi bıçak", object: "bıçağı", kind: "silah", look: "Kirli bir bıçak." };
  const [hidden, other, known] = plain(roomPack.contents({ weapon: [6, 0], equipment: "Dagger" }, { purse: "6 mark",
    items: [seen, { ...seen, look: "İsli bir fener." }, { ...seen, look: "Peçe.", known: "Soğukta ılık kalıyor." }] })).slice(1);
  assert.equal(hidden.use, other.use); // her bulunan eşyada aynı söz
  assert.equal(known.use, "");
  const source = readFileSync(join(__dirname, "../room-pack.js"), "utf8");
  assert.doesNotMatch(source, /pack-unknown|aslı bilinmiyor/);
});

test("her başlangıç eşyasının ve bulunan her eşyanın kendi resmi vardır", () => {
  const art = name => existsSync(join(__dirname, "../art", "item-" + name + ".jpg"));
  const kits = readFileSync(join(__dirname, "../srd52.py"), "utf8").split("EQUIPMENT = {")[1].split("\n}")[0];
  const names = [...kits.matchAll(/"label": "([^"]+)"/g)].flatMap(([, label]) => label.split(", ").map(part => part.replace(/^\d+ /, "")));
  assert.ok(names.length > 30);
  for (const name of names) {
    const item = roomPack.contents({ weapon: [6, 0], equipment: name, potions: 0 }, null)[0];
    assert.ok(art(roomPack.artName(item)), name);
    assert.doesNotMatch(item.look, /bakımlı bir silah/, name);
    assert.ok(item.use, name + " ne işe yarar?");
  }
  assert.equal(roomPack.artName({ key: "gear:Quarterstaff (Arcane Focus)", name: "Quarterstaff (Arcane Focus)" }), "staff");
  const wares = JSON.parse(readFileSync(join(__dirname, "../WORLDS/vaelthar/WARES.json"), "utf8"));
  for (const ware of Object.values(wares)) {
    const drawn = roomPack.artName({ found: true, object: ware.object, kind: ware.kind });
    assert.ok(art(drawn) && !["sword", "leather", "potion", "purse", "book", "pack"].includes(drawn), ware.name);
  }
});

test("karakter ekranı yalnız dolu satırı gösterir; bond cümledir", () => {
  const sheet = { hp: 8, max_hp: 8, armor: 12, modifiers: [-1, 2, 2, 3, 0, 1], slots: 0 };
  const bare = plain(roomSheet.facts(sheet, undefined));
  assert.deepEqual([bare.line, bare.vitals, bare.own, bare.skills], ["Hazır karakter", [["Armor Class", "12"]], [], []]);
  assert.deepEqual(plain(roomSheet.facts({ ...sheet, skills: ["Arcana"], skill_bonuses: { Arcana: 5 } })).skills, [["Arcana", 5]]);
  assert.equal(bare.abilities[0].modifier, "−1");
  const lobby = { session_zero: { npcs: [{ id: "vask", name: "Severin Vask" }], npc_bond_kinds: [{ id: "borçlu", label: "Ona borçluyum" }] } };
  const own = plain(roomSheet.facts(sheet, { hook: "Ustam kayıp.", npc_bond: { npc: "vask", kind: "borçlu", text: "Defterinde adım var." } }, lobby)).own;
  assert.deepEqual(own, [["Hook", "Ustam kayıp."], ["Bond", "Severin Vask: Ona borçluyum. Defterinde adım var."]]);
});

test("level atlayan oyuncu yalnız yeni kazandığını okur; ilk bakışta ve yeni karakterde haber yoktur", () => {
  const now = { name: "Asel", level: 2, max_hp: 20, slots_max: 3, gains: [["Danger Sense", "Dexterity save zarlarını Advantage ile atarsın."]] };
  const seen = { name: "Asel", level: 1, max_hp: 13, slots_max: 2, gains: [] };
  assert.deepEqual(plain(roomSheet.risen(seen, now)), {
    title: "Level 2", text: "Can 13 → 20 · Spell slot 2 → 3 · Danger Sense",
  });
  assert.equal(roomSheet.risen(null, now), null);
  assert.equal(roomSheet.risen(now, now), null);
  assert.equal(roomSheet.risen({ ...seen, name: "Bora" }, now), null);
});
