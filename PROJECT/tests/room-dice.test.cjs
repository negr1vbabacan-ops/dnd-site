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
  assert.equal(check.line, "17 − 1 = 16 · Zorluk 12");
  assert.equal(check.verdict, "Başarı");
  assert.equal(math.describeRoll("rules", {success: false, roll: {die: 1, modifier: 2, total: 3, dc: 10}}).natural, "Doğal 1");
  assert.equal(math.describeRoll("rules", {success: true, roll: {die: 20, modifier: 0, dc: 10}}).natural, "Doğal 20");
  const hit = math.describeRoll("attack", {cue: "impact", text: "Hamlen isabet etti."});
  assert.equal(hit.verdict, "İsabet");
  assert.equal(math.describeRoll("attack", {cue: "miss", text: "x"}).verdict, "Iska");
  // Sayı uydurulmaz: zar sayısı yoksa yüz sembol olur.
  assert.equal(math.describeRoll("rules", {success: true}).face, "✦");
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
  assert.match(js, /rollDie\(diceKind, asked \? "İstediğin zar hazır[^"]*"\s*: "DM bir zar istiyor\."\)/);
  // Oyuncunun kendi istediği zarda pencere başlığı beceri adıdır; geri alma yolu vardır.
  assert.match(js, /check_label \|\| "Kader zarı"/);
  assert.match(js, /rulesSend\("check\/cancel"\)/);
  assert.match(html, /id="rules-check-cancel"/);
  // Meşgulken (DM yanıtı beklenirken) gelen zar isteği tüketilmez; sonra açılır.
  assert.match(js, /if \(!freshCue \|\| canOpen \|\| !roomDice\) dice\.dataset\.cue = diceCue;/);
});
