/* Kendini tanıtma ekranı ve evren tanıtımı: ne zaman açılır, kim neyi geçebilir, söz nereye gider. */
const assert = require("node:assert/strict");
const { test } = require("node:test");
const selves = require("../room-selves.js");
const lore = require("../room-lore.js");

function element() {
  const on = {}, parts = new Map();
  return {
    hidden: true, children: [], style: {}, textContent: "", value: "", attributes: {}, on,
    classList: { toggle() {} },
    addEventListener(name, fn) { on[name] = fn; },
    setAttribute(name, value) { this.attributes[name] = value; },
    getAttribute(name) { return this.attributes[name] ?? null; },
    replaceChildren(...items) { this.children = items; },
    append(...items) { this.children.push(...items); },
    querySelectorAll: () => [],
    querySelector(name) { return parts.get(name) || parts.set(name, element()).get(name); },
    focus() {},
    click() { on.click?.(); },
  };
}

function page() {
  const nodes = new Map();
  const byId = id => nodes.get(id) || nodes.set(id, element()).get(id);
  const doc = { getElementById: byId, createElement: element, createElementNS: element, querySelectorAll: () => [] };
  return { byId, doc };
}

const person = (seat, name, more) => ({ seat, name, art: seat, done: false, away: false, text: "", ...more });
const state = { player: "onur", lobby: { phase: "playing" }, local_room: { id: "oda" } };
const scene = (turn, ...people) => ({ messages: [{ author: "dm" }], selves: { turn, people } });

test("tanıtım masa açıkken, kimse oyuna söz söylemeden gösterilir", () => {
  const open = scene("onur", person("onur", "Ysra"));
  assert.equal(selves.due(state, open), true);
  assert.equal(selves.due({ ...state, player: "dm" }, open), false);
  assert.equal(selves.due(state, { ...open, messages: [{ author: "onur" }] }), false);
  assert.equal(selves.due(state, scene(null, person("onur", "Ysra", { done: true }))), false);
  assert.equal(selves.due(state, { messages: [] }), false);   // eski masa
});

test("söz, mikrofon ve Geç kendi sözüne işler; hepsi bitince hikâye başlar", async () => {
  const { byId, doc } = page();
  const view = selves.create(doc, {});
  const sent = [];
  let started = 0;
  const send = async (path, body) => { sent.push([path, body]); };
  const draw = now => view.render(state, now, send, () => { started += 1; });
  assert.equal(view.hear("Kapıyı açıyorum."), false);   // ekran kapalıyken söz oyuna gider
  assert.equal(draw(scene("guest", person("guest", "Doran"), person("onur", "Ysra"))), true);
  assert.match(byId("selves-now").textContent, /Beklemeden sen de/);
  assert.equal(view.hear("Ben Ysra."), true);
  assert.equal(view.hear("Demirciydim."), true);
  assert.equal(byId("selves-text").value, "Ben Ysra. Demirciydim.");
  byId("selves-form").on.submit({ preventDefault() {} });
  await new Promise(setImmediate);
  assert.deepEqual(sent, [["/api/introduction", { text: "Ben Ysra. Demirciydim." }]]);
  // Sözü bitti: konuşan arkadaşını geçemez, bağlantısı kopanı geçebilir.
  const mine = person("onur", "Ysra", { done: true, text: "Ben Ysra." });
  draw(scene("guest", person("guest", "Doran"), mine));
  assert.equal(byId("selves-skip").hidden, true);
  draw(scene("guest", person("guest", "Doran", { away: true }), mine));
  assert.equal(byId("selves-skip").hidden, false);
  byId("selves-skip").click();
  await new Promise(setImmediate);
  assert.deepEqual(sent[1], ["/api/introduction", { seat: "guest" }]);
  draw(scene(null, person("guest", "Doran", { done: true }), mine));
  await new Promise(resolve => setTimeout(resolve, 5));
  assert.equal(started, 1);
  assert.equal(byId("selves").hidden, true);
});

test("arkadaşın son sözü okunacak kadar kalır, Geç onu beklemeden kapatır", () => {
  const { byId, doc } = page();
  const view = selves.create(doc, {});
  let started = 0;
  const friend = person("guest", "Doran", { done: true, text: "Ben Doran." });
  view.render(state, scene("onur", person("onur", "Ysra"), friend), async () => {}, () => { started += 1; });
  view.render(state, scene(null, person("onur", "Ysra", { done: true }), friend), async () => {}, () => { started += 1; });
  assert.equal(started, 0);
  byId("selves-skip").click();
  assert.equal(started, 1);
});

