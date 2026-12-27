// Sinematik zar: hareket sonucu belirlemez; yalnız sunucu cevabı gösterilir.
const {test} = require("node:test");
const assert = require("node:assert/strict");
const {runInNewContext} = require("node:vm");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");

const source = readFileSync(join(__dirname, "../room-dice.js"), "utf8");
const html = readFileSync(join(__dirname, "../room.html"), "utf8");
const css = readFileSync(join(__dirname, "../room.css"), "utf8");
const js = readFileSync(join(__dirname, "../room.js"), "utf8");
const window = {};
runInNewContext(source, {window, document: {}});
const math = window.roomDiceMath;

test("hızlı sürükleme yönünü korur, yavaş bırakış varsayılan fırlatışa döner", () => {
  const fast = math.flingFrom([{x: 0, y: 0, t: 0}, {x: 100, y: -50, t: 100}]);
  assert.equal(Math.round(fast.vx), 1000);
  assert.equal(Math.round(fast.vy), -500);
  assert.deepEqual({...math.launchVelocity(fast)}, {vx: fast.vx, vy: fast.vy});
  const slow = math.launchVelocity(math.flingFrom([{x: 0, y: 0, t: 0}]), () => .5);
  assert.ok(Math.hypot(slow.vx, slow.vy) >= 1100);
  assert.ok(slow.vy < 0, "dokunuş zarı yukarı doğru atar");
});

test("çok hızlı bırakış üst sınırla kırpılır", () => {
  const huge = math.launchVelocity({vx: 20000, vy: 0, speed: 20000});
  assert.ok(Math.hypot(huge.vx, huge.vy) <= 2400.001);
});

test("zar duvardan yansır ve sürtünmeyle yavaşlar", () => {
  const bounds = {minX: 0, maxX: 100, minY: 0, maxY: 100};
  let body = {x: 90, y: 50, vx: 800, vy: 0, angle: 0, spin: 10};
  body = math.step(body, .05, bounds);
  assert.equal(body.x, 100);
  assert.ok(body.vx < 0 && Math.abs(body.vx) < 800);
});

test("gösterilen sayı sunucu cevabından gelir, hareketten değil", () => {
  const check = math.describeRoll("adventure", {success: true, roll: {die: 17, modifier: -1, total: 16, dc: 12}});
  assert.equal(check.face, "17");
  assert.equal(check.line, "Zar 17 − bonus 1 = 16 · Gereken 12");
  assert.equal(check.verdict, "Başarı");
  assert.equal(math.describeRoll("rules", {success: false, roll: {die: 1, modifier: 2, total: 3, dc: 10}}).natural, "En düşük zar: 1");
  assert.equal(math.describeRoll("rules", {success: true, roll: {die: 20, modifier: 0, dc: 10}}).natural, "En yüksek zar: 20");
  const hit = math.describeRoll("attack", {cue: "impact", text: "Hamlen isabet etti."});
  assert.equal(hit.verdict, "İsabet");
  assert.equal(math.describeRoll("attack", {cue: "miss", text: "x"}).verdict, "Iska");
  // Sayı uydurulmaz: zar sayısı yoksa yüz sembol olur.
  assert.equal(math.describeRoll("rules", {success: true}).face, "✦");
  // Sözle ilan edilen saldırı: hesap görünür, hedefin zırhı söylenmez.
  const strike = math.describeRoll("strike", {success: true, roll: {die: 17, modifier: 5, total: 22}});
  assert.deepEqual([strike.face, strike.line, strike.verdict], ["17", "Zar 17 + bonus 5 = 22", "İsabet"]);
  assert.equal(math.describeRoll("strike", {success: false, roll: {die: 3, modifier: 5, total: 8}}).verdict, "Iska");
  assert.equal(math.describeRoll("strike", {success: false, message: "Yetişemiyor."}).verdict, "Yetişemedin");
});

