const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const read = file => readFileSync(join(__dirname, "..", file), "utf8");
const context = vm.createContext({ window: {}, document: {}, setTimeout, clearTimeout });
for (const file of ["room-creator-data.js", "room-glossary.js", "room-tips.js"]) vm.runInContext(read(file), context);
const { roomGlossary, roomTips } = context.window;
const plain = value => JSON.parse(JSON.stringify(value));
const srd = read("srd52.py");
const quoted = text => [...text.matchAll(/"([^"]+)"/g)].map(([, name]) => name);

test("kâğıtta çıkabilecek her trait, tool, skill, feat, soy, class ve background açıklanır", () => {
  const traits = [...srd.matchAll(/"traits": \(([^)]*)\)/g)].flatMap(([, list]) => quoted(list));
  const tools = [...srd.matchAll(/"tool": "([^"]+)"/g)].map(([, name]) => name);
  const skills = [...srd.split("SKILLS = {")[1].split("\n}")[0].matchAll(/\("([^"]+)", "\w+"\)/g)].map(([, name]) => name);
  const feats = [...srd.split("ORIGIN_FEATS = {")[1].split("\n}")[0].matchAll(/: "([^"]+)"/g)].map(([, name]) => name);
  const lineages = [...srd.matchAll(/"lineage": \{([^}]*)\}/g)].flatMap(([, list]) => [...list.matchAll(/: "([^"]+)"/g)].map(([, name]) => name));
  const beings = [...srd.split("\nSPECIES = {")[1].split("\nENGINE_SPELLS")[0].matchAll(/^ {8}"name": "([^"]+)"/gm)].map(([, name]) => name);
  assert.ok(traits.length > 25 && tools.length > 10 && skills.length === 18 && feats.length === 6 && lineages.length > 20 && beings.length === 21);
  for (const name of [...traits, ...tools, ...skills, ...feats, ...lineages, ...beings, "Acolyte", "Criminal", "Sage", "Soldier"]) assert.ok(roomGlossary.find(name), name);
});

test("kâğıdın kendi başlıkları ve ability'ler açıklanır; bilinmeyen terim ipucusuz kalır", () => {
  for (const name of ["STR", "DEX", "CON", "INT", "WIS", "CHA", "Can", "Armor Class", "Speed", "Proficiency", "Spell slot", "Save", "Level",
    "Origin feat", "Tool", "Traits", "Breath Weapon", "Relentless Endurance", "Hook", "Bond", "Secret", "Hasar", "Söylenen"]) assert.ok(roomGlossary.find(name), name);
  for (const name of ["", "Uydurma", "constructor", "toString"]) assert.equal(roomGlossary.find(name), "");
});

test("her savaş düğmesinin açıklaması vardır", () => {
  const ids = (file, table) => [...read(file).split(`\n${table} = {`)[1].split("\n}")[0].matchAll(/^ {4}"(\w+)":/gm)].map(([, id]) => id);
  const values = [...ids("moves.py", "LABELS"), ...ids("class_powers.py", "POWERS")];
  assert.ok(values.length > 30);
  for (const value of values) assert.ok(roomGlossary.MOVES[value], value);
});

test("cümledeki kural sözü ve zar ayrılır; Disadvantage, Advantage sayılmaz", () => {
  const text = "120 ft menzilli cantrip, 1d10 hasar. Rakip dibindeyse Disadvantage ile atarsın.";
  const parts = plain(roomGlossary.split(text));
  assert.equal(parts.map(([part]) => part).join(""), text);
  assert.deepEqual(parts.filter(([, tip]) => tip).map(([part]) => part), ["cantrip", "1d10", "Disadvantage"]);
  assert.match(roomGlossary.split("Advantage'ın varsa")[0][1], /yükseği/);
});

test("zar sözle anlatılır", () => {
  assert.equal(roomGlossary.dice("1d4 + 2"), "4 yüzlü zar atılır, üstüne 2 eklenir.");
  assert.equal(roomGlossary.dice("2d6"), "2 tane 6 yüzlü zar atılır, toplanır.");
  assert.equal(roomGlossary.dice("1d8 − 1"), "8 yüzlü zar atılır, 1 düşülür.");
  assert.equal(roomGlossary.dice("6 mark"), "");
});

test("kutu ekrandan taşmaz: üstte yer yoksa alta iner, kenarda içeri kayar", () => {
  const box = { width: 300, height: 80 }, view = { width: 1000, height: 700 };
  assert.deepEqual(plain(roomTips.place({ top: 300, bottom: 320, left: 480, width: 40 }, box, view)), { top: 211, left: 350 });
  assert.deepEqual(plain(roomTips.place({ top: 20, bottom: 40, left: 0, width: 40 }, box, view)), { top: 49, left: 10 });
  assert.equal(roomTips.place({ top: 300, bottom: 320, left: 980, width: 20 }, box, view).left, 690);
});

test("sözlük bulunan eşyanın gizli özelliğini taşımaz", () => {
  const sources = read("room-glossary.js") + read("room-tips.js") + read("room-pack.js");
  for (const ware of Object.values(JSON.parse(read("WORLDS/vaelthar/WARES.json")))) {
    for (const side of [ware.true, ware.fake].filter(Boolean)) assert.ok(!sources.includes(side.truth) && !sources.includes(side.tell), ware.name);
  }
});
