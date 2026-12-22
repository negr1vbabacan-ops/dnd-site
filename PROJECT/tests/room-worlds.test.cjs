/* Kayıtlı dünyalar listesi ve lobideki açılış kartı. */
const {test} = require("node:test");
const assert = require("node:assert/strict");
const {runInNewContext} = require("node:vm");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const source = readFileSync(join(__dirname, "../room-worlds.js"), "utf8");

function page(extra = {}) {
  const make = () => ({
    children:[], dataset:{}, hidden:false, textContent:"",
    append(...nodes) { this.children.push(...nodes); },
    replaceChildren(...nodes) { this.children = nodes; },
    replaceWith(node) { this.replaced = node; },
    setAttribute() {}, focus() {}, select() {},
    addEventListener(type, run) { this[type] = run; },
  });
  const ids = {};
  const document = {
    createElement: tag => ({...make(), tag}),
    getElementById: id => ids[id] ||= make(),
  };
  const window = {};
  runInNewContext(source, {window, document, ...extra});
  return {ids, worlds:window.roomWorlds};
}
const all = node => [node, ...node.children.flatMap(all)];
const world = (extra = {}) => ({
  id:"room-1", party:"3 kişilik oyun", land:"Skarvheim toprakları", title:"Buz İskelesi", place:"Hrafnvik",
  art:"hrafnvik", characters:["Mira", "Doran"], status:"playing", status_label:"Sürüyor", current:false, ...extra,
});

test("a saved world is named by its party and its land, and resumes by id", () => {
  const {ids, worlds} = page();
  worlds.renderWorlds([world(), world({id:"room-2", party:"Tek kişilik oyun", characters:[]})]);
  assert.equal(ids["saved-tables"].hidden, false);
  const [first, second] = ids["saved-table-list"].children.map(all);
  assert.ok(first.some(node => node.textContent === "3 kişilik oyun · Skarvheim toprakları"));
  assert.ok(first.some(node => node.textContent === "Mira, Doran"));
  const form = first.find(node => node.tag === "form");
  assert.equal(form.action, "/?menu=resume");
  const input = first.find(node => node.tag === "input");
  assert.deepEqual([input.name, input.value], ["world", "room-1"]);
  assert.ok(second.some(node => node.textContent === "Tek kişilik oyun · Skarvheim toprakları"));
  assert.ok(!second.some(node => node.tag === "small"));
});

test("a world still in its lobby does not borrow the lobby page's own class", () => {
  const {ids, worlds} = page();
  worlds.renderWorlds([world({status:"lobby", status_label:"Hazırlanıyor"})]);
  const badge = all(ids["saved-table-list"]).find(node => node.textContent === "Hazırlanıyor");
  assert.ok(!badge.className.split(" ").includes("lobby"));
});

test("the return code is asked for only on demand and lands in a field", async () => {
  const asked = [];
  const {ids, worlds} = page({
    fetch:async (url, options) => { asked.push([url, options.body]); return {ok:true, json:async () => ({code:"gizli-kod"})}; },
    navigator:{clipboard:{writeText:async () => { throw new Error("izin yok"); }}},
  });
  worlds.renderWorlds([world()]);
  const nodes = all(ids["saved-table-list"]);
  const button = nodes.find(node => node.textContent === "Dönüş kodunu göster");
  assert.equal(button.type, "button");
  assert.equal(asked.length, 0);
  await button.click();
  assert.deepEqual(asked, [["/api/worlds/return-code", '{"world":"room-1"}']]);
  assert.deepEqual([button.replaced.value, button.replaced.readOnly], ["gizli-kod", true]);
  assert.ok(nodes.some(node => /Kodu kopyala\..*Kimseyle paylaşma/.test(node.textContent)));
});

test("an empty list hides the section", () => {
  const {ids, worlds} = page();
  worlds.renderWorlds([]);
  assert.equal(ids["saved-tables"].hidden, true);
});

test("the lobby shows the opening scenario of this table", () => {
  const {ids, worlds} = page();
  worlds.renderOpening({id:"buz-iskelesi", title:"Buz İskelesi", place:"Hrafnvik", land:"Skarvheim toprakları",
    prologue:["Bir.", "İki."], destination:"Hrafnvik'e"});
  assert.equal(ids["lobby-opening"].hidden, false);
  assert.equal(ids["lobby-opening-land"].textContent, "Hrafnvik · Skarvheim toprakları");
  assert.deepEqual(ids["lobby-opening-text"].children.map(node => node.textContent), ["Bir.", "İki."]);
  assert.equal(ids["creator-destination"].textContent, "Hrafnvik'e");
  worlds.renderOpening(null);
  assert.equal(ids["lobby-opening"].hidden, true);
});

test("more than three worlds offers one button that opens the rest", () => {
  const {ids, worlds} = page();
  const added = [];
  worlds.renderWorlds([world()]);
  assert.equal(ids["saved-tables-more"].hidden, true);
  ids["saved-table-list"].classList = {add:name => added.push(name)};
  worlds.renderWorlds([1, 2, 3, 4].map(n => world({id:"room-" + n})));
  const more = ids["saved-tables-more"];
  assert.deepEqual([more.hidden, more.textContent], [false, "Hepsini göster (4)"]);
  more.onclick();
  assert.deepEqual([added, more.hidden], [["is-all"], true]);
});