test("sayfa bağlantısı: pencere, kapatma yolu, hareket azaltma, sunucu isteği", () => {
  assert.match(html, /<div id="dice-stage"[^>]*role="dialog"[^>]*aria-modal="true"/);
  assert.match(html, /id="dice-close"/);
  assert.match(html, /<script defer src="\/room-dice\.js">/);
  assert.match(source, /prefers-reduced-motion: reduce/);
  assert.match(source, /key === "Escape"/);
  assert.match(source, /pointerdown/);
  assert.match(source, /session\.promise = Promise\.resolve\(\)\.then\(session\.run\)/, "istek harekete bağlı değil");
  assert.match(css, /\.dice-stage \{[^}]*position: fixed; inset: 0/);
  assert.match(css, /\.dice-stage\[data-phase="idle"\] \.dice-die, \.dice-stage\.landed \.dice-die \{ animation: none !important; \}/);
  // Üç zar isteği de pencereden geçer; oyuncunun kendi başına zar atma düğmesi yok.
  assert.match(js, /rollDie\("attack"\)/);
  assert.match(js, /rollDie\("adventure"\)/);
  assert.match(js, /rollDie\("rules"\)/);
  assert.match(js, /rollDie\(diceKind, asked \? "İstediğin zar hazır[^"]*"\s*: "Sürükleyip fırlat ya da düğmeye bas\."\)/);
  // Oyuncunun kendi istediği zarda pencere başlığı beceri adıdır; geri alma yolu vardır.
  assert.match(js, /check_label \|\| "Kader zarı"/);
  assert.match(js, /rulesSend\("check\/cancel"\)/);
  assert.match(html, /id="rules-check-cancel"/);
  // Meşgulken (DM yanıtı beklenirken) gelen zar isteği tüketilmez; sonra açılır.
  assert.match(js, /if \(!freshCue \|\| canOpen \|\| !roomDice\) dice\.dataset\.cue = diceCue;/);
});

/* Gerçek createDice, sahte DOM ile: fare (pointerType "mouse") masaüstünde de sürükle-fırlat çalışır. */
function fakeStage() {
  const make = () => {
    const listeners = {};
    return {
      listeners, dataset: {}, style: {}, hidden: false, textContent: "", draggable: true,
      classList: {add() {}, remove() {}, contains: () => false},
      addEventListener(name, fn) { (listeners[name] ||= []).push(fn); },
      removeEventListener(name, fn) { listeners[name] = (listeners[name] || []).filter(item => item !== fn); },
      getBoundingClientRect: () => ({left: 600, top: 300, width: 120, height: 120}),
      setPointerCapture() {}, focus() {},
    };
  };
  const ids = ["dice-stage", "dice-die", "dice-face", "dice-shadow", "dice-title", "dice-hint", "dice-result",
    "dice-verdict", "dice-line", "dice-throw", "dice-close"];
  const nodes = Object.fromEntries(ids.map(id => [id, make()]));
  const doc = make();
  doc.getElementById = id => nodes[id];
  const win = make();
  win.innerWidth = 1366; win.innerHeight = 768; win.matchMedia = () => ({matches: false});
  const fire = (target, name, event) => (target.listeners[name] || []).slice().forEach(fn => fn(event));
  return {nodes, doc, win, fire};
}

test("fare: sürükle, bırak, zar atılır ve yalnız sunucu sayısı gösterilir", async () => {
  const kit = fakeStage();
  const frames = [];
  const context = {window: {}, document: kit.doc, performance: {now: () => 0}, Math, Promise, setTimeout, clearTimeout,
    requestAnimationFrame: fn => frames.push(fn) , cancelAnimationFrame() {}};
  runInNewContext(source, context);
  const dice = context.window.createDice(kit.doc, kit.win);
  let runs = 0;
  const offered = dice.offer({kind: "rules", run: async () => { runs += 1; return {success: true, roll: {die: 14, modifier: 1, total: 15, dc: 10}}; }});
  assert.equal(dice.phase(), "idle");
  const event = (x, y, t) => ({pointerId: 1, pointerType: "mouse", isPrimary: true, button: 0, buttons: 1, clientX: x, clientY: y,
    timeStamp: t, preventDefault() {}});
  kit.fire(kit.nodes["dice-die"], "pointerdown", event(660, 360, 0));
  assert.equal(dice.phase(), "dragging");
  // Hareket ve bırakış pencereye gider (imleç zarın dışına çıksa da kaçmaz).
  kit.fire(kit.win, "pointermove", event(700, 300, 40));
  kit.fire(kit.win, "pointermove", event(800, 200, 80));
  kit.fire(kit.win, "pointerup", event(900, 120, 100));
  assert.equal(dice.phase(), "flying");
  await new Promise(setImmediate);
  assert.equal(runs, 1, "asıl istek tam bir kez gider");
  assert.equal((kit.win.listeners.pointermove || []).length, 0, "bırakınca pencere dinleyicileri kalkar");
  dice.close();
  await offered;
  assert.equal(dice.phase(), "closed");
});

test("çift tıklama sonucu gizlemez; uçuşta kapatmak hata atmaz", async () => {
  const kit = fakeStage();
  let now = 0;
  const context = {window: {}, document: kit.doc, performance: {now: () => now}, Math, Promise, setTimeout, clearTimeout,
    requestAnimationFrame: () => 0, cancelAnimationFrame() {}};
  runInNewContext(source, context);
  const dice = context.window.createDice(kit.doc, kit.win);
  let answer;
  const offered = dice.offer({kind: "rules", run: () => new Promise(resolve => { answer = resolve; })});
  kit.fire(kit.nodes["dice-throw"], "click", {});
  await new Promise(setImmediate);
  now = 150;
  kit.fire(kit.nodes["dice-close"], "click", {});
  assert.equal(dice.phase(), "flying", "ikinci tık pencereyi kapatmaz");
  now = 900;
  kit.fire(kit.nodes["dice-close"], "click", {});
  assert.equal(dice.phase(), "closed", "bilerek Gizle hâlâ çalışır");
  // Cevap pencere kapandıktan sonra gelir: yakalanmamış hata olursa node testi düşürür.
  answer({success: true, roll: {die: 14, modifier: 1, total: 15, dc: 10}});
  await offered;
  await new Promise(setImmediate);
});

test("fare: ikinci bir işaretçi ya da sağ tuş sürüklemeyi başlatmaz; iptal zarı geri koyar", () => {
  const kit = fakeStage();
  const context = {window: {}, document: kit.doc, performance: {now: () => 0}, Math, Promise, setTimeout, clearTimeout,
    requestAnimationFrame: () => 0, cancelAnimationFrame() {}};
  runInNewContext(source, context);
  const dice = context.window.createDice(kit.doc, kit.win);
  dice.offer({kind: "rules", run: async () => null});
  const base = {pointerId: 1, pointerType: "mouse", clientX: 650, clientY: 350, timeStamp: 0, preventDefault() {}};
  kit.fire(kit.nodes["dice-die"], "pointerdown", {...base, button: 2, isPrimary: true});
  assert.equal(dice.phase(), "idle");
  kit.fire(kit.nodes["dice-die"], "pointerdown", {...base, button: 0, isPrimary: true});
  assert.equal(dice.phase(), "dragging");
  kit.fire(kit.win, "pointerup", {...base, pointerId: 9, timeStamp: 50});
  assert.equal(dice.phase(), "dragging", "başka işaretçinin bırakışı sayılmaz");
  kit.fire(kit.win, "pointercancel", base);
  assert.equal(dice.phase(), "idle");
  // Klavye ve düğme yolu bozulmadı.
  assert.ok(kit.nodes["dice-throw"].listeners.click.length > 0);
  assert.ok(kit.nodes["dice-die"].listeners.keydown.length > 0);
  assert.match(css, /\.dice-die \{[^}]*user-select: none/);
});

test("3B zar: gerçek d20 (20 yüz, karşılıklı toplam 21) ve cevap yüzü izleyiciye döner", () => {
  const die = math.buildDie();
  assert.equal(die.faces.length, 20);
  assert.equal(die.faces.map(face => face.value).sort((a, b) => a - b).join(), Array.from({length: 20}, (_, i) => i + 1).join());
  for (const face of die.faces) {
    const opposite = die.faces.find(other => other.n.every((v, i) => Math.abs(v + face.n[i]) < 1e-6));
    assert.equal(face.value + opposite.value, 21);
    // Duruş: bu yüzün normali izleyiciye bakar.
    const normal = math.qrotate(math.restingQuat(face), face.n);
    assert.ok(normal[2] > .9, "yüz " + face.value + " ön yüz olmalı: " + normal[2]);
  }
  assert.match(source, /canvas/);
  assert.match(html, /<canvas id="dice-canvas"/);
});

test("sinematik zar varken Zar paneli kendiliğinden açılmaz, yalnız yedek olarak açılır", () => {
  assert.match(js, /if \(freshCue && !roomDice\) \{[^}]*dice\.open = true;/s);
});

test("savaşta sırası gelen oyuncunun hamle paneli her sırada bir kez açılır", () => {
  assert.match(js, /const turnCue = ownTurn \? scene\.id \+ "\/" \+ rules\.round : "";/);
  assert.match(js, /if \(turnCue && dice\.dataset\.turnCue !== turnCue\) \{[^}]*dice\.open = true;/s);
});
