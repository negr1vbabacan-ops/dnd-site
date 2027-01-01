/* Sahne resimleri: buluşma ne zaman gösterilir, kareyi kim çevirir, resim ne zaman değişir. */
const assert = require("node:assert/strict");
const { test } = require("node:test");
const shots = require("../room-shots.js");

function element() {
  const on = {};
  const node = {
    hidden: true, children: [], textContent: "", on, parent: null,
    style: { setProperty(name, value) { this[name] = value; }, removeProperty(name) { delete this[name]; } },
    classList: { names: new Set(), add() {}, remove() {}, toggle(name, on) { this.names[on ? "add" : "delete"](name); } },
    addEventListener(name, fn) { on[name] = fn; },
    replaceChildren(...items) { this.children = items; },
    append(...items) { for (const item of items) { item.parent = this; this.children.push(item); } },
    prepend(...items) { this.children.unshift(...items); },
    remove() { this.parent.children = this.parent.children.filter(item => item !== this); },
    focus() { node.focused = true; },
    before(...items) { node.inserted = items; },
    attributes: {}, setAttribute(name, value) { this.attributes[name] = value; },
    click() { on.click?.(); },
  };
  return node;
}

function page(voice = {}) {
  const nodes = new Map(), later = [], stored = {}, images = [];
  const byId = id => nodes.get(id) || nodes.set(id, element()).get(id);
  const behind = element();
  const doc = { getElementById: byId, createElement: element, querySelector: () => behind, body: element() };
  const win = {
    localStorage: { getItem: key => stored[key] ?? null, setItem(key, value) { stored[key] = value; } },
    Image: class { set src(value) { this.url = value; images.push(this); if (!value.includes("yok")) this.onload?.(); } },
    setTimeout(fn) { later.push(fn); return later.length; }, clearTimeout() {},
    setInterval(fn) { win.beat = fn; return 1; }, clearInterval() {},
    roomVoice: { enabled: false, playing: false, part: 0, tell: async () => false, interrupt() { win.cut = true; }, ...voice },
  };
  const run = () => { while (later.length) later.shift()(); };
  return { byId, behind, doc, win, run };
}

const state = { player: "onur", lobby: { phase: "playing" }, local_room: { id: "oda" } };
const gathering = { id: 7, live: true, shots: [{ art: "bulusma-gecit-yer", text: "Dere yolu." }, { art: "bulusma-gecit-kapi", text: "Kapı." }] };
const scene = { messages: [{ author: "dm" }], gathering };

test("buluşma masa açıkken, kimse söz söylemeden gösterilir", () => {
  assert.equal(shots.due(state, scene, false), true);
  assert.equal(shots.due(state, scene, true), false);
  assert.equal(shots.due({ ...state, player: "dm" }, scene, false), false);
  assert.equal(shots.due(state, { ...scene, messages: [{ author: "guest" }] }, false), false);
  assert.equal(shots.due(state, { messages: [] }, false), false);   // eski masa
});

test("ses yokken kareyi oyuncu çevirir, sonuncudan sonra masa açılır ve bir daha gelmez", async () => {
  const { byId, doc, win, run } = page();
  const view = shots.create(doc, win);
  let drawn = 0;
  const draw = () => view.gather(state, scene, "/api/scenes/alley", () => { drawn += 1; });
  assert.equal(draw(), true);
  run();
  await new Promise(setImmediate);
  assert.equal(byId("gathering-text").textContent, "Dere yolu.");
  assert.equal(byId("gathering-text").hidden, false);
  assert.equal(view.telling, "bulusma-gecit-yer");
  assert.equal(byId("gathering-next").hidden, false);
  byId("gathering-next").click();
  run();
  assert.equal(byId("gathering-text").textContent, "Kapı.");
  assert.match(byId("gathering-art").children.at(-1).style.backgroundImage, /scene-bulusma-gecit-kapi\.jpg/);
  assert.equal(byId("gathering-art").children.length, 1);   // eski kare geçişten sonra kalkar
  byId("gathering-next").click();
  assert.equal(byId("gathering").hidden, true);
  assert.ok(drawn);
  assert.equal(draw(), false);
});

