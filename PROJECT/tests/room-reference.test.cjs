/* DM reference panel: hidden and silent for seats, searchable for the DM. */
const {test} = require("node:test");
const assert = require("node:assert/strict");
const {createDmReference, matches} = require("../room-reference.js");

function element(tag = "div") {
  return {tag, hidden:false, value:"", textContent:"", className:"", dataset:{}, children:[], attributes:{}, handlers:{},
    setAttribute(name, value) { this.attributes[name] = value; },
    addEventListener(type, handler) { this.handlers[type] = handler; },
    replaceChildren(...children) { this.children = children; },
    append(...children) { this.children.push(...children); }};
}
function fakeDocument() {
  const nodes = new Map();
  return {nodes, getElementById(id) { if (!nodes.has(id)) nodes.set(id, element()); return nodes.get(id); }, createElement: element};
}
const walk = (node, found = []) => { found.push(node); for (const c of node.children || []) walk(c, found); return found; };
const allText = node => walk(node).map(n => n.textContent || "").join(" | ");

const DATA = {attribution: "SRD 5.2.1 CC-BY-4.0", sections: [
  {id: "conditions", title: "Durumlar", intro: "giriş", entries: [
    {id: "cond-prone", title: "Prone", lines: ["Kendi attack roll'larında Disadvantage."]},
    {id: "cond-stunned", title: "Stunned", lines: ["Incapacitated."]}]},
  {id: "monsters", title: "Canavar statları", intro: "x", entries: [
    {id: "mon-wolf", title: "Wolf", stats: {type: "Beast", cr: "1/4", xp: 50, ac: 13, hp: "11", speed: "40 ft"}, lines: ["Bite +4"]}]},
  {id: "names", title: "İsim tabloları", intro: "y", entries: [{id: "n", title: "Ad", names: ["Alwen", "Brenna"]}]},
]};
const settle = () => new Promise(resolve => setTimeout(resolve, 0));

test("hidden for seats and nothing is fetched", async () => {
  const doc = fakeDocument();
  const calls = [];
  const ref = createDmReference(async path => { calls.push(path); return DATA; }, doc);
  assert.equal(ref.render({player: "onur"}), false);
  await settle();
  assert.equal(doc.nodes.get("dm-reference").hidden, true);
  assert.deepEqual(calls, []);
});

test("the DM loads once and sees the first section", async () => {
  const doc = fakeDocument();
  const calls = [];
  const ref = createDmReference(async path => { calls.push(path); return DATA; }, doc);
  assert.equal(ref.render({player: "dm"}), true);
  ref.render({player: "dm"});
  await settle();
  assert.deepEqual(calls, ["/api/dm/reference"]);
  assert.equal(doc.nodes.get("dm-reference").hidden, false);
  const body = allText(doc.nodes.get("dm-ref-body"));
  assert.match(body, /Prone/);
  assert.doesNotMatch(body, /Wolf/);
  assert.equal(doc.nodes.get("dm-ref-attribution").textContent, DATA.attribution);
});

test("search crosses sections and drops the tab selection", async () => {
  const doc = fakeDocument();
  const ref = createDmReference(async () => DATA, doc);
  ref.render({player: "dm"});
  await settle();
  ref.setQuery("WOLF");
  assert.match(allText(doc.nodes.get("dm-ref-body")), /Wolf/);
  assert.match(allText(doc.nodes.get("dm-ref-body")), /AC 13/);
  ref.setQuery("zzzz");
  assert.match(allText(doc.nodes.get("dm-ref-body")), /Eşleşme yok/);
});

test("matches needs every term", () => {
  const section = DATA.sections[0];
  assert.equal(matches(section.entries[0], section, ["prone", "disadvantage"]), true);
  assert.equal(matches(section.entries[0], section, ["prone", "wolf"]), false);
});

test("name roll picks from the list with the injected random", async () => {
  const doc = fakeDocument();
  const ref = createDmReference(async () => DATA, doc, () => 0.99);
  ref.render({player: "dm"});
  await settle();
  ref.setQuery("alwen");
  const nodes = walk(doc.nodes.get("dm-ref-body"));
  const button = nodes.find(n => n.tag === "button");
  button.handlers.click();
  const out = nodes.find(n => n.className === "dm-ref-roll");
  assert.equal(out.textContent, "Brenna");
});
