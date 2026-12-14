const byId = id => document.getElementById(id);
const joining = byId("joining");
const table = byId("table");
const attackButton = byId("attack");
const status = byId("status");
let state = null;
let sceneId = null;
let busy = false;
let connected = false;
let revision = 0;
let cueScene = null;
let latestCue = null;
let failedUtterance = null;
const replies = new Map();

async function request(path, body) {
  const response = await fetch(path, body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) {
    throw Object.assign(new Error(data.detail || "İşlem tamamlanamadı."), { status: response.status });
  }
  return data;
}

function currentScene() {
  return state?.scenes.find(scene => scene.id === sceneId);
}

function pendingKey(scene) {
  return "vaelthar:pending:" + (state.local_room?.id ?? "fixed") + ":" + state.player + ":" + scene.id;
}

function characterCondition(member) {
  if (member.dead) return "Ölü";
  if (member.stable) return "Dengelenmiş";
  if (member.hp === 0) return "Bilinçsiz";
  if (member.prone) return "Yerde";
  if (member.dodge) return "Savunmada";
  return "Ayakta";
}

function renderStats(id, rows) {
  byId(id).replaceChildren(...rows.flatMap(([label, value]) => {
    const term = document.createElement("dt");
    const detail = document.createElement("dd");
    term.textContent = label;
    detail.textContent = value;
    return [term, detail];
  }));
}

const abilityLabels = { str: "Güç", dex: "Çeviklik", con: "Dayanıklılık", int: "Zekâ", wis: "Bilgelik", cha: "Karizma" };
const characterForm = byId("character-create");
const characterResult = new URLSearchParams(location.search);
const openGame = characterResult.has("play") || characterResult.has("character");
let offerCharacter = characterResult.has("setup");
let characterOptions;

function selectOptions(select, options) {
  const previous = select.value;
  select.replaceChildren(...Object.entries(options).map(([key, label]) => new Option(label, key)));
  if (Object.hasOwn(options, previous)) select.value = previous;
}

function updatePointBudget() {
  const fields = characterForm.elements;
  const points = Object.keys(abilityLabels).reduce((sum, key) =>
    sum + characterOptions.costs[fields[key].valueAsNumber - 8], 0);
  byId("point-budget").textContent = Number.isFinite(points) ? points + " / 27" : "8–15";
  byId("save-character").disabled = !Number.isFinite(points) || points > 27;
}

function updateCharacterChoices() {
  const fields = characterForm.elements;
  selectOptions(fields.equipment, Object.fromEntries(Object.entries(characterOptions.equipment)
    .filter(([, [archetype]]) => archetype === fields.archetype.value)
    .map(([key, [, label]]) => [key, label])));
  const choices = characterOptions.backgrounds[fields.background.value][1];
  selectOptions(fields.boost, Object.fromEntries(choices.map(key => [key, abilityLabels[key]])));
  selectOptions(fields.minor, Object.fromEntries(choices.filter(key => key !== fields.boost.value)
    .map(key => [key, abilityLabels[key]])));
}

characterForm.addEventListener("input", event => {
  if (event.target.type === "number") updatePointBudget();
});
characterForm.addEventListener("change", event => {
  if (["archetype", "background", "boost"].includes(event.target.name)) updateCharacterChoices();
});

function renderCharacterCreator(options) {
  characterForm.hidden = !options;
  byId("play-preset").hidden = !options || !state.local_room;
  if (options && !characterOptions) {
    characterOptions = options;
    selectOptions(characterForm.elements.species, options.species);
    selectOptions(characterForm.elements.archetype, options.classes);
    selectOptions(characterForm.elements.background, Object.fromEntries(
      Object.entries(options.backgrounds).map(([key, [label]]) => [key, label])));
    updateCharacterChoices();
    updatePointBudget();
  }
  characterOptions = options;
  const result = characterResult.get("character");
  if (result) {
    byId("character-feedback").textContent = result === "saved" ? "Karakter kaydedildi."
      : characterResult.get("reason") || "Karakter kaydedilemedi.";
    byId("party-panel").open = true;
    if (result === "saved") byId("character-sheet").open = true;
    characterResult.delete("character");
    characterResult.delete("reason");
    history.replaceState(null, "", location.pathname);
  } else if (options && state.local_room && offerCharacter) {
    byId("party-panel").open = true;
  }
  offerCharacter = false;
  if (options && !byId("character-feedback").textContent) {
    byId("character-feedback").textContent = "Hazır karakterle oynayabilir veya kendi karakterini oluşturabilirsin.";
  }
}

