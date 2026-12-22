const test = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const vm = require("node:vm");

const context = vm.createContext({ window: {} });
for (const file of ["room-vision.js", "room-dice.js"]) vm.runInContext(readFileSync(join(__dirname, "..", file), "utf8"), context);
const { frame, aim, spread, readingTime, LOOKING } = context.window.roomVisionMath;
const { teeter } = context.window.roomDiceMath;

test("resim her ekranda görüşü doldurur ve kamera kenarı aşmaz", () => {
  for (const [width, height] of [[1440, 900], [900, 900], [390, 397], [2560, 700]]) {
    const size = frame(width, height);
    assert.ok(size.width >= width && size.height >= height);
    assert.ok(Math.abs(size.width / size.height - 16 / 9) < 1e-9);
    for (const x of [0, 38, 100]) {
      const at = aim(x, size, width);
      assert.ok(at >= 0 && at <= size.reach);
    }
  }
});

test("yazılar üst üste binmez ve ekranın altına taşmaz", () => {
  const box = (x, y) => ({ x, y, w: 120, h: 30 });
  const placed = spread([box(100, 380), box(110, 385), box(105, 500), box(400, 380)], 400);
  for (const [index, one] of placed.entries()) {
    assert.ok(one.y <= 400);
    for (const other of placed.slice(index + 1)) assert.ok(Math.abs(one.x - other.x) >= 120 || Math.abs(one.y - other.y) >= 30);
  }
  assert.equal(placed[3].y, 380);
});

test("etrafa bakma sözü kamerayı döndürür, başka söz döndürmez", () => {
  for (const text of ["Etrafıma bakıyorum.", "Etrafıma şöyle bir bakıyorum", "Ne görüyorum?", "Çevreye göz gezdiriyorum"]) assert.match(text, LOOKING);
  for (const text of ["Ansel'e bakıyorum.", "Kapıyı açıyorum."]) assert.doesNotMatch(text, LOOKING);
});

test("ağır zar komşu yüzden başlar, kenarda bekler, sunucunun yüzünde biter", () => {
  assert.equal(teeter(0), 0);
  assert.ok(Math.abs(teeter(1) - 1) < 1e-9);
  for (let t = .36; t < .8; t += .02) assert.ok(teeter(t) > .37 && teeter(t) < .5, "kenarda: " + t);
});

test("yazı okunmadan geri çekilmez: uzun söz daha uzun durur", () => {
  assert.ok(readingTime("Evet.") >= 6000);
  assert.ok(readingTime("a".repeat(400)) > 25000);
});
