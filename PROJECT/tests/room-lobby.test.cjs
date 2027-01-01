/* Lobby panel: draws only what the server's lobby projection gives this seat. */
const {test} = require("node:test");
const assert = require("node:assert/strict");
const {createLobby, gateLines, seatStatus, homework, todo, leaveWarning} = require("../room-lobby.js");

function element() {
  return {
    hidden:false, disabled:false, value:"", textContent:"", className:"", dataset:{}, children:[],
    attributes:{}, handlers:{},
    elements:new Proxy({}, {get(target, name) { if (!(name in target)) target[name] = element(); return target[name]; }}),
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
      mine:{ready:false, lines:"Örümcek yok", veils:"", asked_by:"onur",
        character:{hook:"Borcumu tahsil eden adam Korvath'a geliyor.", secret:"Benim sırrım",
          npc_bond:{npc:"severin_vask", kind:"borçlu", text:"Defterinde annemin adı var."},
          clock:{name:"Alacaklı yaklaşıyor", filled:1, size:4}}},
      session_zero:{first_line:"Dünyayı ayakta tutan şey, kimsenin bilmediği bir bedel.",
        bond_questions:["S1", "S2", "S3", "S4"], npcs:[{id:"severin_vask", name:"Severin Vask", role:"Defter ustası"}],
        npc_bond_kinds:[{id:"borçlu", label:"Ona borçluyum"}], hook_suggestions:{"Adı Silinen":["A", "B", "C"]}},
      bonds:[{between:["onur", "guest"], names:["Öncü", "Yol arkadaşı"], question:"S1", answer:"Köprüde."}]},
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
  const mine = doc.nodes.get("lobby-seats").children[1];
  assert.match(mine.attributes["aria-label"], /sen/);
  assert.deepEqual(mine.children.map(part => part.className), ["avatar guest", "seat-player", "seat-name", "seat-state"]);
  assert.match(mine.children[1].textContent, /sen/);
  assert.equal(doc.nodes.get("lobby-start").hidden, true);
  assert.equal(doc.nodes.get("lobby-code-row").hidden, true);
  // LB36: hook, secret and bond live in the wizard; the lobby only lists what is missing.
  assert.equal(doc.nodes.get("lobby-character"), undefined);
  assert.equal(doc.nodes.get("lobby-private").elements.lines.value, "Örümcek yok");
  assert.equal(doc.nodes.get("lobby-first-line").textContent, "Dünyayı ayakta tutan şey, kimsenin bilmediği bir bedel.");
  const [dial, clockLabel] = doc.nodes.get("lobby-clock").children;
  assert.equal(clockLabel.textContent, "Kişisel clock: Alacaklı yaklaşıyor · 1/4");
  assert.deepEqual(dial.children.map(slice => slice.className), ["slice s0 filled", "slice s1", "slice s2", "slice s3"]);
  assert.equal(doc.nodes.get("lobby-bond").elements.asker.value, "onur");
  assert.match(doc.nodes.get("lobby-bond-hint").textContent, /Karakterin ile Öncü önceden tanışıyor/);
  assert.equal(doc.nodes.get("lobby-bonds").children.length, 1);
});

