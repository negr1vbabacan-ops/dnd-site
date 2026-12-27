/* Four seats in the V9 HUD: the party strip and the room-code panel are the only
   two places the extra seats show up, and both read their data from the server. */
const {test} = require("node:test");
const assert = require("node:assert/strict");
const {runInNewContext} = require("node:vm");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const source = readFileSync(join(__dirname,"../room.js"),"utf8");
const flush = () => new Promise(setImmediate);

function fourSeatState(overrides = {}) {
  const seats = [
    {id:"onur", label:"Öncü", art:"onur", present:true, you:true},
    {id:"guest", label:"Yol arkadaşı", art:"guest", present:true, you:false},
    {id:"p3", label:"Maceracı 3", art:"mira", present:false, you:false},
    {id:"p4", label:"Maceracı 4", art:"thorne", present:false, you:false},
  ];
  const party = seats.map((seat, index) => ({
    id:seat.id, name:seat.label, hp:[12,10,11,9][index], max_hp:[12,10,11,9][index],
    dead:false, stable:false, prone:false, dodge:false, art:seat.art, present:seat.present,
  }));
  return {
    player:"onur", ai_dm:true,
    local_room:{id:"room-1", seat:"onur", host_code:"host-code", guest_code:"guest-code",
      seat_codes:{onur:"host-code", guest:"guest-code", p3:"third-code", p4:"fourth-code"}},
    seats: seats.map(({you, ...seat}) => seat),
    capacity:{seats:4, max:4, joined:2},
    local_moves:[],
    scenes:[{id:"alley", title:"Karanlık geçit", events:[], messages:[], voice_floor:null,
      rules:{party, turn:"onur", combat:false, round:null, sheet:null, creator:null,
        dead:false, stable:false, prone:false, own_hp:12, spells:[], enemy_distance:null}}],
    ...overrides,
  };
}

function element() {
  const toggles = [];
  const node = {
    dataset:{}, selectedOptions:[], children:[], value:"", textContent:"", className:"", hidden:false,
    classList:{
      toggle(name, force) { toggles.push({name, force:Boolean(force)}); },
      values: toggles,
      getAll() { return toggles.filter(item => item.force).map(item => item.name); },
    },
    append(...children) { this.children.push(...children); },
    setAttribute() {}, addEventListener() {}, querySelector:element, querySelectorAll:()=>[],
    replaceChildren(...children) { this.children = children; },
  };
  return node;
}

async function room(state) {
  const elements = new Map();
  const document = {
    addEventListener(){},
    getElementById(id) {
      if (!elements.has(id)) elements.set(id,{...element(), elements:{action:element(), target:element(), spell:element()}});
      return elements.get(id);
    },
    querySelectorAll:()=>[], createElement:element,
  };
  const context = {
    window:{addEventListener(){}}, document,
    location:{search:"?play=1",protocol:"https:",host:"localhost"},
    sessionStorage:{getItem:()=>null, setItem(){}}, URLSearchParams, AbortController,
    setTimeout(){return 0;}, clearTimeout(){},
    crypto:require("node:crypto"),
    roomMic:{setRoom(){},alternativesFor(){return [];},clearDraft(){}},
    roomVoice:{block:lines=>(lines||[]).filter(line=>line.author==="dm").slice(-1),interrupt(){},setRoom(){},readMessages(){},setWsConnected(){},onFloor(){}},
    WebSocket:class { constructor(){} addEventListener(){} close(){} },
    async fetch() {
      return {ok:true, json:async()=>state};
    },
  };
  runInNewContext(source, context);
  await flush();
  await flush();
  return {elements};
}

test("a four-seat table draws four seat cards in the V9 strip", async () => {
  const {elements} = await room(fourSeatState());
  const strip = elements.get("party");
  assert.equal(strip.dataset.seats, "4");
  assert.equal(strip.children.length, 4);
  assert.deepEqual(strip.children.map(card => card.dataset.player), ["onur","guest","p3","p4"]);
  // The two seats nobody took are drawn as waiting, never as players.
  assert.ok(strip.children[2].classList.getAll().includes("waiting"));
  assert.ok(strip.children[3].classList.getAll().includes("waiting"));
  assert.ok(!strip.children[0].classList.getAll().includes("waiting"));
});

test("a waiting seat says so and keeps its own portrait", async () => {
  const {elements} = await room(fourSeatState());
  const [third, fourth] = elements.get("party").children.slice(2);
  const condition = third.children[1].children[1];
  assert.equal(condition.textContent, "Bekleniyor");
  assert.equal(third.children[0].className, "avatar mira");
  assert.equal(fourth.children[0].className, "avatar thorne");
});

function stalledState(stalled) {
  const state = fourSeatState();
  Object.assign(state.scenes[0].rules, {turn:"guest", combat:true, round:2, stalled});
  return state;
}

test("the host may skip a dropped player's turn once the server's wait is over", async () => {
  const waiting = await room(stalledState({player:"guest", round:2, wait:24, can_skip:true}));
  assert.equal(waiting.elements.get("turn-stalled").hidden, false);
  assert.equal(waiting.elements.get("turn-stalled-text").textContent, "Yol arkadaşı bağlı değil, savaş onun sırasını bekliyor.");
  assert.equal(waiting.elements.get("turn-skip").disabled, true);
  assert.equal(waiting.elements.get("turn-skip").textContent, "Sırayı geç (24 sn)");
  const ready = await room(stalledState({player:"guest", round:2, wait:0, can_skip:true}));
  assert.equal(ready.elements.get("turn-skip").hidden, false);
  assert.equal(ready.elements.get("turn-skip").disabled, false);
});

test("other players see the reason but no skip button; a live turn shows neither", async () => {
  const friend = await room(stalledState({player:"guest", round:2, wait:0, can_skip:false}));
  assert.equal(friend.elements.get("turn-stalled").hidden, false);
  assert.equal(friend.elements.get("turn-skip").hidden, true);
  const live = await room(stalledState(null));
  assert.equal(live.elements.get("turn-stalled").hidden, true);
});

test("the host sees one code per extra seat", async () => {
  const {elements} = await room(fourSeatState());
  assert.equal(elements.get("third-code").value, "third-code");
  assert.equal(elements.get("fourth-code").value, "fourth-code");
  assert.equal(elements.get("third-code-label").hidden, false);
  assert.equal(elements.get("fourth-code-label").hidden, false);
  assert.equal(elements.get("seat-count-note").textContent, "Masa 4 koltuklu; her oyuncu kendi koduyla katılır.");
});

test("a two-seat table shows no third or fourth code", async () => {
  const state = fourSeatState();
  const twoSeats = {
    ...state,
    seats: state.seats.slice(0, 2),
    capacity: {seats:2, max:4, joined:2},
    local_room: {...state.local_room, seat_codes:{onur:"host-code", guest:"guest-code"}},
    scenes: [{...state.scenes[0], rules:{...state.scenes[0].rules, party: state.scenes[0].rules.party.slice(0, 2)}}],
  };
  const {elements} = await room(twoSeats);
  assert.equal(elements.get("party").children.length, 2);
  assert.equal(elements.get("party").dataset.seats, "2");
  assert.equal(elements.get("third-code-label").hidden, true);
  assert.equal(elements.get("fourth-code-label").hidden, true);
  assert.equal(elements.get("seat-count-note").textContent, "Masa 2 koltuklu; her oyuncu kendi koduyla katılır.");
});
