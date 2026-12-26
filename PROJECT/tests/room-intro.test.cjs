const assert = require("node:assert/strict");
const { test } = require("node:test");
const { create, due, reached } = require("../room-intro.js");

function element() {
  const classes = new Set();
  const on = {};
  return {
    hidden: true, children: [], style: {}, textContent: "", on,
    classList: { toggle(name, state) { classes[state ? "add" : "delete"](name); }, contains: name => classes.has(name) },
    addEventListener(name, fn) { on[name] = fn; },
    replaceChildren(...items) { this.children = items; },
    append(...items) { this.children.push(...items); },
    focus() {},
  };
}

function table(voice = {}) {
  const elements = new Map();
  const byId = id => elements.get(id) || elements.set(id, element()).get(id);
  const saved = new Map();
  let finish;
  const calls = { interrupted: 0, told: [] };
  const win = {
    localStorage: { getItem: key => saved.get(key) ?? null, setItem: (key, value) => saved.set(key, value) },
    roomVoice: {
      part: 0, playing: true, enabled: true,
      tell(message) { calls.told.push(message); return new Promise(resolve => { finish = resolve; }); },
      interrupt() { calls.interrupted += 1; },
      ...voice,
    },
  };
  const intro = create({ getElementById: byId, createElement: element }, win);
  return { intro, byId, win, calls, finish: async value => { finish(value); await new Promise(setImmediate); } };
}

const state = { player: "onur", lobby: { phase: "playing" }, local_room: { id: "oda" } };
const scene = {
  messages: [{ author: "dm" }],
  intro: { id: 7, paragraphs: ["Karşılama", "Ysra", "Doran", "Görev"], parts: 3, faces: [{ art: "a", name: "Ysra" }, { art: "b", name: "Doran" }] },
};
const path = "/api/scenes/alley";

test("the speech is due once, at the open table, before anyone has spoken", () => {
  assert.equal(due(state, scene, false), true);
  assert.equal(due(state, scene, true), false);
  assert.equal(due({ ...state, player: "dm" }, scene, false), false);
  assert.equal(due({ ...state, lobby: { phase: "lobby" } }, scene, false), false);
  assert.equal(due(state, { ...scene, messages: [{ author: "dm" }, { author: "onur" }] }, false), false);
  assert.equal(due(state, { messages: [] }, false), false);
});

test("the first voice part covers the greeting and the first character", () => {
  assert.deepEqual([0, 1, 2, 9].map(part => reached(part, 4)), [1, 2, 3, 3]);
});

test("the speech is heard, the story starts when the player says so, and it does not come back", () => {
  const { intro, byId, calls } = table();
  let started = 0;
  assert.equal(intro.render(state, scene, path, () => { started += 1; }), true);
  assert.equal(calls.told[0].url, path + "/narration/7.wav");
  assert.equal(calls.told[0].parts, 3);
  assert.ok(calls.told[0].text, "hoparlörden dönen açılış sesi söz sayılmasın diye metin de gider");
  assert.equal(byId("intro").hidden, false);
  assert.equal(byId("table").inert, true);
  assert.equal(byId("intro-faces").children[0].classList.contains("is-now"), true);
  // Ağ yenilemesi konuşmayı baştan başlatmaz.
  assert.equal(intro.render(state, scene, path, () => {}), true);
  assert.equal(calls.told.length, 1);
  byId("intro-go").on.click();
  assert.equal(started, 1);
  assert.equal(byId("intro").hidden, true);
  assert.equal(byId("table").inert, false);
  assert.equal(intro.render(state, scene, path, () => {}), false);
});

test("a silent or blocked voice leaves the whole text and the choice to the player", async () => {
  const seat = table({ playing: false });
  let started = 0;
  seat.intro.render(state, scene, path, () => { started += 1; });
  await seat.finish(false);
  assert.equal(started, 0);
  assert.equal(seat.byId("intro-go").textContent, "Hikâyeye başla");
  assert.equal(seat.byId("intro-listen").hidden, false);
  assert.ok(seat.byId("intro-text").children.every(p => p.classList.contains("is-told")));
});

test("a friend who speaks first closes the speech without starting the opening voice", () => {
  const { intro, byId, calls } = table();
  let started = 0;
  intro.render(state, scene, path, () => { started += 1; });
  const spoken = { ...scene, messages: [{ author: "dm" }, { author: "guest" }] };
  assert.equal(intro.render(state, spoken, path, () => {}), false);
  assert.equal(calls.interrupted, 1);
  assert.equal(started, 0);
  assert.equal(byId("intro").hidden, true);
  assert.equal(byId("table").inert, false);
});