test("the host sees the room code and why the table cannot open", () => {
  const doc = fakeDocument();
  const lobby = createLobby(async () => ({}), null, doc);
  const state = lobbyState({player:"onur", local_room:{id:"room-1", seat:"onur", room_code:"ABC-DEF"}});
  state.lobby.can_start = false;
  state.lobby.start_blocker = "Beklenen: Yol arkadaşı.";
  lobby.render(state);
  assert.equal(doc.nodes.get("lobby-code").value, "ABC-DEF");
  assert.equal(doc.nodes.get("lobby-start").hidden, false);
  assert.equal(doc.nodes.get("lobby-start").disabled, true);
  assert.equal(doc.nodes.get("lobby-blocker").textContent, "Herkes Hazırım deyince oyunu başlatabilirsin.");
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

test("homework tells the table only whether hook and secret exist", () => {
  assert.equal(homework({taken:true, has_hook:false, has_secret:true}), "henüz yazılmadı: hook");
  assert.equal(homework({taken:true, has_sheet:false, has_hook:false, has_secret:true}), "henüz yazılmadı: karakter, hook");
  assert.equal(homework({taken:true, has_hook:true, has_secret:true}), "Karakteri tamam");
  assert.equal(homework({taken:false}), "");
});

test("the lobby lists what the seat still owes, each with a way into the wizard", () => {
  assert.deepEqual(todo({taken:false}, null), []);
  const items = todo({taken:true, has_sheet:false, has_hook:false, has_secret:true}, {character:{story:""}});
  assert.deepEqual(items.map(item => item.step), ["hikaye", "kimlik", "bag"]);
  assert.equal(items[0].soft, true);
  assert.deepEqual(todo({taken:true, has_sheet:true, has_hook:true, has_secret:true}, {character:{story:"Uzun hikâye"}}), []);
  const doc = fakeDocument();
  const lobby = createLobby(async () => ({}), null, doc);
  const state = lobbyState();
  state.lobby.seats[1].has_hook = true;
  lobby.render(state);
  assert.deepEqual(doc.nodes.get("lobby-todo").children.map(row => row.children[0].children.map(part => part.textContent)),
    [["Hikâyen", "DM seni buradan tanır, öneriler de buradan çıkar."],
      ["Secret", "Arkadaşlarından sakladığın bir gerçek. Yalnız sen ve DM görür."]]);
});

test("bond form posts asker, question number and answer", async () => {
  const doc = fakeDocument();
  const calls = [];
  const lobby = createLobby(async (path, body) => { calls.push([path, body]); return {}; }, null, doc);
  lobby.render(lobbyState());
  const form = doc.nodes.get("lobby-bond");
  form.elements.question.value = "2";
  form.elements.answer.value = "Severin'e.";
  await form.handlers.submit({preventDefault() {}, target:form});
  assert.deepEqual(calls, [["/api/lobby/bond", {asker:"onur", question:2, answer:"Severin'e."}]]);
  assert.equal(form.elements.answer.value, "");
});

test("leaving takes two clicks and says what will be deleted", async () => {
  const doc = fakeDocument();
  const calls = [];
  let left = 0;
  const lobby = createLobby(async (path, body) => { calls.push([path, body]); return {}; }, null, doc,
    {onLeft: () => { left += 1; }});
  lobby.render(lobbyState());
  doc.nodes.get("lobby-leave").handlers.click();
  assert.equal(calls.length, 0);
  assert.equal(doc.nodes.get("lobby-leave-confirm").hidden, false);
  assert.match(doc.nodes.get("lobby-leave-text").textContent, /karakter kâğıdın, hook, secret.*silinir/);
  doc.nodes.get("lobby-leave-no").handlers.click();
  assert.equal(doc.nodes.get("lobby-leave-confirm").hidden, true);
  assert.equal(calls.length, 0);
  doc.nodes.get("lobby-leave").handlers.click();
  await doc.nodes.get("lobby-leave-yes").handlers.click();
  assert.deepEqual(calls, [["/api/leave", {}]]);
  assert.equal(left, 1);
});

test("the Karakter panel leave uses the same two-step flow during play", async () => {
  const doc = fakeDocument();
  const calls = [];
  let left = 0;
  const lobby = createLobby(async (path, body) => { calls.push([path, body]); return {}; }, null, doc,
    {onLeft: () => { left += 1; }});
  const playing = lobbyState();
  playing.lobby.phase = "playing";
  lobby.render(playing);
  doc.nodes.get("party-leave").handlers.click();
  assert.equal(calls.length, 0);
  assert.equal(doc.nodes.get("party-leave").hidden, true);
  assert.match(doc.nodes.get("party-leave-text").textContent, /Karakter kâğıdı hikâyede kalır/);
  await doc.nodes.get("party-leave-yes").handlers.click();
  assert.deepEqual(calls, [["/api/leave", {}]]);
  assert.equal(left, 1);
  assert.equal(doc.nodes.get("party-leave").hidden, false);
});

test("leave warning differs for the host and after play began", () => {
  assert.match(leaveWarning({phase:"lobby"}, "onur"), /Öncü koltuğu/);
  assert.match(leaveWarning({phase:"playing"}, "guest"), /Karakter kâğıdı hikâyede kalır/);
});

test("the lobby names step 1 by the seat's sheet", () => {
  const doc = fakeDocument();
  const lobby = createLobby(async () => ({}), null, doc);
  const state = lobbyState({scenes:[{id:"alley", rules:{creator:{species:{}}}}]});
  lobby.render(state);
  assert.match(doc.nodes.get("lobby-sheet-summary").textContent, /Oynayacağın kişiyi burada kurarsın/);
  state.lobby.seats[1].has_sheet = true;
  state.lobby.seats[1].name = "Ysra";
  lobby.render(state);
  assert.match(doc.nodes.get("lobby-sheet-summary").textContent, /Ysra kayıtlı/);
  assert.equal(doc.nodes.get("open-creator").textContent, "Karakterini düzenle");
});

test("during play the seat's clock moves to the Karakter panel", () => {
  const doc = fakeDocument();
  const lobby = createLobby(async () => ({}), null, doc);
  const state = lobbyState();
  state.lobby.phase = "playing";
  assert.equal(lobby.render(state), false);
  const node = doc.nodes.get("play-clock");
  assert.equal(node.hidden, false);
  assert.equal(node.children[1].textContent, "Kişisel clock: Alacaklı yaklaşıyor · 1/4");
  lobby.render({...state, player:"dm"});
  assert.equal(node.hidden, true);
});

test("between sessions the seat picks one activity and sees only the outcome", async () => {
  const doc = fakeDocument();
  const posts = [];
  const lobby = createLobby(async (path, body) => { posts.push([path, body]); return {}; }, null, doc);
  const state = lobbyState();
  state.lobby.phase = "playing";
  state.lobby.mine.downtime = {open:true, choice:null, options:{
    activities:[{id:"pursue_hook", label:"Hook"}, {id:"work", label:"Çalış"}, {id:"bond", label:"Bağ kur"}],
    npcs:[{id:"orrin_pike", name:"Orrin Pike"}]}};
  lobby.render(state);
  assert.equal(doc.nodes.get("play-downtime").hidden, false);
  assert.equal(doc.nodes.get("play-downtime-activity").children.length, 3);
  doc.nodes.get("play-downtime-activity").value = "bond";
  doc.nodes.get("play-downtime-activity").handlers.change({target:{value:"bond"}});
  assert.equal(doc.nodes.get("play-downtime-npc-row").hidden, false);
  doc.nodes.get("play-downtime-npc").value = "orrin_pike";
  await doc.nodes.get("play-downtime-go").handlers.click();
  assert.deepEqual(posts, [["/api/downtime", {activity:"bond", npc:"orrin_pike"}]]);
  state.lobby.mine.downtime = {open:true, choice:{activity:"bond", success:false, detail:"Orrin Pike ile görüşemedin; kapısı bu kez kapalıydı."}};
  lobby.render(state);
  assert.equal(doc.nodes.get("play-downtime-form").hidden, true);
  assert.match(doc.nodes.get("play-downtime-result").textContent, /görüşemedin/);
  assert.doesNotMatch(doc.nodes.get("play-downtime-result").textContent, /\d/);
});

test("karakter sihirbazı klavye yığınını bond/hook alanında reddeder", () => {
  const src = require("node:fs").readFileSync(require("node:path").join(__dirname, "../room-creator.js"), "utf8");
  const body = src.match(/const VOWELS[\s\S]*?\r?\n {2}}\r?\n/)[0];
  const plausible = new Function(body + "; return plausible;")();
  for (const bad of ["asdfghjkl qwertyu zxcv", "jjjjj kkkk lll", "hhhh hhhh hhhh", "xcvbn mnbvc"]) {
    assert.equal(plausible(bad, 3), false, bad);
  }
  assert.equal(plausible("Borcumu ödemek için geldim", 3), true);
  assert.equal(plausible("Ablam Mirela, Sump'ta demirci", 1), true);
  assert.equal(plausible("Hayatımı kurtardı", 1), true);
});

test("Magic Initiate büyü yeteneği oyuncu seçimidir: yalnızca büyücü class'ın kendi yeteneği önerilir", () => {
  const {miAbilityTag} = require("../room-creator.js");
  assert.equal(miAbilityTag("bard", "cha"), "Class'ının büyü yeteneği");
  assert.equal(miAbilityTag("cleric", "wis"), "Class'ının büyü yeteneği");
  assert.equal(miAbilityTag("wizard", "int"), "Class'ının büyü yeteneği");
  assert.equal(miAbilityTag("cleric", "cha"), "");
  // Büyücü olmayan class: hiçbir yetenek önerilmez (CHA da değil).
  for (const key of ["int", "wis", "cha"]) assert.equal(miAbilityTag("fighter", key), "");
  assert.equal(miAbilityTag("barbarian", "cha"), "");
});

test("sihirbaz arayüzünde halk için 'species' kelimesi kalmaz, Magic Initiate kartı class'tan değil seçimden gelir", () => {
  const fs = require("node:fs");
  const path = require("node:path");
  const html = fs.readFileSync(path.join(__dirname, "../room.html"), "utf8");
  const creator = html.slice(html.indexOf('id="creator"'), html.indexOf('data-step="ozet"'));
  assert.doesNotMatch(creator.replace(/name="species[^"]*"|id="species[^"]*"|for="species[^"]*"|data-[a-z-]+="[^"]*"/g, ""), /[Ss]pecies/);
  assert.match(creator, /id="score-strip"/);
  const room = fs.readFileSync(path.join(__dirname, "../room.js"), "utf8");
  assert.doesNotMatch(room, /"Spellcasting ability"/);
});

test("tek kişilik lobide arkadaş koltuğu ve oda kodu görünmez", () => {
  const doc = fakeDocument();
  const lobby = createLobby(async () => {}, null, doc);
  const local_room = {id:"room-1", seat:"onur", room_code:"ABC-DEF"};
  lobby.render(lobbyState({player:"onur", local_room, solo:true}));
  const taken = lobbyState({player:"onur"}).lobby.seats.filter(seat => seat.taken).length;
  assert.equal(doc.nodes.get("lobby-seats").children.length, taken);
  assert.equal(doc.nodes.get("lobby-code-row").hidden, true);
  assert.equal(doc.nodes.get("lobby-title").textContent, "Yol seni bekliyor");
});

test("tek kişilik oyunda şamdanlı oda yoktur; Oyunu başlat hazır verip masayı açar", async () => {
  const doc = fakeDocument();
  const classes = {}, calls = [];
  doc.body = {dataset:{}, classList:{toggle(name, on) { classes[name] = on; }}};
  const lobby = createLobby(async (path, body) => { calls.push([path, body]); return {}; }, null, doc);
  const state = lobbyState({player:"onur", solo:true, local_room:{id:"room-1", seat:"onur"},
    opening:{where:"Korvath yolundasın.", aim:"Amacınız Korvath'a varmak."}});
  state.lobby.seats.forEach(seat => { seat.you = seat.id === "onur"; seat.taken = seat.you; });
  Object.assign(state.lobby, {can_start:false, start_blocker:"Beklenen: Öncü."});
  state.lobby.mine.ready = true;
  lobby.render(state);
  assert.equal(classes["at-gate"], false);
  assert.equal(doc.nodes.get("lobby-ready").hidden, true);
  assert.equal(doc.nodes.get("lobby-start").disabled, false);
  doc.nodes.get("lobby-map").querySelector = () => ({value:"found"});
  await doc.nodes.get("lobby-start").handlers.click();
  assert.deepEqual(calls, [["/api/lobby/ready", {ready:true}], ["/api/lobby/start", {map:"found"}]]);
});

test("başlangıç yeri ve amaç karakter kurulunca görünür", () => {
  const doc = fakeDocument();
  const lobby = createLobby(async () => ({}), null, doc);
  const state = lobbyState({opening:{where:"Korvath yolundasınız.", aim:"Amacınız Korvath'a varmak."}});
  state.lobby.seats[1].has_sheet = false;
  lobby.render(state);
  assert.equal(doc.nodes.get("lobby-aim").hidden, true);
  assert.equal(doc.nodes.get("lobby-title").textContent, "Önce hikâyeni yaz");
  state.lobby.seats[1].has_sheet = true;
  lobby.render(state);
  assert.equal(doc.nodes.get("lobby-aim").hidden, false);
  assert.match(doc.nodes.get("lobby-aim-why").textContent, /^Amacınız.*Senin nedenin: Borcumu.*DM anlatır\.$/);
});

test("lobi tek kişide tekil, ikinci oyuncu girince çoğul konuşur", () => {
  const doc = fakeDocument();
  const lobby = createLobby(async () => ({}), null, doc);
  const many = {where:"Korvath yolundasınız.", aim:"Amacınız Korvath'a varmak."};
  const one = {where:"Korvath yolundasın.", aim:"Amacın Korvath'a varmak."};
  const shown = (solo, opening) => {
    lobby.render(lobbyState({solo, opening}));
    return [doc.nodes.get("lobby-aim-where").textContent, doc.nodes.get("lobby-aim-why").textContent.split(" ")[0]];
  };
  assert.deepEqual(shown(true, {...many, solo:one}), [one.where, "Amacın"]);
  assert.deepEqual(shown(false, {...many, solo:one}), [many.where, "Amacınız"]);
  assert.deepEqual(shown(true, {...many, solo:one}), [one.where, "Amacın"]);
  assert.deepEqual(shown(true, many), [many.where, "Amacınız"]);
});

test("hikâyeye uyan class ve background işaretlenir", () => {
  const {storyFits} = require("../room-creator.js");
  const smuggler = storyFits("Marhaal'da kaçakçılık yapıyorum, kardeşimi kurtarmak için.");
  assert.ok(smuggler.classes.has("rogue") && smuggler.backgrounds.has("criminal") && smuggler.homelands.has("mirzahar"));
  assert.equal(smuggler.classes.has("ranger"), false);   // "kurtarmak" içinde kurt yoktur
  assert.equal(storyFits("").classes.size, 0);
});

test("hikâyede adı geçen kişi bond adımına taşınır", () => {
  const {belovedOf} = require("../room-creator.js");
  assert.equal(belovedOf("Kardeşim Lenos. Onu benden iyi bilen birisi olamaz"), "Kardeşim Lenos");
  assert.equal(belovedOf("Kız kardeşim Mira, benden iyi kürek çeker"), "Kız kardeşim Mira");
  for (const text of ["", null, "Kimseyi görünce yüzüm gülmez artık benim"]) assert.equal(belovedOf(text), "");
});

test("hazır veren şamdanlı odada bekler, ötekiler hazırlanmayı sürdürür", async () => {
  const doc = fakeDocument();
  const classes = {}, calls = [];
  doc.body = {dataset:{}, classList:{toggle(name, on) { classes[name] = on; }}};
  const lobby = createLobby(async (path, body) => { calls.push([path, body]); return {}; }, null, doc);
  const state = lobbyState();
  lobby.render(state);
  assert.equal(classes["at-gate"], false);   // Öncü hazır ama bu oyuncu hâlâ hazırlanıyor
  assert.equal(doc.body.dataset.lit, "3");
  state.lobby.mine.ready = state.lobby.seats[1].ready = true;
  lobby.render(state);
  assert.equal(classes["at-gate"], true);
  assert.deepEqual(doc.nodes.get("lobby-gate-seats").children.map(row => row.children.map(part => part.textContent)),
    [["Öncü", "hazır"], ["Yol arkadaşı (sen)", "hazır"], ["Maceracı 3", "bağlantısı koptu"], ["Boş koltuk", "arkadaşını bekliyor"]]);
  await doc.nodes.get("lobby-gate-back").handlers.click();
  assert.deepEqual(calls, [["/api/lobby/ready", {ready:false}]]);
  // Masa açılınca bekleme odası kalmaz.
  state.lobby.phase = "playing";
  lobby.render(state);
  assert.equal(classes["at-gate"], false);
});

test("bond turu karakter kurulmadan sorulmaz; tek arkadaş varken kiminle olduğu seçtirilmez", () => {
  const doc = fakeDocument();
  const lobby = createLobby(async () => ({}), null, doc);
  const state = lobbyState();
  state.lobby.seats[1].has_sheet = false;
  state.lobby.bonds = [];
  lobby.render(state);
  assert.equal(doc.nodes.get("lobby-bond-round").hidden, true);
  state.lobby.seats[1].has_sheet = true;
  state.lobby.seats[2].taken = false;
  lobby.render(state);
  assert.equal(doc.nodes.get("lobby-bond-round").hidden, false);
  assert.equal(doc.nodes.get("lobby-bond-asker").hidden, true);
});

test("boş koltuk bekleme odasında arkadaşını bekler", () => {
  assert.deepEqual(gateLines([{taken:true, label:"Öncü", you:true, ready:true}, {taken:false, label:"Boş"}]),
    [{name:"Öncü (sen)", state:"hazır", ready:true}, {name:"Boş koltuk", state:"arkadaşını bekliyor", ready:false}]);
});
