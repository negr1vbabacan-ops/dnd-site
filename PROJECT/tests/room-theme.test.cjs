const { test } = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { runInNewContext } = require("node:vm");

const window = {};
runInNewContext(readFileSync(join(__dirname, "..", "room-theme.js"), "utf8"), { window });
const { themes, motif, CLASSES } = window.roomThemeMath;

test("her class'ın kendi sembolü ve rengi vardır", () => {
  assert.equal(Object.keys(CLASSES).length, 12);
  assert.equal(new Set(Object.values(CLASSES).map(own => own[1])).size, 12);
});

test("aynı class'tan iki kişi aynı renge düşmez, sıra değişmedikçe renk de değişmez", () => {
  const party = [{ id: "onur", name: "Kaan", archetype: "rogue" }, { id: "guest", name: "Ece", archetype: "rogue" },
    { id: "p3", name: "Ada", archetype: "warlock" }];
  const first = themes(party), again = themes(party);
  const hues = Object.values(first).map(theme => theme.hue);
  assert.equal(new Set(hues).size, 3);
  assert.deepEqual(first, again);
  assert.equal(first.onur.hue, CLASSES.rogue[0]);
});

test("ezgi addan doğar, adsız ve class'sız karakterde de çalar", () => {
  assert.deepEqual([...motif("Ece", 200)], [...motif("ECE", 200)]);
  assert.notDeepEqual([...motif("Ece", 200)], [...motif("Kaan", 200)]);
  for (const name of ["", "123", "Şâkir"]) assert.ok(motif(name, 200).every(pitch => pitch >= 200 && pitch <= 400), name);
  assert.equal(themes([{ id: "guest", name: "" }]).guest.notes.length, 4);
});