function renderParty(rules) {
  const list = byId("party");
  byId("party-panel").hidden = !rules;
  list.hidden = !rules;
  const snapshot = JSON.stringify([state.player, rules?.turn, rules?.party, rules?.sheet, rules?.creator]);
  if (list.dataset.snapshot === snapshot) return;
  list.dataset.snapshot = snapshot;
  list.replaceChildren(...(rules?.party || []).map(member => {
    const card = document.createElement("article");
    card.className = "party-member";
    card.dataset.player = member.id;
    card.classList.toggle("active-turn", rules.turn === member.id);
    const avatar = document.createElement("span");
    avatar.className = "avatar " + member.id;
    avatar.setAttribute("aria-hidden", "true");
    const info = document.createElement("div");
    const name = document.createElement("strong");
    name.textContent = member.name + (member.id === state.player ? " · Sen" : "");
    const condition = document.createElement("small");
    condition.textContent = [rules.turn === member.id ? "Sırası" : "", characterCondition(member)].filter(Boolean).join(" · ");
    const health = document.createElement("progress");
    health.max = member.max_hp;
    health.value = member.hp;
    health.setAttribute("aria-label", member.name + " canı");
    const count = document.createElement("small");
    count.textContent = member.hp + "/" + member.max_hp + " CAN";
    info.append(name, condition, health, count);
    card.append(avatar, info);
    return card;
  }));
  const sheet = rules?.sheet;
  byId("character-sheet").hidden = !sheet;
  byId("inventory").hidden = !sheet;
  renderCharacterCreator(rules?.creator);
  if (!sheet) return;
  const abilities = Object.values(abilityLabels);
  renderStats("character-stats", [
    ...(sheet.name ? [["İsim", sheet.name], ["Tür", sheet.species], ["Sınıf", sheet.archetype],
      ["Geçmiş", sheet.background]] : []),
    ["Can", sheet.hp + "/" + sheet.max_hp], ["Zırh sınıfı", sheet.armor],
    ...abilities.map((name, index) => {
      const modifier = sheet.modifiers[index];
      const signed = modifier >= 0 ? "+" + modifier : modifier;
      return [name, sheet.scores ? sheet.scores[index] + " (" + signed + ")" : signed];
    }),
  ]);
  const [sides, fixed] = sheet.weapon;
  renderStats("inventory-items", [
    ...(sheet.equipment ? [["Başlangıç donanımı", sheet.equipment]] : []),
    ["Silah hasarı", (sheet.weapon_dice || 1) + "d" + sides
      + (fixed > 0 ? " + " + fixed : fixed < 0 ? " − " + Math.abs(fixed) : "")],
    ["İyileştirme iksiri", sheet.potions], ["Büyü yuvası", sheet.slots],
  ]);
}

function renderSpeaker() {
  const scene = currentScene();
  const lastMessage = scene?.messages?.at(-1);
  const narration = scene?.narration_speakers?.join(", ") || "DM";
  const speaker = lastMessage?.author === "dm" ? narration : lastMessage?.speaker;
  const audio = byId("narration-player");
  const badge = byId("speaker-status");
  const playing = Boolean(audio.currentSrc && !audio.paused && !audio.ended && audio.readyState >= 2);
  badge.textContent = playing ? "Ses çalıyor · " + narration : speaker ? "Son söz · " + speaker : "";
  badge.classList.toggle("speaking", playing);
  for (const card of byId("party").children) {
    card.classList.toggle("last-speaker", !playing && lastMessage?.author === card.dataset.player);
  }
}

for (const event of ["playing", "pause", "ended", "emptied"]) {
  byId("narration-player").addEventListener(event, renderSpeaker);
}

const controlPanels = document.querySelectorAll(".controls details:has(> .panel-content)");
for (const panel of controlPanels) {
  panel.addEventListener("toggle", () => {
    if (panel.open) {
      for (const other of controlPanels) {
        if (other !== panel) other.open = false;
      }
    }
  });
}
byId("table").addEventListener("keydown", event => {
  if (event.key !== "Escape") return;
  const panel = [...controlPanels].find(item => item.open);
  if (panel) {
    panel.open = false;
    panel.querySelector("summary").focus();
  }
});

