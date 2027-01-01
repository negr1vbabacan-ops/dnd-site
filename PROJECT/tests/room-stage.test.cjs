// Konuşma sütunu, iç ses yerleşimi, zar bonusları ve hava parçacıkları (saf işlevler).
const {test} = require("node:test");
const assert = require("node:assert/strict");
const {runInNewContext} = require("node:vm");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");

const read = name => readFileSync(join(__dirname, "..", name), "utf8");
function load(name) {
  const window = {matchMedia: () => ({matches: false})};
  runInNewContext(read(name), {window, document: {getElementById: () => null}});
  return window;
}
const plain = value => JSON.parse(JSON.stringify(value));
const stage = load("room-stage.js").roomStage;

function skillDock() {
  const window = {matchMedia: () => ({matches: false})};
  const make = () => {
    const classes = new Set();
    const actions = {};
    return {
      dataset: {}, children: [], value: "", hidden: false,
      classList: {
        toggle: (key, on) => on ? classes.add(key) : classes.delete(key),
        contains: key => classes.has(key),
      },
      addEventListener(type, callback) { actions[type] = callback; },
      fire(type) { actions[type]({preventDefault() {}}); },
      replaceChildren(...nodes) { this.children = nodes; },
      append(...nodes) { this.children.push(...nodes); },
      setAttribute(key, value) { this[key] = value; },
      focus() { this.focused = true; },
    };
  };
  const ids = ["dock", "keys", "intent", "target", "goal", "skill", "cancel", "submit", "reason"];
  const ui = Object.fromEntries(ids.map(id => [id, make()]));
  ui.intent.hidden = true;
  const document = {getElementById: id => id.startsWith("roll-") ? ui[id.slice(5)] : null, createElement: make};
  runInNewContext(read("room-stage.js"), {window, document});
  const sent = [];
  window.roomStage.onSpeak((...args) => sent.push(args));
  const item = {id: "persuasion", label: "Persuasion", say: "Persuasion zarı atıyorum.", bonus: 4};
  function show(context, locked = false, fight = false) {
    window.roomStage.rolls([item], locked, fight, context);
    return ui.keys.children[0];
  }
  return {ui, sent, show, item};
}

test("skill tuşu hedef ve amaç olmadan zar açmaz, kilitliyken ve ikinci tıkta göndermez", () => {
  const {ui, sent, show, item} = skillDock();
  show({}).fire("click");
  assert.equal(ui.intent.hidden, false);
  assert.deepEqual(sent, []);
  ui.goal.value = "  Geçiş izni almak  ";
  ui.target.value = "  ";
  ui.intent.fire("submit");
  assert.deepEqual(sent, []);
  ui.target.value = "  Nöbetçi  ";
  show({}, true);
  ui.intent.fire("submit");
  assert.deepEqual(sent, []);
  show({});
  ui.intent.fire("submit");
  ui.intent.fire("submit");
  assert.deepEqual(plain(sent), [[item.say, {roll_target: "Nöbetçi", roll_goal: "Geçiş izni almak"}]]);
  assert.equal(ui.intent.hidden, true);
});

test("tek görünür muhatap hazır gelir, oyuncu değişirse taslak taşınmaz", () => {
  const {ui, sent, show} = skillDock();
  const people = [{name: "Nöbetçi"}, {name: "Yolcu", down: true}];
  show({scope: "A", people}).fire("click");
  assert.equal(ui.target.value, "Nöbetçi");
  assert.equal(ui.goal.focused, true);
  ui.goal.value = "Geçiş izni almak";
  show({scope: "B", people});
  assert.equal(ui.intent.hidden, true);
  assert.equal(ui.goal.value, "");
  assert.deepEqual(sent, []);
});

test("kapalı tuş nedeni gösterir, dövüş hamlesi doğrudan işler", () => {
  const {ui, sent, show, item} = skillDock();
  const reasons = {persuasion: "Yakınında konuşacak kimse yok."};
  const key = show({reasons});
  assert.equal(key["aria-disabled"], "true");
  key.fire("click");
  assert.equal(ui.reason.hidden, false);
  assert.equal(ui.reason.textContent, reasons.persuasion);
  assert.equal(ui.intent.hidden, true);
  assert.deepEqual(sent, []);
  show({}, false, true).fire("click");
  assert.deepEqual(sent, [[item.say]]);
});

