const { test } = require("node:test");
const assert = require("node:assert/strict");
const { runInNewContext } = require("node:vm");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");

test("Stitch 3D Kristal Zar ve Avantaj/Dezavantaj atışı çalışır", () => {
  const listeners = {};
  const makeEl = (extra = {}) => ({
    value: "", textContent: "", width: 160, height: 160,
    addEventListener(n, fn) { listeners[n] = fn; },
    getContext() { return null; },
    ...extra,
  });
  const nodes = {
    "crystal-die-canvas": makeEl(),
    "dice-sides": makeEl({ value: "20" }),
    "dice-adv-mode": makeEl({ value: "adv" }),
    "dice-roll-btn": makeEl(),
    "dice-tray-result": makeEl(),
  };
  const document = { getElementById: id => nodes[id] };
  const window = {};
  runInNewContext(readFileSync(join(__dirname, "../room-dice.js"), "utf8"), { document, window });
  const tray = window.createDiceTray();
  let seq = [0.2, 0.9];
  const picked = tray.roll(20, "adv", () => seq.shift());
  assert.equal(picked, 19);
  assert.match(nodes["dice-tray-result"].textContent, /Avantaj \(2d20\): \[5, 19\] → 19/);
});

test("zar sürüklenerek atılır ve tıklama yolu korunur", () => {
  const handlers = {};
  const nodes = {
    "crystal-die-canvas": {
      width: 160, height: 160,
      addEventListener(name, fn) { handlers[name] = fn; },
      getContext() { return null; },
      getBoundingClientRect() { return { left: 0, top: 0, width: 160, height: 160 }; },
    },
    "dice-sides": { value: "20", addEventListener() {} },
    "dice-adv-mode": { value: "normal" },
    "dice-roll-btn": { addEventListener() {} },
    "dice-tray-result": { textContent: "" },
  };
  const document = { getElementById: id => nodes[id] };
  const window = {};
  runInNewContext(readFileSync(join(__dirname, "../room-dice.js"), "utf8"), { document, window });
  window.createDiceTray();

  for (const name of ["pointerdown", "pointermove", "pointerup", "pointercancel"]) {
    assert.equal(typeof handlers[name], "function", name + " dinleniyor");
  }

  handlers.pointerdown({ clientX: 80, clientY: 80, pointerId: 1 });
  handlers.pointermove({ clientX: 82, clientY: 130 });
  handlers.pointerup({ clientX: 82, clientY: 130 });

  // Sürükleme bırakılınca atış yapılır; sayı yine roll() üzerinden gelir.
  assert.match(nodes["dice-tray-result"].textContent, /^1d20 = \d+$/);
});

test("sürükleme yalnız sunumu değiştirir, zar sonucunu değil", () => {
  const src = readFileSync(join(__dirname, "../room-dice.js"), "utf8");
  // Sürükleme açıları çizime ekleniyor...
  assert.match(src, /const ax = 0\.42 \+ spin \* 0\.7 \+ dragX;/);
  assert.match(src, /const ay = 0\.55 \+ spin \+ dragY;/);
  // ...ama zar hâlâ Math.random tabanlı roll() ile atılıyor.
  assert.match(src, /Math\.floor\(rng\(\) \* sides\) \+ 1/);
  assert.doesNotMatch(src, /dragX[^\n]*currentResult/);
});
