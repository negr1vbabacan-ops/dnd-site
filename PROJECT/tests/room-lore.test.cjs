/* Evren tanıtımı: tek oyuncuya tekil seslenir, masa kalabalıklaşınca çoğula döner. */
const {test} = require("node:test");
const assert = require("node:assert/strict");
const {create} = require("../room-lore.js");

function element() {
  const parts = {};
  return {
    hidden:true, textContent:"", dataset:{}, children:[], classList:{toggle() {}},
    setAttribute() {}, getAttribute() { return null; }, addEventListener() {}, focus() {},
    querySelectorAll: () => [], querySelector(name) { return parts[name] ||= element(); },
  };
}

function page() {
  const nodes = new Map();
  const doc = {
    getElementById(id) { if (!nodes.has(id)) nodes.set(id, element()); return nodes.get(id); },
    querySelectorAll: () => [],
  };
  const win = {innerWidth:800, innerHeight:600, setTimeout: () => 0, clearTimeout() {}, requestAnimationFrame: () => 0,
    localStorage:{getItem: () => "1", setItem() {}}};
  const lore = create(doc, win);
  return {lore, read: () => ["where", "culture", "aim"].map(key => nodes.get("lore-" + key).textContent)};
}

const MANY = {where:"Yoldasınız.", culture:"Adınızı sorarlar.", aim:"Amacınız varmak."};
const ONE = {where:"Yoldasın.", culture:"Adını sorarlar.", aim:"Amacın varmak."};
const state = (solo, opening = {id:"x", region:"R", place:"P", ...MANY, solo:ONE}) =>
  ({solo, player:"onur", opening, lobby:{phase:"lobby", seats:[{you:true, has_sheet:true}]}});

test("bilgi ekranı tek kişide tekil, ikinci oyuncu girince çoğul konuşur", () => {
  const {lore, read} = page();
  lore.render(state(true));
  assert.deepEqual(read(), Object.values(ONE));
  lore.render(state(false));
  assert.deepEqual(read(), Object.values(MANY));
  lore.render(state(true));
  assert.deepEqual(read(), Object.values(ONE));
});

test("tekil metin gelmediyse bilgi ekranı eldeki metni gösterir", () => {
  const {lore, read} = page();
  lore.render(state(true, {id:"x", region:"R", place:"P", ...MANY}));
  assert.deepEqual(read(), Object.values(MANY));
});
