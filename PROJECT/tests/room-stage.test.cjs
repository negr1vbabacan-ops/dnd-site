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

test("sütun DM'in son satırından bölünür; iç ses bağlı olduğu satırın ardına gelir", () => {
  const messages = [{id: 1, author: "dm"}, {id: 2, author: "onur"}, {id: 3, author: "dm"}, {id: 4, author: "guest"}];
  const {past, after} = plain(stage.split(messages, [{id: "a", after: 1}, {id: "b", after: 3}]));
  assert.deepEqual(past.map(entry => entry.id), [1, "a", 2]);
  assert.deepEqual(after.map(entry => entry.id), ["b", 4]);
  assert.deepEqual(plain(stage.split([{id: 5, author: "onur"}])), {past: [], after: [{id: 5, author: "onur"}]});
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
