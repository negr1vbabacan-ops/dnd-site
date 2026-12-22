const { test } = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync, existsSync } = require("node:fs");
const { join } = require("node:path");
const { runInNewContext } = require("node:vm");

const root = join(__dirname, "..");
const read = name => readFileSync(join(root, name), "utf8");

test("Oyundaki harita sahnenin toprağında açılır, toprak yoksa bütün kıtada", () => {
  const window = {};
  runInNewContext(read("room-map.js"), { window });
  const { landIn } = window.vaeltharWorldMap, lands = ["Skarvheim", "Veradan"];
  assert.equal(landIn("Korvath yolu · Veradan", lands), "veradan");
  assert.equal(landIn("", lands), "butun");
  assert.equal(landIn(undefined, lands), "butun");
});

test("Harita düğmesi masada ve ana sayfada var, betik yükleniyor", () => {
  const html = read("room.html");
  assert.match(html, /src="\/room-map\.js"/);
  assert.match(html.slice(html.indexOf('class="hud-top"')), /data-open-map/);
  assert.match(html.slice(html.indexOf('id="home-lands"'), html.indexOf('id="table"')), /data-open-map/);
});

test("3B harita dışarıdan hiçbir şey yüklemez ve verisi yanındadır", () => {
  for (const name of ["index.html", "harita.css", "harita.js", "arazi.js"]) {
    const outside = read("harita/" + name).match(/https?:\/\/[^\s"')]+/g) || [];
    assert.deepEqual(outside.filter(url => url !== "http://www.w3.org/2000/svg"), [], name);
  }
  for (const name of ["yukseklik.bin.gz", "zemin.webp", "zemin-kucuk.webp", "egim.jpg", "maske.jpg", "sahne.json", "yerler.json"]) {
    assert.ok(existsSync(join(root, "harita/veri", name)), name);
  }
});

test("Mekân sayfasında önce anlatım, sonra harita kutusu gelir", () => {
  const page = read("site/wiki/mekanlar/korvath.html");
  assert.ok(page.indexOf("Zalim bir liman kenti") < page.indexOf('class="place-box"'));
  assert.equal(page.split('class="place-box"').length, 2);
});