byId("play-preset").addEventListener("click", () => {
  byId("party-panel").open = false;
  byId("mic-start").focus();
});
byId("room-codes").addEventListener("click", async event => {
  const target = event.target.dataset.copy;
  if (!target) return;
  const field = byId(target);
  try {
    await navigator.clipboard.writeText(field.value);
    byId("copy-feedback").textContent = "Kod kopyalandı.";
  } catch {
    field.select();
    byId("copy-feedback").textContent = "Kodu seçtim. Kopyalamak için Ctrl+C kullan.";
  }
});
if (characterResult.get("menu") === "invalid") {
  byId("menu-feedback").textContent = "Oda veya dönüş kodu geçersiz.";
}

function renderLocalTable(scene) {
  const room = state.local_room;
  byId("main-menu").hidden = !room;
  byId("room-codes").hidden = !room?.host_code;
  if (room?.host_code) {
    byId("friend-code").value = room.guest_code;
    byId("resume-code").value = room.host_code;
  }
  const moves = byId("ready-moves");
  moves.hidden = !state.local_moves || scene.id !== "alley" || !scene.adventure
    || scene.adventure.closed || Boolean(scene.rules?.combat);
  const list = byId("local-move-list");
  if (state.local_moves && !list.childElementCount) {
    list.replaceChildren(...state.local_moves.map(text => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = text;
      button.addEventListener("click", () => {
        moves.open = false;
        sendTableTurn(text, { local: true });
      });
      return button;
    }));
  }
  for (const button of list.children) button.disabled = !connected || busy || roomMic.recording;
}

