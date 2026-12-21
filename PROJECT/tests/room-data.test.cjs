const {test} = require("node:test");
const assert = require("node:assert/strict");
const {runInNewContext} = require("node:vm");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");

test("Onay sözcüğü Türkçe İ/ı farkından etkilenmez", () => {
  const window = {};
  runInNewContext(readFileSync(join(__dirname, "../room-data.js"), "utf8"), {window});
  const n = window.vaeltharData.normalizePhrase;
  for (const text of ["SİL", "sil", "Sil", " sıl ", "SIL"]) assert.equal(n(text), n("SİL"), text);
  assert.notEqual(n("silme"), n("SİL"));
  assert.equal(n("kampanyayı  sil"), n("KAMPANYAYI SİL"));
});
