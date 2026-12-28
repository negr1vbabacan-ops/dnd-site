const { test } = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { runInNewContext } = require("node:vm");

const window = {};
runInNewContext(readFileSync(join(__dirname, "..", "room-minimap.js"), "utf8"), { window });
const { fit, zoom, around, road, learned } = window.roomMinimapMath;

test("harita kenardan taşmaz ve en çok bütün kıta kadar uzaklaşır", () => {
  const corner = around({ x: 10, y: 990 }, 340, 1.6);
  assert.ok(corner.x === 0 && corner.y + corner.tall <= 1000);
  const whole = fit({ x: 500, y: 500, wide: 9000 }, 1.6);
  assert.deepEqual([whole.x, whole.y, whole.wide, whole.tall], [0, 0, 1600, 1000]);
  const tallPanel = fit({ x: 0, y: 0, wide: 9000 }, 1);
  assert.equal(tallPanel.wide, 1000);
});

test("tekerlek imlecin altındaki noktayı yerinde tutar", () => {
  const box = { x: 400, y: 300, wide: 400, tall: 250 }, at = { x: .25, y: .8 };
  const next = zoom(box, .8, at, 1.6);
  assert.ok(Math.abs(next.x + next.wide * at.x - (box.x + box.wide * at.x)) < 1e-6);
  assert.ok(Math.abs(next.y + next.tall * at.y - (box.y + box.tall * at.y)) < 1e-6);
  assert.equal(zoom({ ...box, wide: 220, tall: 137.5 }, .5, at, 1.6).wide, 220);
});

test("yol, gidilen yerleri sırasıyla birleştirir; tek yerde yol yoktur", () => {
  assert.equal(road([]), "");
  assert.equal(road([{ x: 1, y: 2 }]), "");
  const line = road([{ x: 0, y: 0 }, { x: 100, y: 0 }, { x: 100, y: 100 }]);
  assert.equal(line.match(/M/g).length, 2);
  assert.ok(line.startsWith("M0 0Q50 ") && line.endsWith(" 100 100") && !line.includes("NaN"));
});

test("yeni öğrenilen yer bir kez, kademesiyle haber verilir", () => {
  const plain = value => JSON.parse(JSON.stringify(value));
  const known = [{ id: "korvath", ad: "Korvath", level: 3, near: 4 }, { id: "hargate", ad: "Hargate", level: 1, said: "Hargate yolu kapalı." }];
  assert.deepEqual(plain(learned({ map: 1, korvath: 1 }, known, true)).map(item => item.title), ["Haritada açıldı: Korvath", "Adını duydun: Hargate"]);
  assert.deepEqual(plain(learned({ map: 1, korvath: 3, hargate: 1 }, known, true)), []);
  const told = learned({ map: 1, korvath: 3, hargate: 1 }, [{ ...known[1], level: 2 }], true);
  assert.equal(told[0].title, "Artık bilgin var: Hargate");
  assert.equal(told[0].text, "Hargate yolu kapalı.");
});

test("harita yokken gidilen yer haber olmaz, duyulan ad olur; harita gelince o söylenir", () => {
  const known = [{ id: "korvath", ad: "Korvath", level: 3, near: 4 }, { id: "hargate", ad: "Hargate", level: 1, said: "" }];
  assert.equal(learned({}, known, false).map(item => item.id).join(), "hargate");
  assert.equal(learned({ korvath: 3, hargate: 1 }, known, true).map(item => item.title).join(), "Artık bir haritan var");
});

test("çok haber iki satırda toplanır", () => {
  const known = ["A", "B", "C", "D", "E"].map(ad => ({ id: ad, ad, level: 1, said: ad }));
  const news = learned({ map: 1 }, known, true);
  assert.equal(news.length, 2);
  assert.equal(news[1].title, "4 yer daha öğrendin");
  assert.equal(news[1].text, "B, C, D, E");
});
