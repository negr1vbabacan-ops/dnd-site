/* DM screen: draws the server's DM board and sends clock commands only. */
const {test} = require("node:test");
const assert = require("node:assert/strict");
const {createDmBoard, seatState, missingText, secretNote} = require("../room-dm.js");

function element(tag = "div") {
  return {
    tag, hidden:false, disabled:false, value:"", textContent:"", className:"", dataset:{}, children:[],
    attributes:{}, handlers:{},
    setAttribute(name, value) { this.attributes[name] = value; },
    addEventListener(type, handler) { this.handlers[type] = handler; },
    replaceChildren(...children) { this.children = children; },
    append(...children) { this.children.push(...children); },
  };
}

function fakeDocument() {
  const nodes = new Map();
  return {nodes, getElementById(id) { if (!nodes.has(id)) nodes.set(id, element()); return nodes.get(id); },
    createElement: element};
}

function walk(node, found = []) {
  if (!node || typeof node !== "object") return found;
  found.push(node);
  for (const child of node.children || []) walk(child, found);
  return found;
}

const allText = node => walk(node).map(item => item.textContent || "").join(" ");

function board() {
  return {phase:"lobby", clock_size:4, limits:{name:60, detail:240},
    seats:[
      {id:"onur", label:"Öncü", name:"Ysra", taken:true, present:true, ready:true,
        hook:"Sump'taki ustam kayboldu.", secret:"Tacı ben çaldım.", secret_revealed:false, secret_pressure_left:2,
        npc_bond:{npc:"severin_vask", npc_name:"Severin Vask", kind:"borçlu", kind_label:"Ona borçluyum", text:"Defter."},
        clock:{name:"Ustanın izi soğuyor", detail:"Usta Saltholm'de.", filled:4, size:4},
        clock_suggestion:"Ustanın izi soğuyor", can_set_clock:true, missing:[]},
      {id:"guest", label:"Yol arkadaşı", name:"Yol arkadaşı", taken:true, present:true, ready:false,
        hook:"Alacaklı geliyor.", secret:null, npc_bond:null, clock:null,
        clock_suggestion:"Alacaklı geliyor", can_set_clock:true, missing:["secret", "npc_bond", "clock"]},
      {id:"p3", label:"Maceracı 3", name:"Maceracı 3", taken:false, present:false, ready:false,
        hook:null, secret:null, npc_bond:null, clock:null, clock_suggestion:null, can_set_clock:false,
        missing:["hook", "secret", "npc_bond", "clock"]},
    ],
    bonds:[{between:["onur", "guest"], names:["Ysra", "Yol arkadaşı"], question:"S1", answer:"Köprüde."}],
    safety:{lines:["Örümcek yok."]}};
}

const settle = () => new Promise(resolve => setTimeout(resolve, 0));

test("hidden for every seat and fetches nothing", async () => {
  const doc = fakeDocument();
  const calls = [];
  const dm = createDmBoard(async path => { calls.push(path); return board(); }, null, doc);
  assert.equal(dm.render({player:"onur"}), false);
  await settle();
  assert.equal(doc.nodes.get("dm-board").hidden, true);
  assert.deepEqual(calls, []);
});

test("the DM sees every package, a full clock warning and unattributed safety", async () => {
  const doc = fakeDocument();
  const dm = createDmBoard(async () => board(), null, doc);
  assert.equal(dm.render({player:"dm"}), true);
  await settle();
  const seats = doc.nodes.get("dm-board-seats").children;
  assert.equal(seats.length, 3);
  const first = allText(seats[0]);
  assert.match(first, /Tacı ben çaldım/);
  assert.match(first, /Severin Vask · Ona borçluyum/);
  assert.match(first, /Neden \(yalnız sen\): Usta Saltholm'de/);
  assert.match(first, /Clock doldu/);
  assert.match(allText(seats[1]), /eksik: secret, NPC bond, clock/);
  assert.equal(seats[2].className, "dm-seat free");
  assert.match(allText(doc.nodes.get("dm-board-safety")), /Lines: Örümcek yok/);
  assert.match(allText(doc.nodes.get("dm-board-bonds")), /Ysra → Yol arkadaşı: Köprüde/);
});

test("set form starts from the hook suggestion and sends a clock command", async () => {
  const doc = fakeDocument();
  const posts = [];
  const dm = createDmBoard(async (path, body) => { if (body) posts.push([path, body]); return board(); }, null, doc);
  dm.render({player:"dm"});
  await settle();
  const form = walk(doc.nodes.get("dm-board-seats").children[1]).find(node => node.className === "dm-clock-form");
  const [nameLabel, detailLabel] = form.children;
  assert.equal(nameLabel.children[0].value, "Alacaklı geliyor");
  detailLabel.children[0].value = "Severin borcu aldı.";
  form.handlers.submit({preventDefault() {}});
  await settle();
  assert.deepEqual(posts[0], ["/api/dm/clock",
    {seat:"guest", op:"set", name:"Alacaklı geliyor", detail:"Severin borcu aldı."}]);
});

test("a full clock cannot tick and clearing asks first", async () => {
  const doc = fakeDocument();
  const posts = [];
  const dm = createDmBoard(async (path, body) => { if (body) posts.push(body); return board(); }, null, doc);
  dm.render({player:"dm"});
  await settle();
  const buttons = () => walk(doc.nodes.get("dm-board-seats").children[0]).filter(node => node.tag === "button");
  const [tick, back, clear] = buttons();
  assert.equal(tick.disabled, true);
  assert.equal(back.disabled, false);
  await clear.handlers.click();
  assert.deepEqual(posts, []);
  const asking = buttons()[2];
  assert.match(asking.textContent, /Emin misin/);
  await asking.handlers.click();
  assert.deepEqual(posts, [{seat:"onur", op:"clear"}]);
});

test("helpers", () => {
  assert.equal(seatState({taken:false}), "free");
  assert.equal(seatState({taken:true, ready:true}), "ready");
  assert.equal(missingText({taken:true, missing:[]}), "Session 0 tamam");
  assert.equal(secretNote({secret:"x", secret_pressure_left:1}), "baskı hakkı 1/2");
  assert.equal(secretNote({secret:"x", secret_revealed:true}), "masada açıldı");
});