test("ses çalarken kareyi sesin parçası çevirir", async () => {
  let finish;
  const { byId, doc, win, run } = page({ enabled: true, playing: true, tell: () => new Promise(resolve => { finish = resolve; }) });
  const view = shots.create(doc, win);
  view.gather(state, scene, "/yol", () => {});
  run();
  for (const id of ["text", "status", "next"]) assert.equal(byId("gathering-" + id).hidden, true, id);   // yalnız resim
  win.roomVoice.part = 1;
  win.beat();
  assert.equal(byId("gathering-text").textContent, "Kapı.");
  finish(true);
  await new Promise(setImmediate);
  run();
  assert.equal(byId("gathering").hidden, true);
});

test("ses yarıda kesilirse söz yazıyla görünür, kareyi oyuncu çevirir", async () => {
  let finish;
  const { byId, doc, win, run } = page({ enabled: true, playing: true, tell: () => new Promise(resolve => { finish = resolve; }) });
  shots.create(doc, win).gather(state, scene, "/yol", () => {});
  run();
  assert.equal(byId("gathering-text").hidden, true);
  finish(false);
  await new Promise(setImmediate);
  assert.equal(byId("gathering-text").hidden, false);
  assert.equal(byId("gathering-next").hidden, false);
  assert.equal(byId("gathering").hidden, false);
});

test("biri söze girince anlatım kapanır", () => {
  const { byId, doc, win, run } = page();
  const view = shots.create(doc, win);
  view.gather(state, scene, "/yol", () => {});
  run();
  assert.equal(view.gather(state, { ...scene, messages: [{ author: "guest" }] }, "/yol", () => {}), false);
  assert.equal(byId("gathering").hidden, true);
  assert.equal(win.cut, true);
});

test("masanın resmi değişir; inmeyen resim eskisini bozmaz, menüde kalkar", () => {
  const { behind, doc, win, run } = page();
  const view = shots.create(doc, win);
  const layer = behind.children[0];
  view.show("alley");
  view.show("dis-dam");
  assert.equal(layer.children.length, 2);   // geçiş sürerken ikisi üst üste
  run();
  assert.match(layer.children[0].style.backgroundImage, /scene-dis-dam/);
  view.show("yok");
  run();
  assert.equal(layer.children.length, 1);
  view.show("");
  assert.equal(layer.children.length, 0);
  assert.equal(doc.body.style["--scene-art"], undefined);
});

test("buluşma yerinde açılır: yazan oyuncunun odağı ve masası durur, büyütme yalnız isteyince", () => {
  const { byId, doc, win, run } = page();
  const view = shots.create(doc, win);
  view.gather(state, scene, "/yol", () => {});
  run();
  assert.equal(Boolean(byId("table").inert), false);
  assert.equal(Boolean(byId("gathering-skip").focused), false);
  assert.equal(byId("gathering").attributes["aria-modal"], "false");
  const [grow] = byId("gathering-skip").inserted;
  assert.equal(grow.textContent, "Büyüt");
  grow.click();
  assert.equal(byId("gathering").classList.names.has("is-big"), true);
  assert.equal(byId("table").inert, true);
  assert.equal(grow.textContent, "Küçült");
  view.gather(state, scene, "/yol", () => {});                     // yenileme büyüklüğü bozmaz
  assert.equal(byId("table").inert, true);
  byId("gathering").on.keydown({ key: "Escape", stopPropagation() {} });   // önce küçülür
  assert.equal(byId("gathering").hidden, false);
  assert.equal(byId("table").inert, false);
  grow.click();
  byId("gathering-skip").click();
  assert.equal(byId("gathering").classList.names.has("is-big"), false);
  assert.equal(byId("table").inert, false);
});

test("DM konuşurken olay karesi ve arayüz kendiliğinden büyütülmez ya da silinmez", () => {
  const css = require("node:fs").readFileSync(require("node:path").join(__dirname, "../room-page.css"), "utf8");
  assert.doesNotMatch(css, /is-telling/);
});
