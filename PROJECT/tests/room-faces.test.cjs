const { test } = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { runInNewContext } = require("node:vm");

const window = {};
runInNewContext(readFileSync(join(__dirname, "..", "room-faces.js"), "utf8"), { window });
const { speakerAt, newcomers, weighs } = window.roomFacesMath;

test("yüz sesi izler: parçanın neresindeyse o konuşan", () => {
  const part = [[null, 20, ""], ["selma", 60, "urgent"], ["darius", 20, ""]];
  assert.equal(speakerAt(part, .1).id, null);
  assert.deepEqual({ ...speakerAt(part, .5) }, { id: "selma", mood: "urgent" });
  assert.equal(speakerAt(part, .9).id, "darius");
  assert.equal(speakerAt(undefined, .5).id, null);
});

test("ilk karşılaşma bir kez olur: sayfa yenilenince ve figüranda giriş yok", () => {
  const people = [{ id: "a", entrance: "plain" }, { id: "b", entrance: null }, { id: "c", entrance: "grand", down: true }];
  const ids = (...rest) => newcomers(people, ...rest).map(person => person.id).join();
  assert.equal(ids(null, false), "");
  assert.equal(ids(null, true), "a");
  assert.equal(ids(new Set(), false), "a");
  assert.equal(ids(new Set(["a"]), false), "");
});

test("sahne yalnız yeni ağır sözde kararır: açılışta, eski sözde ve art arda kararmaz", () => {
  assert.equal(weighs(null, 12, Infinity), false);
  assert.equal(weighs(12, 12, Infinity), false);
  assert.equal(weighs(12, 15, Infinity), true);
  assert.equal(weighs(12, 15, 5000), false);
});