function render() {
  const showingMenu = !state || (!openGame && Boolean(state.local_room));
  joining.hidden = !showingMenu;
  table.hidden = showingMenu;
  byId("continue-adventure").hidden = !state?.local_room;
  if (showingMenu) {
    roomMic.setRoom(null, false);
    roomVoice.setRoom(null, false);
    byId("scene-tabs").replaceChildren();
    byId("events").replaceChildren();
    replies.clear();
    failedUtterance = null;
    byId("utterance-text").value = "";
    return;
  }
  if (!currentScene()) sceneId = state.scenes[0]?.id;
  const scene = currentScene();
  if (!scene) {
    roomMic.setRoom(null, false);
    roomVoice.setRoom(null, false);
    table.hidden = true;
    status.textContent = "Bu oturumda sana açık bir sahne yok.";
    return;
  }

  roomMic.setRoom(state.player + "/" + scene.id, connected && !busy);
  roomVoice.setRoom(state.player + "/" + scene.id, connected);
  byId("load-dialogue").hidden = !scene.has_dialogue;
  byId("load-dialogue").disabled = busy || !connected || roomMic.recording;
  const tabs = byId("scene-tabs");
  const sceneList = state.scenes.map(item => item.id).join(",");
  if (tabs.dataset.sceneList !== sceneList || tabs.childElementCount === 0) {
    tabs.dataset.sceneList = sceneList;
    tabs.replaceChildren(...state.scenes.map(item => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = item.id === "alley" ? "Ortak masa" : "Özel sahne · Yalnız sen";
      button.dataset.scene = item.id;
      button.addEventListener("click", () => { sceneId = item.id; render(); });
      return button;
    }));
  }
  for (const button of tabs.children) {
    button.setAttribute("aria-pressed", String(button.dataset.scene === sceneId));
    button.disabled = busy;
  }

  byId("role").textContent = state.label;
  byId("scene-title").textContent = scene.title;
  byId("scene").dataset.scene = scene.id;
  const latestNarration = (scene.messages || []).findLast(message => message.author === "dm");
  const narrationText = latestNarration?.text || "DM anlatımı burada görünecek.";
  if (byId("scene-narration").textContent !== narrationText) byId("scene-narration").textContent = narrationText;
  byId("hp").hidden = !scene.target_fallen;
  byId("hp").textContent = scene.target_fallen ? (scene.id === "alley" ? "Haydut yerde" : "Hedef yerde") : "";
  byId("table-label").textContent = state.player === "dm" ? "Sahne anlatımı / NPC repliği" : "Oyuncu hamlesi";
  byId("table-send").disabled = !connected || busy;
  byId("table-form").hidden = Boolean(state.ai_dm && state.player !== "dm");
  const adventureStatus = byId("adventure-status");
  const worldClock = byId("world-clock");
  worldClock.hidden = !scene.adventure;
  worldClock.textContent = scene.adventure ? "Dünya saati · " + scene.adventure.world_minute + ". dakika" : "";
  const advanceWorld = byId("advance-world");
  advanceWorld.hidden = !(scene.adventure?.closed && (state.player === "dm" || state.local_room?.seat === "onur"));
  advanceWorld.disabled = !connected || busy;
  const rules = scene.rules;
  renderParty(rules ?? state.scenes.find(item => item.id === "alley")?.rules);
  renderLocalTable(scene);
  renderSpeaker();
  const gameMaster = state.player === "dm" || state.local_room?.seat === "onur";
  const rulesPanel = byId("rules-controls");
  rulesPanel.hidden = !rules;
  byId("rules-start").hidden = !rules || !gameMaster || rules.combat || rules.round !== null || scene.adventure?.closed;
  byId("rules-offer").hidden = !rules || !gameMaster;
  byId("rules-check").hidden = !rules?.check;
  byId("rules-action").hidden = !(rules?.combat && rules.turn === state.player);
  const actorName = { onur: "Öncü", guest: "Yol arkadaşı" };
  const condition = !rules ? "" : rules.dead ? "Ölü" : rules.stable ? "Dengelenmiş"
    : rules.own_hp === 0 ? "Bilinçsiz" : rules.prone ? "Yerde" : "";
  const action = byId("rules-action").elements.action;
  for (const spell of ["fire_bolt", "cure_wounds"]) {
    action.querySelector('option[value="' + spell + '"]').disabled = Boolean(rules && !rules.spells?.includes(spell));
  }
  if (action.selectedOptions[0]?.disabled) {
    action.value = "attack";
    action.dispatchEvent(new Event("change", { bubbles: true }));
  }
  const rulesParts = [rules?.combat ? "Sıra " + actorName[rules.turn] : "", condition,
    rules?.enemy_distance ? "Haydut " + rules.enemy_distance + "." : "",
    rules?.slots ? "Büyü yuvası var." : "", rules?.potions ? "İksir var." : "", rules?.proposed_stakes || ""];
  const rulesText = rulesParts.filter(Boolean).join(" · ");
  if (byId("rules-state").textContent !== rulesText) byId("rules-state").textContent = rulesText;
  if (rules?.check || rules?.combat) rulesPanel.open = true;
  adventureStatus.hidden = !scene.adventure;
  if (adventureStatus.textContent !== (scene.adventure?.message || "")) {
    adventureStatus.textContent = scene.adventure?.message || "";
  }
  const adventureCheck = byId("adventure-check");
  adventureCheck.hidden = rules?.combat || !scene.adventure?.check_action;
  adventureCheck.disabled = !connected || busy;
  adventureCheck.textContent = scene.adventure?.confirm ? "Bu hamleyi onayla" : "Riskli hamlenin zarını at";
  byId("table-messages").replaceChildren(...(scene.messages || []).map(message => {
    const item = document.createElement("li");
    const who = document.createElement("strong");
    who.textContent = message.speaker;
    item.append(who, " " + message.text);
    return item;
  }));
  roomVoice.readMessages(scenePath(scene), scene.messages || [], scene.voice_floor, scene.narration_parts || 1);
  byId("turn").textContent = scene.can_attack ? "DM saldırıyı onayladı. Saldırı zarını atabilirsin."
    : scene.id === "alley" ? "Bu sahneyi diğer oyuncu da görür." : "Bu sahne yalnız senin ve DM’nin oturumuna açık.";
  const initiativeLine = byId("initiative-line");
  const initiative = scene.initiative;
  const narration = initiative ? initiative.speaker + " · " + initiative.message : "";
  if (initiativeLine.textContent !== narration) initiativeLine.textContent = narration;
  initiativeLine.hidden = !initiative;
  const pending = sessionStorage.getItem(pendingKey(scene));
  attackButton.hidden = !scene.can_attack && !pending;
  attackButton.disabled = busy || roomMic.recording || !connected || (!scene.can_attack && !pending);
  attackButton.textContent = pending ? "Zar isteğini yeniden gönder" : "Saldırı zarını at";
  const dice = byId("dice-panel");
  const actionable = !attackButton.hidden || !adventureCheck.hidden || Boolean(rules?.check)
    || (rules?.combat && rules.turn === state.player);
  const diceCue = actionable ? scene.id + "/" + [
    pending, scene.can_attack, scene.adventure?.check_action, rules?.check, rules?.round, rules?.turn,
  ].join("/") : "";
  if (diceCue && dice.dataset.cue !== diceCue) dice.open = true;
  dice.dataset.cue = diceCue;
  byId("dice-ready").hidden = !actionable;


  const reply = replies.get(scene.id);
  const dmReply = byId("dm-reply");
  const message = reply?.message || "";
  if (dmReply.textContent !== message) dmReply.textContent = message;
  byId("decision").hidden = !reply?.token;
  for (const id of ["utterance-text", "channel", "speak", "confirm-attack", "cancel-attack"]) {
    byId(id).disabled = busy || roomMic.recording || !connected;
  }
  const lastEvent = scene.events.at(-1);
  const cueScope = state.player + "/" + scene.id;
  if (cueScene === cueScope && lastEvent && lastEvent.event_id !== latestCue) {
    roomVoice.playEffect(lastEvent.cue);
  }
  cueScene = cueScope;
  latestCue = lastEvent?.event_id ?? null;
  byId("empty-events").hidden = scene.events.length > 0;
  byId("events").replaceChildren(...scene.events.map(event => {
    const item = document.createElement("li");
    item.textContent = event.text;
    return item;
  }));
}