test("sütun DM'in son satırından bölünür; iç ses bağlı olduğu satırın ardına gelir", () => {
  const messages = [{id: 1, author: "dm"}, {id: 2, author: "onur"}, {id: 3, author: "dm"}, {id: 4, author: "guest"}];
  const {past, after} = plain(stage.split(messages, [{id: "a", after: 1}, {id: "b", after: 3}]));
  assert.deepEqual(past.map(entry => entry.id), [1, "a", 2]);
  assert.deepEqual(after.map(entry => entry.id), ["b", 4]);
  assert.deepEqual(plain(stage.split([{id: 5, author: "onur"}])), {past: [], after: [{id: 5, author: "onur"}]});
});

test("özel söz yalnız sahibinin ekranında işaret taşır", () => {
  const classes = new Set();
  const node = () => ({dataset: {}, append() {}, classList: {toggle: (key, on) => on ? classes.add(key) : classes.delete(key)}});
  const window = {matchMedia: () => ({matches: false})};
  runInNewContext(read("room-stage.js"), {window, document: {getElementById: () => null, createElement: node}});
  window.roomStage.line({id: 1, author: "onur", text: "Mühür bende.", own: true}, "onur", {});
  assert.ok(classes.has("is-own"));
  window.roomStage.line({id: 2, author: "onur", text: "Kapıyı açıyorum."}, "onur", {});
  assert.ok(!classes.has("is-own"));
  assert.match(read("room-stage.css"), /\.is-own::before \{ content: "Yalnız sen"/);
});

test("birlikte okunan cevap ve gelişme geçmişte ikinci kez yazılmaz; ikisinin iç sesi de kalır", () => {
  const messages = [{id: 1, author: "dm"}, {id: 2, author: "onur"}, {id: 3, author: "dm"}, {id: 4, author: "dm"}, {id: 5, author: "guest"}];
  const {past, after} = plain(stage.split(messages, [{id: "a", after: 3}, {id: "b", after: 4}], 2));
  assert.deepEqual(past.map(entry => entry.id), [1, 2]);
  assert.deepEqual(after.map(entry => entry.id), ["a", "b", 5]);
});

test("repliğin sahibi yalnız o paragrafta konuşan kişidir", () => {
  const voices = [{name: "Selma", text: "Su yükseliyor."}, {name: "Selma", text: "Acele et."}, {name: "Darius", text: "Dur."}];
  assert.deepEqual(plain(stage.speakersIn("“Su yükseliyor.” “Acele et.”", voices)).map(voice => voice.name), ["Selma"]);
  assert.equal(stage.speakersIn("Yağmur vuruyor.", voices).length, 0);
});

test("bonus kırılımı sunucunun toplamıyla tutmuyorsa tek bonus gösterilir", () => {
  const {bonusParts} = load("room-dice.js").roomDiceMath;
  const parts = [{label: "WIS", value: 2}, {label: "Proficiency", value: 2}];
  assert.deepEqual(plain(bonusParts(parts, {modifier: 4})), parts);
  assert.deepEqual(plain(bonusParts(parts, {modifier: 1})), [{label: "Bonus", value: 1}]);
  assert.deepEqual(plain(bonusParts(parts, null)), []);
});

test("ekrandan çıkan parçacık öbür kenardan girer", () => {
  const {drift, KINDS} = load("room-atmosphere.js").roomAtmosphere;
  const p = drift({x: 50, y: 200, k: 1, f: 1, t: 0, px: 0, py: 0}, KINDS.alley, .1, 100, 100);
  assert.equal(p.y, -24);
});

test("tam ekran katmanlarda yalnız transform ve opacity oynar, hepsi hareket azaltmada durur", () => {
  const css = read("room-stage.css");
  for (const [, body] of css.matchAll(/@keyframes [\w-]+ \{((?:[^{}]*\{[^{}]*\})*)\s*\}/g)) {
    for (const [, name] of body.matchAll(/([\w-]+)\s*:/g)) assert.ok(["transform", "opacity"].includes(name), name);
  }
  assert.match(css, /prefers-reduced-motion: reduce/);
  assert.match(read("room-atmosphere.js"), /prefers-reduced-motion: reduce/);
});
