const { test } = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { runInNewContext } = require("node:vm");

const window = {};
runInNewContext(readFileSync(join(__dirname, "..", "room-minimap.js"), "utf8"), { window });
const { fit, zoom, around, road } = window.roomMinimapMath;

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