test("evren tanıtımı lobide masa başına bir kez açılır", () => {
  const { byId, doc } = page();
  const saved = new Map();
  const later = [];
  const win = { localStorage: { getItem: key => saved.get(key) ?? null, setItem: (key, value) => saved.set(key, value) }, innerWidth: 1600, innerHeight: 900,
    setTimeout: fn => later.push(fn), clearTimeout() {}, requestAnimationFrame: () => 1 };
  byId("lore-tale").children = ["Bir.", "İki.", "Üç."].map(textContent => Object.assign(element(), { textContent, dataset: {} }));
  const view = lore.create(doc, win);
  const opening = { id: "a", region: "Veradan", place: "Korvath yolu", where: "Batıda.", culture: "Borç.", spot: [1, 2],
    people: [{ name: "Selma", role: "Muhafız", about: "Adil." }] };
  const lobby = { player: "onur", lobby: { phase: "lobby" }, local_room: { id: "oda", room_code: "ABC-DEF" }, opening };
  view.render(lobby);
  assert.equal(byId("lore").hidden, false);
  assert.equal(byId("lore-code").querySelector("strong").textContent, "ABC-DEF");
  // Cümleler kendi akar; "Devam" beklemeden geçirir, son cümleden sonra toprakların adı gelir.
  assert.equal(byId("lore-lands").hidden, true);
  later.shift()();
  byId("lore-next").click();
  byId("lore-next").click();
  assert.equal(byId("lore-lands").hidden, true);
  byId("lore-next").click();
  assert.equal(byId("lore-lands").hidden, false);
  assert.equal(byId("lore-next").hidden, true);
  byId("lore-go").click();
  view.render(lobby);
  assert.equal(byId("lore").hidden, true);
  assert.equal(lore.due({ ...lobby, lobby: { phase: "playing" } }, false), false);
});

test("öneriler sözün yanında durur, tıklanınca söze eklenir, yenilemede yeniden çizilmez", () => {
  const { byId, doc } = page();
  const view = selves.create(doc, {});
  const now = scene("onur", person("onur", "Ysra"));
  now.selves.cues = {
    tell: [{ topic: "Amacın", text: "Kardeşimi arıyorum", told: false }],
    keep: [{ text: "Onu ben ittim.", why: "Secret'ın bu." }],
  };
  view.render(state, now, async () => {}, () => {});
  assert.equal(byId("selves-tell").hidden, false);
  assert.equal(byId("selves-keep").hidden, false);
  const row = byId("selves-tell-list").children[0];
  row.children[0].click();
  assert.equal(byId("selves-text").value, "Kardeşimi arıyorum.");
  view.render(state, now, async () => {}, () => {});
  assert.equal(byId("selves-tell-list").children[0], row);
  // Sözünü bitirince ikisi de kapanır.
  view.render(state, { ...now, selves: { ...now.selves, turn: "guest", people: [person("guest", "Doran"), person("onur", "Ysra", { done: true })] } }, async () => {}, () => {});
  assert.equal(byId("selves-keep").hidden, true);
});

test("mikrofon tuşunun yazısı gerçek mikrofonla uyuşur: sessize alınınca değişir, tek cümlede durdurur", () => {
  const { byId, doc } = page();
  const win = { roomMic: { recording: false } };
  const view = selves.create(doc, win);
  const draw = () => view.render(state, scene("onur", person("onur", "Ysra")), async () => {}, () => {});
  const clicked = [];
  for (const id of ["mic-start", "mic-mute", "mic-stop"]) byId(id).on.click = () => clicked.push(id);
  byId("mic-start").hidden = true;                                 // sürekli dinleme açık
  byId("mic-mute").setAttribute("data-state", "on");
  draw();
  assert.equal(byId("selves-mic").textContent, "Mikrofonu kapat");
  byId("selves-mic").click();
  byId("mic-mute").setAttribute("data-state", "off");              // room-mic: sessizde de mic-start gizli kalır
  byId("mic-status").textContent = "Mikrofon sessize alındı.";
  draw();
  assert.equal(byId("selves-mic").textContent, "Mikrofonla anlat");
  assert.equal(byId("selves-status").textContent, "Mikrofon sessize alındı.");
  byId("mic-start").hidden = false;                                // tek cümlelik kayıt
  win.roomMic.recording = true;
  draw();
  assert.equal(byId("selves-mic").textContent, "Mikrofonu kapat");
  byId("selves-mic").click();
  assert.deepEqual(clicked, ["mic-mute", "mic-stop"]);
});

test("mikrofon açılamazsa nedeni tanıtım ekranında görünür", () => {
  const { byId, doc } = page();
  const view = selves.create(doc, {});
  view.render(state, scene("onur", person("onur", "Ysra")), async () => {}, () => {});
  byId("mic-start").hidden = false;
  byId("mic-start").on.click = () => { byId("mic-status").textContent = "Mikrofon kullanılamıyor."; };
  byId("selves-mic").click();
  view.render(state, scene("onur", person("onur", "Ysra")), async () => {}, () => {});
  assert.equal(byId("selves-status").textContent, "Mikrofon kullanılamıyor.");
});

test("boş sözle Kendimi tanıttım: ne yapılacağı yazar, yenilemede silinmez, Geç yolu söylenir", async () => {
  const { byId, doc } = page();
  const view = selves.create(doc, {});
  const sent = [];
  const draw = () => view.render(state, scene("onur", person("onur", "Ysra")), async (path, body) => { sent.push(body); }, () => {});
  draw();
  byId("selves-form").on.submit({ preventDefault() {} });
  draw();                                                          // oda durumu yenilendi
  assert.match(byId("selves-status").textContent, /yaz.*“Geç”/);
  assert.deepEqual(sent, []);
  view.hear("Ben Ysra.");
  assert.equal(byId("selves-status").textContent, "");
  byId("selves-skip").click();
  await new Promise(setImmediate);
  assert.deepEqual(sent, [{}]);
});