async function refresh() {
  const current = ++revision;
  try {
    const result = await request("/api/state");
    if (current !== revision) return false;
    state = result;
    connected = true;
  } catch (error) {
    if (current !== revision) return false;
    connected = false;
    if (error.status === 401) state = null;
  }
  render();
  return connected;
}


attackButton.addEventListener("click", async () => {
  if (attackButton.disabled || busy) return;
  const scene = currentScene();
  roomVoice.interrupt();
  const key = pendingKey(scene);
  const requestKey = sessionStorage.getItem(key) || crypto.randomUUID();
  sessionStorage.setItem(key, requestKey);
  busy = true;
  ++revision;
  status.textContent = "";
  render();
  try {
    await request("/api/scenes/" + encodeURIComponent(scene.id) + "/attack", { request_key: requestKey });
    sessionStorage.removeItem(key);
    replies.delete(scene.id);
  } catch (error) {
    if (error.status && error.status < 500 && error.status !== 401) {
      sessionStorage.removeItem(key);
    replies.delete(scene.id);
      status.textContent = error.message;
    } else {
      status.textContent = "Sonuç doğrulanamadı. Bağlantı gelince aynı isteği yeniden gönderebilirsin.";
    }
  } finally {
    busy = false;
    try { await refresh(); } catch { render(); }
  }
});

byId("adventure-check").addEventListener("click", async () => {
  const scene = currentScene();
  const action = scene?.adventure?.check_action;
  if (!action || busy) return;
  await talk(() => request(scenePath(scene) + "/adventure-check", {
    action_id: action, request_key: "adventure-" + action,
  }));
});

async function rulesSend(path, body = {}) {
  const scene = currentScene();
  if (!scene || busy) return;
  const signature = "rules-" + JSON.stringify([state.player, scene.id, path, body]);
  const key = sessionStorage.getItem(signature) || crypto.randomUUID();
  await talk(async () => {
    sessionStorage.setItem(signature, key);
    const result = await request(scenePath(scene) + "/rules/" + path, { request_key: key, ...body });
    sessionStorage.removeItem(signature);
    return { kind: "success", message: result.text };
  });
}
byId("rules-start").addEventListener("submit", event => {
  event.preventDefault();
  rulesSend("start", { distance: Number(new FormData(event.currentTarget).get("distance")) });
});
byId("rules-check").addEventListener("click", () => rulesSend("check"));
byId("rules-offer").addEventListener("submit", event => {
  event.preventDefault();
  const fields = new FormData(event.currentTarget);
  rulesSend("offer", {
    player: fields.get("player"), ability: fields.get("ability"), dc: Number(fields.get("dc")),
    proficient: fields.has("proficient"), advantage: fields.has("advantage"), disadvantage: fields.has("disadvantage"),
    stakes: fields.get("stakes"), success: fields.get("success"), failure: fields.get("failure"),
  });
});
byId("rules-action").addEventListener("change", event => {
  const form = event.currentTarget;
  const action = form.elements.namedItem("action").value;
  form.querySelector("[data-rules-feet]").hidden = action !== "move";
  form.querySelector("[data-rules-target]").hidden = action !== "potion" && action !== "cure_wounds";
});
byId("rules-action").addEventListener("submit", event => {
  event.preventDefault();
  const fields = new FormData(event.currentTarget);
  const action = fields.get("action");
  rulesSend("action", {
    action,
    feet: action === "move" ? Number(fields.get("feet")) : null,
    target: action === "potion" || action === "cure_wounds" ? fields.get("target") || null : null,
  });
});

