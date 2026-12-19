/* Lobby panel: draws only what the server's lobby projection gives this seat. */
const {test} = require("node:test");
const assert = require("node:assert/strict");
const {createLobby, seatStatus} = require("../room-lobby.js");

function element() {
  return {
    hidden:false, disabled:false, value:"", textContent:"", className:"", dataset:{}, children:[],
    attributes:{}, handlers:{},
    elements:{secret:{value:""}, lines:{value:""}, veils:{value:""}},
    setAttribute(name, value) { this.attributes[name] = value; },
    addEventListener(type, handler) { this.handlers[type] = handler; },
    replaceChildren(...children) { this.children = children; },
  };
}

function fakeDocument() {
  const nodes = new Map();
  return {
    nodes,
    getElementById(id) { if (!nodes.has(id)) nodes.set(id, element()); return nodes.get(id); },
    createElement: element,
  };
}

function lobbyState(overrides = {}) {
  return {
    player:"guest", local_room:{id:"room-1", seat:"guest"},
    lobby:{phase:"lobby", max:4, min:2, free:1,
      seats:[
        {id:"onur", label:"Öncü", host:true, taken:true, present:true, connected:true, ready:true, you:false},
        {id:"guest", label:"Yol arkadaşı", host:false, taken:true, present:true, connected:true, ready:false, you:true},
        {id:"p3", label:"Maceracı 3", host:false, taken:true, present:true, connected:false, ready:false, you:false},
        {id:"p4", label:"Maceracı 4", host:false, taken:false, present:false, connected:false, ready:false, you:false},
      ],
      mine:{ready:false, secret:"Benim sırrım", lines:"", veils:""}},
    ...overrides,
  };
}

test("seat statuses distinguish free, away, waiting and ready", () => {
  const seats = lobbyState().lobby.seats;
  assert.deepEqual(seats.map(seatStatus), ["ready", "waiting", "away", "free"]);
});

test("a player sees seats, their own notes and no start button", () => {
  const doc = fakeDocument();
  const lobby = createLobby(async () => ({}), null, doc);
  assert.equal(lobby.render(lobbyState()), true);
  assert.equal(doc.nodes.get("lobby-panel").hidden, false);
  assert.equal(doc.nodes.get("lobby-seats").children.length, 4);
  assert.match(doc.nodes.get("lobby-seats").children[1].textContent, /sen/);
  assert.equal(doc.nodes.get("lobby-start").hidden, true);
  assert.equal(doc.nodes.get("lobby-code-row").hidden, true);
  assert.equal(doc.nodes.get("lobby-private").elements.secret.value, "Benim sırrım");
  assert.equal(doc.nodes.get("lobby-ready").textContent, "Hazırım");
});

test("the host sees the room code and why the table cannot open", () => {
  const doc = fakeDocument();
  const lobby = createLobby(async () => ({}), null, doc);
  const state = lobbyState({player:"onur", local_room:{id:"room-1", seat:"onur", room_code:"ABC-DEF"}});
  state.lobby.can_start = false;
  state.lobby.start_blocker = "Hazır olmayan: Yol arkadaşı.";
  lobby.render(state);
  assert.equal(doc.nodes.get("lobby-code").value, "ABC-DEF");
  assert.equal(doc.nodes.get("lobby-start").hidden, false);
  assert.equal(doc.nodes.get("lobby-start").disabled, true);
  assert.equal(doc.nodes.get("lobby-blocker").textContent, "Hazır olmayan: Yol arkadaşı.");
});

test("ready click posts the toggled value and the panel hides once playing", async () => {
  const doc = fakeDocument();
  const calls = [];
  const lobby = createLobby(async (path, body) => { calls.push([path, body]); return {}; }, null, doc);
  lobby.render(lobbyState());
  await doc.nodes.get("lobby-ready").handlers.click();
  assert.deepEqual(calls, [["/api/lobby/ready", {ready:true}]]);
  const playing = lobbyState();
  playing.lobby.phase = "playing";
  assert.equal(lobby.render(playing), false);
  assert.equal(doc.nodes.get("lobby-panel").hidden, true);
});