byId("advance-world").addEventListener("click", async () => {
  if (byId("advance-world").hidden) return;
  const key = "world-advance";
  const pending = sessionStorage.getItem(key) || crypto.randomUUID();
  await talk(async () => {
    sessionStorage.setItem(key, pending);
    const result = await request("/api/world/advance", { request_key: pending, minutes: 15 });
    sessionStorage.removeItem(key);
    return result;
  });
});

async function sendUtterance(scene, text, channel) {
  const alternatives = roomMic.alternativesFor(text);
  const signature = JSON.stringify([state.player, scene.id, text, channel, alternatives]);
  const key = failedUtterance?.signature === signature ? failedUtterance.key : crypto.randomUUID();
  try {
    const result = await request(scenePath(scene) + "/utterance", { text, channel, alternatives, request_key: key });
    failedUtterance = null;
    return result;
  } catch (error) {
    if (!error.status || error.status >= 500) failedUtterance = { signature, key };
    throw error;
  }
}

function scenePath(scene) {
  return "/api/scenes/" + encodeURIComponent(scene.id);
}

async function talk(operation, clearInput = false) {
  const scene = currentScene();
  if (!scene || !connected || busy || roomMic.recording) return;
  roomVoice.interrupt();
  busy = true;
  ++revision;
  render();
  try {
    const result = await operation(scene);
    if (result.kind === "dialogue") {
      roomVoice.present(result.lines);
    } else if (result.kind === "confirm") {
      replies.set(scene.id, { message: result.message, token: result.token });
    } else if (result.kind === "rolled") {
      replies.set(scene.id, { message: "Saldırı kaydedildi." });
    } else if (result.kind === "cancelled") {
      replies.set(scene.id, { message: result.message });
    } else if (["observation", "success", "risk", "redirect"].includes(result.kind)) {
      replies.set(scene.id, { ...replies.get(scene.id), message: result.message });
    } else if (!replies.get(scene.id)?.token) {
      replies.set(scene.id, { message: result.kind === "listening" ? "Dinliyorum." : "" });
    }
    if (clearInput) {
      byId("utterance-text").value = "";
      roomMic.clearDraft();
    }
  } catch (error) {
    const previous = replies.get(scene.id);
    replies.set(scene.id, {
      message: error.status ? error.message : "Bağlantı kesildi. Aynı isteği yeniden deneyebilirsin.",
      token: error.status && error.status < 500 ? undefined : previous?.token,
    });
  } finally {
    busy = false;
    try { await refresh(); } catch { render(); }
  }
}

byId("utterance-form").addEventListener("submit", event => {
  event.preventDefault();
  roomVoice.unlock?.();
  const text = byId("utterance-text").value.trim();
  if (!text) return;
  if (state?.ai_dm && !roomMic.sampleDraft()) {
    sendComposer(text, roomMic.speechDraft());
  } else talk(scene => sendUtterance(scene, text, byId("channel").value), true);
});

byId("confirm-attack").addEventListener("click", () => talk(scene =>
  request(scenePath(scene) + "/confirm", { token: replies.get(scene.id).token })));

byId("cancel-attack").addEventListener("click", () => talk(scene =>
  sendUtterance(scene, "Vazgeçtim", "character")));

byId("load-dialogue").addEventListener("click", () => talk(scene => request(scenePath(scene) + "/dialogue")));
let failedTableMessage = null;
function sendComposer(text, spoken) {
  const outside = byId("channel").value === "table";
  return sendTableTurn(text, spoken ? { spoken: true, channel: outside ? "table" : "character",
                                       alternatives: roomMic.alternativesFor(text) } : {},
                       byId("utterance-text"), outside && !spoken ? "OOC " : "");
}

async function sendTableTurn(text, speech = {}, input = byId("table-input"), prefix = "") {
  const scene = currentScene();
  if (!scene || !text || busy || !connected || roomMic.recording) return;
  const signature = JSON.stringify([state.player, scene.id, prefix + text, speech]);
  const key = failedTableMessage?.signature === signature ? failedTableMessage.key : crypto.randomUUID();
  const feedback = byId("turn-status");
  roomVoice.interrupt();
  busy = true;
  ++revision;
  feedback.textContent = "DM yanıtı bekleniyor…";
  render();
  try {
    const result = await request(scenePath(scene) + "/table", { text: prefix + text, request_key: key, ...speech });
    failedTableMessage = null;
    if (input.value.trim() === text) input.value = "";
    if (input.id === "utterance-text") roomMic.clearDraft();
    feedback.textContent = result.kind === "ignored" ? "DM’ye gönderilmedi." : "Mesaj masaya ulaştı.";
    status.textContent = "";
  } catch (error) {
    failedTableMessage = { signature, key };
    feedback.textContent = error.status ? error.message : "Mesaj doğrulanamadı. Aynı metni yeniden gönderebilirsin.";
  } finally {
    busy = false;
    try { await refresh(); } catch { render(); }
  }
}
byId("table-form").addEventListener("submit", event => {
  event.preventDefault();
  sendTableTurn(byId("table-input").value.trim());
});
window.addEventListener("room-mic-final", event => {
  const channel = byId("channel").value;
  if (state?.ai_dm) {
    sendComposer(event.detail, true);
  } else {
    talk(scene => sendUtterance(scene, event.detail, channel), true);
  }
});
window.addEventListener("room-mic-floor", () => {
  const scene = currentScene();
  if (scene && connected) request(scenePath(scene) + "/voice-floor", {}).catch(() => {});
});
window.addEventListener("room-mic-change", render);
let ws = null;
let wsReady = false;
let wsDelay = 1000;
let wsTimer = null;

function syncNarrationDemand() {
  if (wsReady && ws && ws.readyState === 1) {
    try { ws.send(JSON.stringify({ type: "narration", enabled: Boolean(roomVoice.enabled) })); } catch {}
  }
}

function connectWs() {
  if (typeof WebSocket !== "function" || ws || wsTimer || !state) return;
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  try {
    const socket = new WebSocket(proto + "//" + location.host + "/api/ws");
    ws = socket;
    socket.addEventListener("open", () => {
      wsReady = true;
      wsDelay = 1000;
      roomVoice.setWsConnected?.(true);
      syncNarrationDemand();
      if (state && !busy) refresh();
    });
    socket.addEventListener("message", event => {
      try {
        const msg = JSON.parse(event.data);
        const scene = currentScene();
        if (msg.type === "voice_floor" && scene && msg.scene_id === scene.id) {
          roomVoice.onFloor?.(msg.floor);
        } else if (msg.type === "refresh" && !busy) {
          refresh();
        }
      } catch { /* Ignore malformed push frames. */ }
    });
    const closed = () => {
      if (ws === socket) ws = null;
      wsReady = false;
      roomVoice.setWsConnected?.(false);
      if (!wsTimer) {
        wsTimer = setTimeout(() => {
          wsTimer = null;
          connectWs();
        }, wsDelay);
        wsDelay = Math.min(wsDelay * 2, 8000);
      }
    };
    socket.addEventListener("close", closed);
    socket.addEventListener("error", () => { try { socket.close(); } catch {} });
  } catch {
    wsReady = false;
  }
}

window.addEventListener("room-narration-change", syncNarrationDemand);
refresh().then(() => connectWs());
async function pollRoom() {
  if (state && !busy) {
    if (!wsReady && !wsTimer) connectWs();
    await refresh();
  }
  const delay = wsReady ? 3000 : (roomVoice.playing ? 180 : roomVoice.enabled ? 350 : 800);
  setTimeout(pollRoom, delay);
}
setTimeout(pollRoom, 800);
/* V9 capability navigation: opens an existing panel inside the drawer.
   Controls with no panel of their own are intentionally left out. */
(() => {
  const nav = byId("cap-nav");
  if (!nav) return;
  const drawer = byId("drawer-toggle");
  for (const button of nav.querySelectorAll("[data-panel]")) {
    button.addEventListener("click", () => {
      const panel = byId(button.dataset.panel);
      if (!panel) return;
      if (panel.hidden) {
        status.textContent = "Bu panel bu sahnede kullanılamıyor.";
        return;
      }
      drawer.checked = true;
      panel.open = true;
      panel.scrollIntoView({ block: "start", behavior: "smooth" });
      const summary = panel.querySelector(":scope > summary");
      if (summary) summary.focus({ preventScroll: true });
    });
  }
})();