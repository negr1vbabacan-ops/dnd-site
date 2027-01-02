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
let voiceRead = "";
const replies = new Map();

function seatOf(snapshot) {
  return snapshot ? (snapshot.local_room?.id ?? "fixed") + "/" + snapshot.player : null;
}

/* Tarayıcının kendi hatası ("Failed to fetch") İngilizcedir ve ne yapılacağını söylemez. */
window.vaelNetworkText = error => error?.name === "AbortError"
  ? "Oyundan zamanında cevap gelmedi. Birazdan yeniden dene."
  : "Oyuna ulaşılamıyor. Oyunu açan bilgisayardaki siyah pencereye bakın: “Sunucu kapandi” ya da “SUNUCU COKTU” yazıyorsa R yazıp Enter’a basın. Pencere kapanmışsa oyunu yeniden başlatın.";

/* Sunucu, masa değişmediyse boş 304 döner; o zaman eldeki durum geçerlidir ve yeniden çizilmez. */
let stateTag = null;

async function request(path, body) {
  const controller = new AbortController();
  // A DM turn may walk the whole free provider chain with retries; 45 s cut real
  // answers off and the table saw "Mesaj doğrulanamadı" while the DM was still writing.
  const timeout = setTimeout(() => controller.abort(), body === undefined ? 12000 : 95000);
  try {
    const options = { signal: controller.signal };
    if (body !== undefined) {
      options.method = "POST";
      options.headers = { "Content-Type": "application/json" };
      if (state) options.headers["X-Vaelthar-Seat"] = seatOf(state);
      options.body = JSON.stringify(body);
    }
    const readsState = path === "/api/state" && body === undefined;
    if (readsState && state && stateTag) options.headers = { "If-None-Match": stateTag };
    const response = await fetch(path, options).catch(error => {
      throw Object.assign(new Error(window.vaelNetworkText(error)), { offline: true, cause: error });
    });
    if (readsState && response.status === 304 && state) return state;
    if (readsState) stateTag = null;
    const data = await response.json().catch(error => {
      if (response.ok) throw error;
      return { detail: "Sunucuda bir hata oldu; bağlantınla ilgili değil. Sözün kayıtlı, yeniden gönderebilirsin." };
    });
    if (!response.ok) {
      const retryAfter = Number(response.headers?.get?.("Retry-After"));
      throw Object.assign(new Error(data.detail || "İşlem tamamlanamadı."), {
        status: response.status,
        ...(Number.isFinite(retryAfter) && retryAfter > 0 ? { retryAfter } : {}),
      });
    }
    if (readsState) stateTag = response.headers?.get?.("ETag") || null;
    return data;
  } finally {
    clearTimeout(timeout);
  }
}

window.vaelRequest = request;

/* Events for the character wizard (room-creator.js). */
function announce(name, detail) {
  if (typeof CustomEvent === "function" && typeof window.dispatchEvent === "function") {
    window.dispatchEvent(new CustomEvent(name, { detail }));
  }
}

window.roomPlayer = () => state?.player;

function currentScene() {
  return state?.scenes.find(scene => scene.id === sceneId);
}

function pendingKey(scene) {
  return "vaelthar:pending:" + (state.local_room?.id ?? "fixed") + ":" + state.player + ":" + scene.id;
}

function characterCondition(member) {
  if (member.dead) return "Ölü";
  if (member.stable) return "Baygın, ölüm tehlikesi geçti";
  if (member.hp === 0) return "Baygın";
  if (member.prone) return "Yerde";
  if (member.dodge) return "Savunmada";
  return "Ayakta";
}

/* Karakter kâğıdının kareleri: üstte ad, ortada büyük değer, varsa altta ham puan. */
/* Envanterdeki düğmenin cümlesini masaya söyler. Yarım kalan bir yazı varsa silinmez: cümle yanına eklenir, oyuncu gönderir. */
function say(text) {
  const input = byId("utterance-text");
  byId("channel").value = "character";
  byId("channel").dispatchEvent(new Event("change", { bubbles: true }));
  if (matchMedia("(max-width: 64rem)").matches) byId("drawer-toggle").checked = false; // panel yazı kutusunu örtmesin
  const draft = input.value.trim();
  input.value = draft ? draft + " " + text : text;
  if (draft || byId("speak").disabled) input.focus();
  else input.form.requestSubmit();
}

const abilityLabels = { str: "STR · Güç", dex: "DEX · Çeviklik", con: "CON · Dayanıklılık", int: "INT · Zekâ", wis: "WIS · Bilgelik", cha: "CHA · Karizma" };
const characterForm = byId("character-create");
const characterResult = new URLSearchParams(location.search);
const openGame = characterResult.has("play") || characterResult.has("character");
let offerCharacter = characterResult.has("setup");
let characterOptions;
window.creatorOptions = () => characterOptions;

function selectOptions(select, options) {
  const previous = select.value;
  select.replaceChildren(...Object.entries(options).map(([key, label]) => new Option(label, key)));
  if (Object.hasOwn(options, previous)) select.value = previous;
}

function updatePointBudget() {
  const fields = characterForm.elements;
  const scores = Object.keys(abilityLabels).map(key => fields[key].valueAsNumber);
  let valid, text;
  const rolled = characterOptions.rolled;
  const rolling = fields.method.value === "rolled";
  byId("rolled-scores").hidden = !rolling;
  byId("roll-scores").hidden = Boolean(rolled);
  byId("rolled-values").textContent = rolled ? "Atılan skorlar: " + [...rolled].sort((a, b) => b - a).join(", ") : "";
  for (const key of Object.keys(abilityLabels)) {
    fields[key].min = rolling ? 3 : 8;
    fields[key].max = rolling ? 18 : 15;
  }
  if (rolling) {
    const want = (rolled || []).slice().sort((a, b) => a - b).join();
    valid = Boolean(rolled) && [...scores].sort((a, b) => a - b).join() === want;
    text = rolled ? (valid ? "4d6" : "atılan skorları birer kez kullan") : "önce zar at";
  } else if (fields.method.value === "standard_array") {
    const sorted = [...scores].sort((a, b) => b - a);
    valid = characterOptions.standard_array.every((value, index) => sorted[index] === value);
    text = valid ? "Standard Array" : characterOptions.standard_array.join(", ") + " birer kez";
  } else {
    const points = scores.reduce((sum, score) => sum + characterOptions.costs[score - 8], 0);
    valid = Number.isFinite(points) && points <= characterOptions.budget;
    text = Number.isFinite(points)
      ? "Harcanan " + points + " / " + characterOptions.budget + " · Kalan " + (characterOptions.budget - points)
      : "Her puan 8–15 arası olmalı";
  }
  byId("point-budget").textContent = text;
  byId("point-budget").dataset.valid = String(valid);
  window.dispatchEvent(new Event("creator-scores"));
}

/* No default pick: an alphabetical first option used to choose for the player
   (Animal Handling for every Barbarian). The empty option makes the wizard ask. */
function blankOptions(select, options) {
  const previous = select.value;
  select.replaceChildren(new Option("Seç…", ""), ...Object.entries(options).map(([key, label]) => new Option(label, key)));
  select.value = Object.hasOwn(options, previous) ? previous : "";
}

function skillSelect(name, label, keys, taken) {
  const wrapper = document.createElement("label");
  const select = document.createElement("select");
  select.name = name;
  select.dataset.cards = "skill";
  wrapper.lang = "en";
  wrapper.hidden = true;
  wrapper.append(label, select);
  blankOptions(select, Object.fromEntries(keys.filter(key => !taken.has(key))
    .map(key => [key, characterOptions.skills[key]])));
  return wrapper;
}

/* Skill selects: background skills are fixed; class, species and Skilled picks
   never offer a skill the character already has (SRD 5.2.1). */
function updateSkillChoices() {
  const fields = characterForm.elements;
  const background = characterOptions.background_rules[fields.background.value];
  const species = characterOptions.species_rules[fields.species.value];
  const [count, options] = characterOptions.class_rules[fields.archetype.value].skills;
  const keep = name => fields[name]?.value;
  const previous = Object.fromEntries([...characterForm.querySelectorAll("#class-skills select, #feat-skills select")]
    .map(select => [select.name, select.value]));
  const taken = new Set(background.skills);
  byId("fixed-skills").textContent = "Background'ın sana şunları zaten verdi: " + background.skills.map(key => characterOptions.skills[key]).join(", ");
  const classBox = byId("class-skills");
  classBox.replaceChildren();
  classBox.dataset.count = String(count);
  byId("class-skills-label").textContent = characterOptions.classes[fields.archetype.value] + " olarak " + count + " skill seç";
  const classTaken = new Set(taken);
  for (let index = 1; index <= count; index++) {
    const label = skillSelect("class_skill_" + index, characterOptions.classes[fields.archetype.value] + " skill " + index, options, classTaken);
    classBox.append(label);
    const select = label.querySelector("select");
    if (Object.hasOwn(previous, select.name) && [...select.options].some(option => option.value === previous[select.name])) {
      select.value = previous[select.name];
    }
  }
  for (const select of classBox.querySelectorAll("select")) if (select.value) taken.add(select.value);
  byId("species-skill-field").hidden = !species.skill;
  if (species.skill) {
    const before = keep("species_skill");
    byId("species-skill-label").textContent = fields.species.value === "elf" ? "Elf'in keskin duyuları (Keen Senses): bir skill seç" : "Human fazladan bir skill bilir (Skillful): birini seç";
    blankOptions(fields.species_skill, Object.fromEntries(species.skill.filter(key => !taken.has(key))
      .map(key => [key, characterOptions.skills[key]])));
    if ([...fields.species_skill.options].some(option => option.value === before)) fields.species_skill.value = before;
    if (fields.species_skill.value) taken.add(fields.species_skill.value);
  }
  byId("species-feat-field").hidden = !species.feat;
  const feats = [background.feat, ...(species.feat ? [fields.species_feat.value] : [])];
  const featBox = byId("feat-skills");
  featBox.replaceChildren();
  renderMagicInitiate(feats);
  const picks = feats.filter(feat => feat === "skilled").length * characterOptions.skilled_picks;
  featBox.dataset.count = String(picks);
  byId("feat-skills-label").hidden = !picks;
  byId("feat-skills-label").textContent = "Özel yeteneğinden (Skilled): istediğin " + picks + " skill";
  const featTaken = new Set(taken);
  for (let slot = 1; slot <= picks; slot++) {
    const label = skillSelect("feat_skill_" + slot, "Skilled " + slot, Object.keys(characterOptions.skills), featTaken);
    featBox.append(label);
    const select = label.querySelector("select");
    if ([...select.options].some(option => option.value === previous[select.name])) select.value = previous[select.name];
  }
}

/* Magic Initiate (SRD 5.2.1): two cantrips and one level 1 spell from the feat's
   list, plus the spellcasting ability. Choices survive a re-render. */
function renderMagicInitiate(feats) {
  const lists = feats.filter(feat => feat.startsWith("magic_initiate_")).map(feat => feat.split("_").pop());
  const box = byId("magic-initiate-lists");
  const previous = Object.fromEntries([...box.querySelectorAll("select")].map(select => [select.name, select.value]));
  box.replaceChildren();
  byId("magic-initiate").hidden = !lists.length;
  for (const name of lists) {
    const spells = characterOptions.spell_lists[name];
    const grid = document.createElement("div");
    grid.className = "creator-grid";
    const field = (key, label, options) => {
      const wrapper = document.createElement("label");
      const select = document.createElement("select");
      select.name = "mi_" + name + "_" + key;
      select.dataset.cards = key === "ability" ? "ability" : "spell";
      wrapper.hidden = true;
      blankOptions(select, options);
      if (Object.hasOwn(options, previous[select.name])) select.value = previous[select.name];
      wrapper.append(label, select);
      grid.append(wrapper);
      return select;
    };
    const first = field("cantrip_1", "Birinci cantrip", spells.cantrips);
    const second = field("cantrip_2", "İkinci cantrip", spells.cantrips);
    field("spell", "1. seviye büyü", spells.level1);
    field("ability", "Bu büyüler gücünü hangi puandan alsın?", Object.fromEntries(characterOptions.mi_abilities.map(key => [key, abilityLabels[key]])));
    box.append(grid);
  }
}

byId("roll-scores").addEventListener("click", async () => {
  const scene = state?.scenes?.find(item => item.id === "alley");
  if (!scene) return;
  try {
    const result = await request(scenePath(scene) + "/rules/roll-scores", {});
    characterOptions.rolled = result.scores;
    const fields = characterForm.elements;
    [...result.scores].sort((a, b) => b - a).forEach((score, index) => { fields[Object.keys(abilityLabels)[index]].value = score; });
    updatePointBudget();
  } catch (error) {
    byId("character-feedback").textContent = error.message || "Zarlar atılamadı.";
  }
});

function updateCharacterChoices() {
  const fields = characterForm.elements;
  selectOptions(fields.equipment, Object.fromEntries(Object.entries(characterOptions.equipment)
    .filter(([, [archetype]]) => archetype === fields.archetype.value)
    .map(([key, [, label]]) => [key, label])));
  const species = characterOptions.species_rules[fields.species.value];
  byId("lineage-field").hidden = !species.lineage;
  if (species.lineage) blankOptions(fields.lineage, species.lineage);
  else fields.lineage.replaceChildren();
  byId("size-field").hidden = !species.size;
  if (species.feat && fields.species_feat.options.length < 2) blankOptions(fields.species_feat, characterOptions.feats);
  const background = characterOptions.background_rules[fields.background.value];
  const choices = characterOptions.backgrounds[fields.background.value][1];
  const spread = fields.bonus_mode.value === "1-1-1";
  byId("bonus-pair").hidden = spread;
  selectOptions(fields.boost, Object.fromEntries(choices.map(key => [key, abilityLabels[key]])));
  // +2, +1'in yeteneğine geçerse ikisi yer değiştirir; oyuncunun seçimi kendiliğinden başka yeteneğe kaymaz.
  const before = fields.boost.dataset.before;
  const swapped = fields.minor.value === fields.boost.value && choices.includes(before) ? before : "";
  fields.boost.dataset.before = fields.boost.value;
  selectOptions(fields.minor, Object.fromEntries(choices.filter(key => key !== fields.boost.value)
    .map(key => [key, abilityLabels[key]])));
  if (swapped && swapped !== fields.boost.value) fields.minor.value = swapped;
  updateSkillChoices();
}

characterForm.addEventListener("input", event => {
  if (event.target.type === "number") updatePointBudget();
});
characterForm.addEventListener("change", event => {
  if (["archetype", "background", "boost", "species", "bonus_mode"].includes(event.target.name)) {
    updateCharacterChoices();
    updatePointBudget();
  }
  else if ((event.target.name || "").startsWith("mi_")) return;
  else if (event.target.name === "method") updatePointBudget();
  else if (event.target.tagName === "SELECT" && /skill|species_feat/.test(event.target.name)) updateSkillChoices();
});

function renderCharacterCreator(options) {
  // Kendi karakteri varsa ya da oyun başlayınca "hazır karakterle başla" anlamını yitirir.
  byId("play-preset").hidden = !options || !state.local_room || Boolean(currentScene()?.rules?.sheet?.name) || Boolean(currentScene()?.messages?.some(message => message.author === state.player));
  byId("party-open-creator").hidden = !state.local_room || !byId("lobby-panel").hidden;
  byId("party-open-creator").textContent = options ? "Karakterini oluştur" : "Hikâyeni ve bağını düzenle";
  if (options && !characterOptions) {
    characterOptions = options;
    selectOptions(characterForm.elements.species, options.species);
    blankOptions(characterForm.elements.species_feat, options.feats);
    selectOptions(characterForm.elements.archetype, options.classes);
    selectOptions(characterForm.elements.background, Object.fromEntries(
      Object.entries(options.backgrounds).map(([key, [label]]) => [key, label])));
    // A sensible first sheet instead of the alphabetical Barbarian + Acolyte.
    for (const [name, value] of [["species", "human"], ["archetype", "fighter"], ["background", "soldier"]]) {
      if ([...characterForm.elements[name].options].some(option => option.value === value)) characterForm.elements[name].value = value;
    }
    updateCharacterChoices();
    updatePointBudget();
  }
  characterOptions = options;
  announce("creator-options", options || null);
  const result = characterResult.get("character");
  if (result) {
    byId("character-feedback").textContent = result === "saved" ? "Karakter kaydedildi."
      : characterResult.get("reason") || "Karakter kaydedilemedi.";
    announce("creator-result", { saved: result === "saved",
      reason: characterResult.get("reason") || "" });
    if (byId("lobby-panel").hidden && result === "saved") {
      byId("party-panel").open = true;
      byId("character-sheet").open = true;
    }
    characterResult.delete("character");
    characterResult.delete("reason");
  } else if (options && state.local_room && offerCharacter && byId("lobby-panel").hidden) {
    // A player who joins a table already playing gets the wizard straight away.
    announce("creator-open", {});
  }
  // Tek seferlik "setup"/"character" bayrakları adreste kalmasın: yenileme (F5) oyuncuyu
  // karakter ekranına ya da ana menüye değil, oturduğu masaya geri getirsin.
  if (result || offerCharacter) history.replaceState(null, "", location.pathname + "?play=1");
  offerCharacter = false;
}

/* Hayal gücü ekranında kim yanında: null, ekran yoksa ya da masa bir aradaysa. */
function besideYou(scene) {
  if (!scene?.vision?.beside) return null;
  const others = (scene.rules?.party || []).filter(member => member.id !== state.player && member.present !== false);
  return others.every(member => scene.vision.beside.includes(member.id)) ? null : scene.vision.beside;
}

/* Sözünü kimin duyacağı. */
function hearingLine(scene) {
  if (scene.id !== "alley") return "Bu sahne yalnız senin ve DM’nin oturumuna açık.";
  const beside = besideYou(scene);
  if (!beside) return "Sözünü masadaki herkes duyar.";
  const names = scene.rules.party.filter(member => beside.includes(member.id)).map(member => member.name);
  return names.length ? "Sözünü duyanlar: " + names.join(", ") + "." : "Burada yalnızsın. Sözünü arkadaşların duymaz.";
}

/* Karakteri ölen oyuncu ne olduğunu ve nereden devam edeceğini sahnede görür. */
function renderFallen(mine) {
  byId("fallen").hidden = !mine?.dead || !state.local_room;
  if (!mine?.dead) return;
  byId("fallen-name").textContent = mine.name + " öldü.";
  byId("fallen-text").textContent = "Yaptıkları hatırlanacak. Hikâye sürüyor; ona yeni bir karakterle katılabilirsin.";
}

/* Level atlayan oyuncu ne kazandığını bir kez, sahnenin üstünde görür; haber oyunu kesmez, okununca kendisi gider.
   Süre yalnız sekme görünürken ve imleç üstünde değilken işler. Ayrıntısı karakter kâğıdında durur. */
const RISEN_SECONDS = 14;
let risenClock = 0;
function renderRisen(sheet) {
  if (!state.local_room) return;
  const key = "vaelthar:level:" + state.local_room.id + "/" + state.player;
  const now = { name: sheet.name || "", level: sheet.level, max_hp: sheet.max_hp, slots_max: sheet.slots_max, gains: sheet.gains, subclass: sheet.subclass };
  const keep = () => { try { localStorage.setItem(key, JSON.stringify(now)); } catch { /* Private mode. */ } };
  let seen = null;
  try { seen = JSON.parse(localStorage.getItem(key)); } catch { /* Private mode. */ }
  const news = window.roomSheet?.risen(seen, sheet);
  if (news && byId("risen").hidden) window.roomTheme?.sound(state.player);
  if (!news) { closeRisen(); return keep(); }
  byId("risen-title").textContent = news.title;
  byId("risen-text").textContent = news.text;
  const done = () => { keep(); closeRisen(); };
  byId("risen-close").onclick = done;
  byId("risen-sheet").onclick = () => { done(); document.querySelector("#cap-nav [data-panel=party-panel]").click(); };
  if (!byId("risen").hidden) return;
  byId("risen").hidden = false;
  let left = RISEN_SECONDS;
  risenClock = setInterval(() => {
    const waits = document.hidden || roomDice?.isOpen() || byId("risen").matches(":hover, :focus-within");
    if (!waits && --left <= 0) done();
  }, 1000);
}

function closeRisen() {
  clearInterval(risenClock);
  byId("risen").hidden = true;
}

byId("next-character").addEventListener("click", async () => {
  const button = byId("next-character");
  button.disabled = true;
  try {
    await request("/api/lobby/next-character", {});
    try { localStorage.removeItem("vaelthar:creator:" + state.local_room.id + "/" + state.player); } catch { /* Private mode. */ }
    location.href = "/?play=1&setup=1";  // sihirbaz ölen karakterin formuyla değil, boş açılır
  } catch (error) {
    stageNote(error.message || "Yeni karaktere geçilemedi.");
    button.disabled = false;
  }
});

function renderParty(rules, beside = null) {
  const list = byId("party");
  byId("party-panel").hidden = !rules;
  list.hidden = !rules;
  const snapshot = JSON.stringify([state.player, state.solo, rules?.turn, rules?.party, rules?.sheet, rules?.creator, state.lobby?.mine?.character, beside]);
  if (list.dataset.snapshot === snapshot) return;
  list.dataset.snapshot = snapshot;
  const party = rules?.party || [];
  // The strip is the V9 seat row: one card per seat the table has, including the
  // seats nobody has taken yet, so the host can see who is still missing.
  // Tek kişilik oyunda beklenen kimse yoktur: boş koltuk görünmez.
  const seated = state.solo ? party.filter(member => member.present !== false) : party;
  list.dataset.seats = String(seated.length);
  list.replaceChildren(...seated.map(member => {
    const card = document.createElement("article");
    card.className = "party-member";
    card.dataset.player = member.id;
    card.classList.toggle("active-turn", rules.turn === member.id);
    card.classList.toggle("waiting", member.present === false);
    const apart = Boolean(beside) && member.present !== false && member.id !== state.player && !beside.includes(member.id);
    card.classList.toggle("apart", apart);
    // Can azaldıkça portrenin rengi çekilir; 0 canda kuru kafa, ölünce kararır.
    if (member.present !== false) card.dataset.life = member.dead ? "dead" : member.hp === 0 ? "down"
      : member.hp <= member.max_hp * .25 ? "grave" : member.hp <= member.max_hp * .6 ? "hurt" : "well";
    const avatar = document.createElement("span");
    avatar.className = "avatar " + (member.art || member.id);
    if (member.portrait) avatar.style.backgroundImage = "url('/art/" + member.portrait + "')";
    avatar.setAttribute("aria-hidden", "true");
    const info = document.createElement("div");
    const name = document.createElement("strong");
    name.textContent = member.name + (member.id === state.player ? " · Sen" : "");
    const condition = document.createElement("small");
    condition.className = "condition";
    condition.textContent = member.present === false ? "Bekleniyor"
      : [apart ? "Başka yerde" : "", rules.turn === member.id ? "Sırası" : "", characterCondition(member)].filter(Boolean).join(" · ");
    const health = document.createElement("progress");
    health.max = member.max_hp;
    health.dataset.tone = member.hp > member.max_hp * .6 ? "strong" : member.hp > member.max_hp * .25 ? "hurt" : "grave";
    // An unclaimed seat has no hit points to show: a fresh sheet's 10/10 would read
    // as a player who is already sitting there.
    health.value = member.present === false ? 0 : member.hp;
    health.setAttribute("aria-label", member.name + " canı");
    const count = document.createElement("small");
    count.className = "health";
    count.textContent = member.present === false ? "—" : apart ? "Başka yerde" : member.hp + "/" + member.max_hp;
    if (member.present !== false && !apart) {
      const unit = document.createElement("span");
      unit.className = "unit";
      unit.textContent = " CAN";
      count.append(unit);
    }
    info.append(name, condition, health, count);
    card.append(avatar, info);
    return card;
  }));
  window.roomTheme?.dress(party.filter(member => member.present !== false), state.player);
  renderFallen(party.find(member => member.id === state.player));
  const sheet = rules?.sheet;
  byId("character-sheet").hidden = !sheet;
  renderCharacterCreator(rules?.creator);
  if (!sheet) return;
  renderRisen(sheet);
  const mine = party.find(member => member.id === state.player);
  const seatFace = list.querySelector('[data-player="' + state.player + '"] .avatar');
  window.roomSheet?.render(sheet, mine?.name, state.lobby, seatFace && getComputedStyle(seatFace).backgroundImage,
    currentScene()?.selves?.cues?.keep);
}

/* Görkem katmanı (GD09): replays a short CSS entrance when a scene or a DM line
   changes. The text is already in place; the effect never delays it (K61–K63). */
function reveal(node) {
  node.classList.toggle("reveal", false);
  void node.offsetWidth;
  node.classList.toggle("reveal", true);
}

/* "Dünya saati · 75. dakika" yerine oyuncunun okuyacağı süre. */
function elapsedText(minutes) {
  if (!minutes) return "Macera yeni başladı";
  const hours = Math.floor(minutes / 60);
  return "Maceranın başından beri " + [hours && hours + " saat", minutes % 60 && minutes % 60 + " dakika"].filter(Boolean).join(" ");
}

/* renderParty'den ayrı: eşya değişince parti görünümü aynı kalabilir. Özel sahnede de aynı envanter durur. */
function renderPack(rules) {
  const sheet = rules?.sheet;
  byId("inventory").hidden = !sheet;
  if (sheet) window.roomPack?.render(byId("inventory-items"), sheet, state.scenes.find(item => item.goods)?.goods, say);
}

/* Zar havadayken çubuk oynamaz: sonuç önce zarda görünür, çubuk pencere kapanınca iner. */
function renderFoe() {
  if (!roomDice?.isOpen()) window.roomFoe?.render(byId("foe-bar"), currentScene()?.rules?.foe_health);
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

// Masa akışı ve yazı kutusu kalıcıdır (GD04): başka panel açılınca ya da Esc ile kapanmaz.
// Yazı kutusu bu listedeyken Karakter'i açan oyuncunun yazacak yeri kayboluyordu.
const controlPanels = document.querySelectorAll(".controls details:has(> .panel-content):not(#session-log):not(#writing)");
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
// Every refused way into a table says which one it was; none of them pretends the
// player is seated somewhere.
const menuRefusals = {
  "same-browser": "Bu tarayıcı bu masada zaten bir koltukta oturuyor (başka sekmede açık). Bir tarayıcı tek koltuk tutar: "
    + "ikinci oyuncuyu denemek için gizli pencere, başka bir tarayıcı ya da başka bir cihaz kullan.",
  invalid: "Oda veya dönüş kodu geçersiz.",
  "invalid-world": "Bu dünyaya bu tarayıcıdan artık dönülemiyor: masa silinmiş ya da koltuğun bırakılmış.",
  full: "Bu koltuk şu anda bağlı. Önce o cihazdan ayrıl, sonra aynı kodla dön.",
  "invalid-seats": "Masa 1, 2, 3 veya 4 oyunculu olabilir.",
  "room-full": "Masa dolu: dört koltuğun hepsi alınmış.",
};
const menuRefusal = menuRefusals[characterResult.get("menu")];
if (menuRefusal) byId("menu-feedback").textContent = menuRefusal;
/* Masadan ayrılan öncü oda koduyla dönerse boş bir koltuğa yabancı olarak otururdu. Her masanın
   dönüş kodu bu tarayıcıda ayrı durur: yeni macera açmak eskisini silmez, ana menü hepsini listeler. */
const returnCodesKey = "vaelthar:return-codes";
const oldReturnCodeKey = "vaelthar:return-code";
const triedCodeKey = "vaelthar:tried-code";
const returnCodeLimit = 20;
let rememberedCode = null;
function savedTables() {
  try {
    const list = JSON.parse(localStorage.getItem(returnCodesKey) || "[]");
    const tables = Array.isArray(list) ? list.filter(item => typeof item?.code === "string" && item.code) : [];
    // Tek kod tutan eski sürümden kalan kayıt.
    const old = localStorage.getItem(oldReturnCodeKey);
    if (old && !tables.some(item => item.code === old)) tables.push({ code: old });
    return tables;
  } catch { return []; }
}
function saveTables(tables) {
  try {
    localStorage.setItem(returnCodesKey, JSON.stringify(tables.slice(0, returnCodeLimit)));
    localStorage.removeItem(oldReturnCodeKey);
  } catch { /* Private mode. */ }
}
function rememberTable(room) {
  if (!room?.host_code || room.host_code === rememberedCode) return;
  rememberedCode = room.host_code;
  saveTables([
    { code: room.host_code, id: room.id, name: room.room_code, at: Date.now() },
    ...savedTables().filter(item => item.code !== room.host_code),
  ]);
}
window.vaelForgetTable = roomId => {
  const code = state?.local_room?.id === roomId ? state.local_room.host_code : null;
  saveTables(savedTables().filter(item => item.id !== roomId && item.code !== code));
};
byId("join-form")?.addEventListener("submit", () => {
  try { sessionStorage.setItem(triedCodeKey, byId("code").value.trim()); } catch { /* Private mode. */ }
});
if (characterResult.get("menu") === "invalid") {
  // Yalnız az önce denenip reddedilen kod düşer; yanlış yazılan bir oda kodu diğerlerini silmez.
  try {
    const tried = sessionStorage.getItem(triedCodeKey);
    const tables = savedTables();
    if (tried && tables.some(item => item.code === tried)) saveTables(tables.filter(item => item.code !== tried));
  } catch { /* Private mode. */ }
}
/* Sunucu her masanın yerini, kişilerini ve durumunu bilir; bu tarayıcıdaki kodlar yalnız eski
   sürümden kalan masaları listeye katmak ve sunucu yanıt vermezse yedek olmak için gönderilir. */
let worldsAsked = false;
async function showWorlds() {
  if (worldsAsked || !window.roomWorlds) return;
  worldsAsked = true;
  try {
    const { worlds } = await request("/api/worlds", { codes: savedTables().map(item => item.code).slice(0, returnCodeLimit) });
    const known = new Set(worlds.map(world => world.id));
    saveTables(savedTables().filter(item => !item.id || known.has(item.id)));
    window.roomWorlds.renderWorlds(worlds);
  } catch { offerReturnCode(); }
}
function offerReturnCode() {
  const tables = savedTables();
  const others = tables.filter(item => item.code !== state?.local_room?.host_code);
  // Tek kayıt ve boş koltuk: kod zaten kutuda, liste aynı şeyi ikinci kez söylemez.
  const listed = state || others.length > 1 ? others : [];
  const list = byId("saved-table-list");
  const shown = listed.map(item => item.code).join(",");
  byId("saved-tables").hidden = listed.length === 0;
  if (list.dataset.shown !== shown) {
    list.dataset.shown = shown;
    list.replaceChildren(...listed.map(item => {
      const row = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      const when = item.at ? new Date(item.at).toLocaleString("tr-TR", { dateStyle: "medium", timeStyle: "short" }) : "";
      button.textContent = [item.name ? "Masa " + item.name : "Önceki masa", when].filter(Boolean).join(" · ");
      button.addEventListener("click", () => {
        byId("code").value = item.code;
        byId("join-form").requestSubmit();
      });
      row.append(button);
      return row;
    }));
  }
  const field = byId("code");
  if (state || !tables.length || field.value || field.dataset.offered) return;
  field.dataset.offered = "1";
  field.value = tables[0].code;
  field.addEventListener("focus", () => field.select(), { once: true });
  if (!menuRefusal) byId("menu-feedback").textContent =
    "Son masanın dönüş kodu kutuda hazır: katıl düğmesine basınca kendi koltuğuna dönersin.";
}
try {
  if (sessionStorage.getItem("vaelthar:seat-switched")) {
    sessionStorage.removeItem("vaelthar:seat-switched");
    status.textContent = "Bu tarayıcıda başka bir sekme farklı bir koltuğa oturdu; sayfa o koltukla yenilendi. "
      + "Aynı tarayıcı tek koltuk tutar: ikinci oyuncu için gizli pencere ya da başka tarayıcı kullan.";
  }
} catch { /* Private mode. */ }

function renderLocalTable(scene) {
  const room = state.local_room;
  byId("main-menu").hidden = !room;
  byId("room-codes").hidden = !room?.host_code;
  if (room?.host_code) {
    byId("friend-code").value = room.guest_code;
    byId("resume-code").value = room.host_code;
    // A three- or four-seat table hands out one code per seat. The host is the only
    // one who can derive them, so absent codes simply stay hidden.
    const third = room.seat_codes?.p3;
    const fourth = room.seat_codes?.p4;
    byId("third-code").value = third || "";
    byId("third-code-label").hidden = !third;
    byId("third-code-copy").hidden = !third;
    byId("fourth-code").value = fourth || "";
    byId("fourth-code-label").hidden = !fourth;
    byId("fourth-code-copy").hidden = !fourth;
    const seats = state.capacity?.seats;
    byId("seat-count-note").textContent = seats
      ? "Masa " + seats + " koltuklu; her oyuncu kendi koduyla katılır."
      : "";
  }
  const moves = byId("ready-moves");
  // Yapay zekâ DM varken hazır hamle önerilmez (D03): oyuncu kendi sözüyle oynar.
  moves.hidden = state.ai_dm || !state.local_moves?.length || scene.id !== "alley" || !scene.adventure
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
  for (const button of list.children) button.disabled = !connected || busy || roomMic.holdsFloor;
}

// Off-table ("masa dışı") lines live in their own stream: they are rendered in the OOC
// panel only, never in the story box, and the top-bar chip carries the unread count
// while the panel is closed.
const oocSeen = new Map();
function renderOoc(scene) {
  const lines = scene?.ooc || [];
  const panel = byId("ooc-panel");
  byId("ooc-lines").replaceChildren(...lines.map(message => {
    const item = document.createElement("li");
    const who = document.createElement("strong");
    who.textContent = message.speaker;
    item.append(who, " " + message.text);
    return item;
  }));
  if (panel?.open && scene) oocSeen.set(scene.id, lines.length);
  const unread = scene ? Math.max(0, lines.length - (oocSeen.get(scene.id) ?? 0)) : 0;
  const badge = byId("ooc-badge");
  badge.hidden = unread === 0;
  badge.textContent = String(unread);
  byId("ooc-count").textContent = lines.length ? "· " + lines.length : "";
  byId("ooc-empty").hidden = lines.length > 0;
  byId("ooc-chip")?.setAttribute("aria-pressed", String(Boolean(panel?.open)));
}

/* Sürüm izi: hangi klasörden/commit'ten çalışıldığı köşede görünür (eski kopya kazasını yakalar). */
fetch("/api/build").then(response => response.ok ? response.json() : null).then(info => {
  if (!info) return;
  byId("build-info").textContent = `${info.mark} · ${info.branch}@${info.commit} · ${info.folder}`;
}).catch(() => {});

/* Anlatı metni: akış sürerken "Tümünü göster", Space ve Esc metni hemen tamamlar. Metin
   tamamsa hiçbir tıklama ya da tuş yutulmaz. "Metni anında göster" ayarı kalıcıdır. */
let proseInstant = false;
try { proseInstant = localStorage.getItem("vaelthar:prose-instant") === "1"; } catch { proseInstant = false; }
function skipProse() {
  const done = Boolean(window.roomProse?.skip(byId("scene-narration")));
  if (done) byId("prose-skip").hidden = true;
  return done;
}
{
  const toggle = byId("prose-instant");
  if (toggle) {
    toggle.checked = proseInstant;
    toggle.addEventListener("change", () => {
      proseInstant = toggle.checked;
      try { localStorage.setItem("vaelthar:prose-instant", proseInstant ? "1" : "0"); } catch { /* Private mode. */ }
      if (proseInstant) skipProse();
    });
  }
  byId("prose-skip")?.addEventListener("click", () => { skipProse(); });
  byId("scene-narration")?.addEventListener("click", () => { skipProse(); });
  /* Space: belirme sürerken odak bir düğmede (örn. az önce basılan mikrofon) ya da boş bir yazı
     kutusundaysa da metni açar; yazı yazılırken, seçim kutusunda, bağlantıda, summary'de ve "Yalnız DM"de dokunmaz. */
  let swallowSpaceUp = false;
  document.addEventListener("keydown", event => {
    if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
    if (event.key !== " " && event.key !== "Escape") return;
    if (roomDice?.isOpen()) return;
    const target = event.target;
    if (event.key === " ") {
      if (target?.closest?.("select, summary, a, [contenteditable='true']") || target?.id === "dm-only") return;
      const field = target?.closest?.("input, textarea");
      if (field && String(field.value ?? "").length) return;
    }
    if (skipProse() && event.key === " ") {
      event.preventDefault();
      swallowSpaceUp = true;
    }
  });
  // Düğmedeyken Space bırakılınca tıklama doğmasın (mikrofon yanlışlıkla açılıp kapanmasın).
  document.addEventListener("keyup", event => {
    if (event.key !== " " || !swallowSpaceUp) return;
    swallowSpaceUp = false;
    event.preventDefault();
  });
}

const journal = window.createJournal?.(request, () => seatOf(state));
const lobby = window.createLobby?.(request, () => refresh());
const dmBoard = window.createDmBoard?.(request, null);
const dmReference = window.createDmReference?.(request);
/* Açılış bitti (DM'in konuşması, sonra karakterlerin tanıtımı): ilk sahne ekrana gelir ve okunur. */
function startStory() {
  if (currentScene()?.selves?.turn) return render();   // DM sustu, söz karakterlerde
  byId("scene-narration").dataset.raw = "";
  render();
  if (byId("gathering")?.hidden !== false) roomVoice.replay();   // buluşma sahnesi kendi sesini çalar
}

let seatConflict = null;
function render() {
  if (seatConflict) return;
  table.inert = false;
  journal?.sync(seatOf(state));
  const showingMenu = !state || (!openGame && Boolean(state.local_room));
  joining.hidden = !showingMenu;
  table.hidden = showingMenu;
  byId("continue-adventure").hidden = !state?.local_room;
  rememberTable(state?.local_room);
  if (showingMenu) showWorlds();
  window.roomWorlds?.renderOpening(state?.opening);
  if (showingMenu) {
    window.roomShots?.show("");
    window.roomAmbience?.render(null, "", false);
    roomMic.setRoom(null, false);
    roomVoice.setRoom(null, false);
    byId("scene-tabs").replaceChildren();
    byId("events").replaceChildren();
    replies.clear();
    voiceRead = "";
    failedUtterance = null;
    byId("utterance-text").value = "";
    return;
  }
  lobby?.render(state);
  window.roomLore?.render(state);
  // The lobby is a page of its own that scrolls; the play screen is a fixed stage.
  // A body class instead of :has() so older browsers scroll the lobby as well.
  document.body?.classList?.toggle("in-lobby", !byId("lobby-panel").hidden);
  if (state.opening) byId("scene").dataset.art = state.opening.art || "alley";
  window.vaelCreator?.render(state);
  dmBoard?.render(state);
  dmReference?.render(state);
  if (!currentScene()) sceneId = state.scenes[0]?.id;
  const scene = currentScene();
  if (!scene) {
    roomMic.setRoom(null, false);
    roomVoice.setRoom(null, false);
    table.hidden = true;
    status.textContent = "Bu oturumda sana açık bir sahne yok.";
    return;
  }

  roomMic.setRoom(seatOf(state) + "/" + scene.id, connected, seatOf(state));
  // Tek kişilik masada ve özel sahnede sözü zaten yalnız DM duyar.
  const shared = state.ai_dm && !state.solo && state.player !== "dm" && state.seats?.length > 1;
  roomMic.showDmOnly?.(Boolean(shared && scene.id === "alley"));
  roomVoice.setRoom(seatOf(state) + "/" + scene.id, connected);
  const tabs = byId("scene-tabs");
  const sceneList = state.scenes.map(item => item.id).join(",");
  if (tabs.dataset.sceneList !== sceneList || tabs.childElementCount === 0) {
    tabs.dataset.sceneList = sceneList;
    tabs.replaceChildren(...state.scenes.map(item => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = item.id === "alley" ? "Ortak masa" : "Özel sahne";
      if (item.id !== "alley") {
        const only = document.createElement("span");
        only.className = "tab-note";
        only.textContent = "· Yalnız sen";
        button.append(only);
      }
      button.dataset.scene = item.id;
      button.addEventListener("click", () => { sceneId = item.id; render(); });
      return button;
    }));
  }
  for (const button of tabs.children) {
    button.setAttribute("aria-pressed", String(button.dataset.scene === sceneId));
    button.disabled = busy;
  }

  byId("role").textContent = scene.id === "alley" ? "Ortak sahne" : "Yalnız sen ve DM";
  const sceneName = scene.vision?.name || scene.title;
  if (byId("scene-title").textContent !== sceneName) {
    byId("scene-title").textContent = sceneName;
    reveal(byId("scene"));
  }
  byId("scene").dataset.scene = scene.id;
  // Açılış konuşması sürerken ilk sahne arkada bekler: metni ve sesi konuşma bitince baştan gelir.
  const intro = Boolean(window.roomIntro?.render(state, scene, scenePath(scene), startStory)
    || window.roomSelves?.render(state, scene, async (path, body) => { await request(path, body); await refresh(); }, startStory)
    || window.roomShots?.gather(state, scene, scenePath(scene), render));
  // Yolda geçilen yerin resmi (shot) sahnenin kendi resminin önündedir; buluşma sürerken resmi sahne seçer.
  const shot = scene.gathering?.live ? null : scene.shot;
  const sceneArt = scene.id === "alley" ? shot?.art || scene.art || state.opening?.art || "alley" : "";
  byId("scene").dataset.art = sceneArt;
  window.roomShots?.show(sceneArt);
  byId("scene-land").hidden = scene.id !== "alley" || !state.opening;
  byId("scene-land").textContent = state.opening ? (shot?.name || scene.place || state.opening.place) + " · " + (scene.land || state.opening.land) : "";
  const latestNarration = (scene.messages || []).findLast(message => message.author === "dm");
  // Oyuncunun sözünden sonra gelen bütün DM satırları: cevap, ardından sahnedeki gelişme.
  const narrationText = roomVoice.block(scene.messages).map(message => message.text).join("\n\n") || "DM anlatımı burada görünecek.";
  const shown = byId("scene-narration").dataset.raw;
  if (shown !== narrationText) {
    // Epik metin: paragraflar, yumuşak vurgu, kelime kelime belirme (atlanabilir).
    if (window.roomProse) window.roomProse.render(byId("scene-narration"), narrationText, {
      animate: !proseInstant && !narrationText.startsWith(shown + "\n\n"),  // okunan cevap baştan belirmez, devamı eklenir
      onStart: () => { byId("prose-skip").hidden = false; },
      onDone: () => { byId("prose-skip").hidden = true; },
    });
    else { byId("scene-narration").textContent = narrationText; reveal(byId("scene-narration")); }
    byId("scene-narration").dataset.raw = narrationText;
  }
  byId("scene-narration").classList.toggle("is-own", Boolean(latestNarration?.own));
  window.roomStage?.render(scene, state.player);
  if (!intro) window.roomFaces?.render(scene);
  for (const button of document.querySelectorAll("#table [data-open-map]")) button.hidden = Boolean(scene.map_off);
  window.roomAmbience?.render(scene, window.roomShots?.telling || sceneArt, !byId("lobby-panel").hidden);
  visionScreen()?.render(scene, state.player);
  window.roomMinimap?.render(byId("lobby-panel").hidden ? scene.map : null);
  // Açılış konuşması sürerken haber bekler; konuşma bitince, o sırada duyulan yerlerle birlikte gelir.
  if (!intro && byId("lobby-panel").hidden) window.roomMinimap?.news(scene.known, (state.local_room?.id || "fixed") + "/" + state.player);
  renderFoe();
  byId("hp").hidden = !scene.target_fallen;
  byId("hp").textContent = scene.target_fallen ? (scene.id === "alley" ? (state.opening?.enemy || "Rakip") + " yerde" : "Hedef yerde") : "";
  byId("table-label").textContent = state.player === "dm" ? "Sahneyi anlat ya da bir karakteri konuştur" : "Ne yapıyorsun?";
  byId("table-send").disabled = !connected || busy;
  byId("table-form").hidden = Boolean(state.ai_dm && state.player !== "dm");
  const adventureStatus = byId("adventure-status");
  const worldClock = byId("world-clock");
  worldClock.hidden = !scene.adventure;
  worldClock.textContent = scene.adventure ? elapsedText(scene.adventure.world_minute) : "";
  const advanceWorld = byId("advance-world");
  advanceWorld.hidden = !(scene.adventure?.closed && (state.player === "dm" || state.local_room?.seat === "onur"));
  advanceWorld.disabled = !connected || busy;
  const rules = scene.rules;
  const tableRules = rules ?? state.scenes.find(item => item.id === "alley")?.rules;
  renderParty(tableRules, besideYou(scene));
  renderPack(tableRules);
  renderLocalTable(scene);
  renderSpeaker();
  const gameMaster = state.player === "dm" || state.local_room?.seat === "onur";
  const rulesPanel = byId("rules-controls");
  rulesPanel.hidden = !rules;
  byId("rules-start").hidden = !rules || !gameMaster || rules.combat || scene.target_fallen
    || rules.foe === "opponent_bandit" || scene.adventure?.closed;
  byId("rules-offer").hidden = !rules || !gameMaster;
  byId("dm-tools").hidden = !rules || !gameMaster;
  byId("rules-check").hidden = !rules?.check;
  const checkText = rules?.check_label ? rules.check_label + " zarını at" : "Zarını at";
  if (byId("rules-check").textContent !== checkText) byId("rules-check").textContent = checkText;
  // Oyuncunun kendi isteğiyle açılan zar geri alınabilir; DM'in istediği zar kalır.
  byId("rules-check-cancel").hidden = !rules?.check_cancellable;
  const turnForm = byId("rules-action");
  const formWasHidden = turnForm.hidden;
  turnForm.hidden = !(rules?.combat && rules.turn === state.player);
  const actorName = Object.fromEntries((state.seats || []).map(seat => [seat.id, seat.label]));
  const condition = !rules ? "" : rules.dead ? "Ölü" : rules.stable ? "Baygın, ölüm tehlikesi geçti"
    : rules.own_hp === 0 ? "Baygın" + (rules.death_saves ? ", ölüm zarları: " + rules.death_saves[0] + "/3 başarı, " + rules.death_saves[1] + "/3 başarısızlık" : "") : rules.prone ? "Yerde" : "";
  byId("rules-rest").hidden = !rules || !gameMaster || rules.combat;
  const locked = busy || !connected || roomMic.holdsFloor;
  window.roomStage?.turn(rules, state.player, formWasHidden, locked);
  window.roomStage?.rolls(intro ? [] : scene.rolls, locked, Boolean(rules?.combat), {
    scope: seatOf(state) + "/" + scene.id,
    reasons: rules?.skill_reasons,
    people: scene.faces?.people,
  });
  const rulesParts = [rules?.combat ? "Sıra " + actorName[rules.turn] : "", condition,
    rules?.enemy_distance ? rules.foe_name + " " + rules.enemy_distance + "." : "",
    rules?.slots ? "Spell slot’un var: güçlü büyü yapabilirsin." : "", rules?.proposed_stakes || ""];
  const rulesText = rulesParts.filter(Boolean).join(" · ");
  if (byId("rules-state").textContent !== rulesText) byId("rules-state").textContent = rulesText;
  if (rules?.check || rules?.combat) rulesPanel.open = true;
  // Bağlantısı kopan oyuncunun sırası: herkes nedenini görür. Kimin, ne zaman geçebileceğini sunucu söyler.
  const stalled = rules?.stalled;
  byId("turn-stalled").hidden = !stalled;
  if (stalled) {
    const name = rules.party.find(member => member.id === stalled.player)?.name || actorName[stalled.player];
    const text = name + " bağlı değil, savaş onun sırasını bekliyor.";
    if (byId("turn-stalled-text").textContent !== text) byId("turn-stalled-text").textContent = text;
    const skip = byId("turn-skip");
    skip.hidden = !stalled.can_skip;
    skip.disabled = busy || roomMic.holdsFloor || !connected || stalled.wait > 0;
    skip.textContent = stalled.wait > 0 ? "Sırayı geç (" + stalled.wait + " sn)" : "Sırayı geç";
  }
  // Sahnenin sonu anlatımda zaten okunur; altında aynı metin ikinci kez durmaz.
  adventureStatus.hidden = !scene.adventure
    || (scene.messages || []).some(message => message.author === "dm" && message.text.includes(scene.adventure.message));
  if (adventureStatus.textContent !== (scene.adventure?.message || "")) {
    adventureStatus.textContent = scene.adventure?.message || "";
  }
  const adventureCheck = byId("adventure-check");
  adventureCheck.hidden = rules?.combat || !scene.adventure?.check_action;
  adventureCheck.disabled = !connected || busy;
  adventureCheck.textContent = scene.adventure?.confirm ? "Bu hamleyi onayla" : "Riskli hamlenin zarını at";
  const log = byId("table-messages");
  const lastLine = scene.id + "/" + (scene.messages?.at(-1)?.id ?? 0);
  const freshLine = log.dataset.last !== lastLine;
  log.dataset.last = lastLine;
  const readPosition = log.scrollTop;
  const spoken = scene.intro ? [{author: "dm", speaker: "DM", text: scene.intro.paragraphs.join(" ")}] : [];
  for (const person of scene.selves?.people || []) if (person.text) spoken.push({speaker: person.name, text: person.text});
  log.replaceChildren(...[...spoken, ...(scene.messages || [])].map(message => {
    const item = document.createElement("li");
    if (message.author === "dm") item.className = "is-dm";
    const who = document.createElement("strong");
    who.textContent = message.speaker;
    item.append(who, " " + message.text);
    return item;
  }));
  // Yeni söz gelince en alta iner; oyuncu yukarıyı okurken yerinde kalır.
  log.scrollTop = freshLine ? log.scrollHeight : readPosition;
  renderOoc(scene);
  // Repeated renders used to re-enter readMessages and nudge the message cursor;
  // only a real message or floor change should reach the voice layer.
  // "Başla" açılış satırını yerinde yeniden yazar: kimlik aynı kalır, metin ve ses parçaları değişir.
  const newest = scene.messages?.at(-1);
  const voiceSignature = [seatOf(state), scene.id, newest?.id ?? 0, scene.voice_floor?.token ?? "", newest?.text ?? ""].join("/");
  if (!intro && voiceSignature !== voiceRead) {
    voiceRead = voiceSignature;
    roomVoice.readMessages(scenePath(scene), scene.messages || [], scene.voice_floor, scene.narration_parts);
  }
  byId("turn").textContent = rules?.dying ? "Baygınsın. Ölüm zarını at." : rules?.strike ? "Saldırın hazır. Zarını at." : scene.can_attack ? "DM saldırıyı onayladı. Saldırı zarını atabilirsin."
    : hearingLine(scene);
  const initiativeLine = byId("initiative-line");
  const initiative = scene.initiative;
  const narration = initiative ? initiative.speaker + " · " + initiative.message : "";
  if (initiativeLine.textContent !== narration) initiativeLine.textContent = narration;
  initiativeLine.hidden = !initiative;
  const pending = sessionStorage.getItem(pendingKey(scene));
  const canStrike = scene.can_attack || Boolean(rules?.strike);
  attackButton.hidden = !canStrike && !pending;
  attackButton.disabled = busy || roomMic.holdsFloor || !connected || (!canStrike && !pending);
  attackButton.textContent = pending ? "Zar isteğini yeniden gönder" : rules?.dying ? "Ölüm zarını at" : "Saldırı zarını at";
  const dice = byId("dice-panel");
  const ownTurn = Boolean(rules?.combat && rules.turn === state.player);
  const actionable = !attackButton.hidden || !adventureCheck.hidden || Boolean(rules?.check)
    || ownTurn;
  const diceCue = actionable ? scene.id + "/" + [
    pending, scene.can_attack, rules?.strike, rules?.strike && rules.strike_calls, scene.adventure?.check_action, rules?.check, rules?.round, rules?.turn,
  ].join("/") : "";
  const freshCue = Boolean(diceCue) && dice.dataset.cue !== diceCue;
  if (freshCue && !roomDice) {
    // Sinematik zar varken yan panel kendiliğinden açılmaz (elle açılabilir); yalnız zar penceresi yoksa yedek olarak açılır.
    const more = dice.closest("#more-panels");
    if (more) more.open = true;
    dice.open = true;
  }
  // Savaşta sırası gelen oyuncunun hamle formu yalnız bu panelde: her yeni sırada bir kez açılır.
  const turnCue = ownTurn ? scene.id + "/" + rules.round : "";
  if (turnCue && dice.dataset.turnCue !== turnCue) {
    const more = dice.closest("#more-panels");
    if (more) more.open = true;
    dice.open = true;
  }
  dice.dataset.turnCue = turnCue;
  // DM zar isteyince sinematik zar kendiliğinden açılır; oyuncu kapatırsa aynı istek için yeniden açılmaz.
  const diceKind = ["death", "strike", "attack", "adventure", "rules"].find(diceReady);
  // İstek başka bir sekmede çözüldüyse atılmamış zar ekranda asılı kalmaz.
  if (!actionable && roomDice?.phase?.() === "idle") roomDice.close();
  const diceBusy = Boolean(roomDice?.isOpen());
  // DM yanıtı beklenirken (busy) ya da mikrofon açıkken zar açılamaz; istek o zaman
  // tüketilmez ki engel kalkınca pencere yine kendiliğinden açılsın.
  const canOpen = freshCue && !diceBusy && roomDice && diceKind;
  if (!freshCue || canOpen || !roomDice) dice.dataset.cue = diceCue;
  if (canOpen) {
    const asked = diceKind === "rules" && rules?.check_cancellable;
    if (diceKind === "strike" || diceKind === "death") attackButton.click();
    else rollDie(diceKind, asked ? "İstediğin zar hazır. Fırlat ya da vazgeç."
      : "Sürükleyip fırlat ya da düğmeye bas.");
  }
  byId("dice-ready").hidden = !actionable;


  // Bir hamlenin sonucu, oyuncu yeni bir söz söyleyince satırdan çekilir; bekleyen onay kalır.
  const lastSaid = (scene.messages || []).findLast(item => item.author === state.player)?.id ?? 0;
  const reply = replies.get(scene.id);
  if (reply) reply.after ??= lastSaid;
  if (reply && !reply.token && reply.after !== lastSaid) reply.message = "";
  const dmReply = byId("dm-reply");
  const message = reply?.message || "";
  if (dmReply.textContent !== message) dmReply.textContent = message;
  dmReply.hidden = [narrationText, ...(scene.messages || []).slice(-6).map(item => item.text)].some(text => text.includes(message));  // aynı cümle sütunda duruyorsa iki kez yazılmaz
  byId("decision").hidden = !reply?.token;
  for (const id of ["utterance-text", "channel", "speak", "confirm-attack", "cancel-attack"]) {
    byId(id).disabled = busy || roomMic.holdsFloor || !connected;
  }
  const lastEvent = scene.events.at(-1);
  const cueScope = seatOf(state) + "/" + scene.id;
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

let renderOwed = false;
/* Üst üste üç okuma sunucuya ulaşamazsa düğmelerin üstünde yazar; yoksa oyuncu yalnız sönük düğmeler görür. */
let lostReads = 0;
async function refresh(quiet = false) {
  const current = ++revision;
  // Araya giren sessiz okuma, çizilmesi gereken bir ekranı "değişmedi" diye atlamasın: düğmeler kilitli kalırdı.
  if (!quiet) renderOwed = true;
  const before = connected ? state : null;
  const previousSeat = seatOf(state);
  try {
    const result = await request("/api/state");
    if (lostReads > 2) byId("turn-status").textContent = "Bağlantı geri geldi.";
    lostReads = 0;
    if (current !== revision) {
      stateTag = null;  // bu yanıt ekrana hiç gelmedi; sonraki okuma tam gelsin
      return false;
    }
    if (quiet && !renderOwed && result === before) return true;
    state = result;
    connected = true;
    // Atılmış ama cevabı yolda kaybolmuş zarın anahtarı sonraki zara kalmaz.
    for (const scene of state.scenes || []) {
      if (scene.rules && !scene.rules.check) try { sessionStorage.removeItem(rulesKey(scene, "check", {})); } catch { /* Private mode. */ }
    }
  } catch (error) {
    if (current !== revision) return false;
    connected = false;
    if (error.offline && ++lostReads > 2) byId("turn-status").textContent = error.message;
    if (error.status === 401) state = null;
  }
  if (previousSeat && state && previousSeat !== seatOf(state) && previousSeat.split("/")[0] === seatOf(state).split("/")[0]) {
    // Another tab of this browser took a different seat at the same table: one cookie,
    // one seat. Half-swapping the page into the other seat left stale forms behind, so
    // the page starts over as that seat and says why.
    try { sessionStorage.setItem("vaelthar:seat-switched", "1"); } catch { /* Private mode. */ }
    location.reload();
    return false;
  }
  if (previousSeat && previousSeat !== seatOf(state)) {
    // Another tab changed the session cookie, or this session expired.
    seatConflict = null;
    byId("seat-conflict").hidden = true;
    const previousSocket = ws;
    ws = null;
    wsReady = false;
    previousSocket?.close();
    roomVoice.setRoom(null, false);
    roomVoice.setWsConnected?.(false);
    replies.clear();
    oocSeen.clear();
    voiceRead = "";
    byId("friend-code").value = "";
    byId("resume-code").value = "";
    byId("scene-narration").textContent = "";
    delete byId("scene-narration").dataset.raw;
    renderOoc(null);
    failedTableMessage = failedUtterance = null;
    byId("table-input").value = "";
    byId("turn-status").textContent = "";
    if (state) connectWs();
  }
  renderOwed = false;
  render();
  return connected;
}


/* Zar istekleri: asıl istek hep sunucuya gider ve sonucu sunucu belirler. Sinematik
   zar penceresi (room-dice.js) yalnız bu cevabı gösterir; yoksa istek doğrudan atılır. */
let visionLayer;
/* Hayal gücü ekranı yalnız gösterir; nereye gidileceğini oyuncu kendi sözüyle söyler. */
function visionScreen() {
  const behind = document.querySelector?.(".scene-canvas");
  if (visionLayer === undefined) visionLayer = window.roomVision && behind ? window.roomVision.create(behind, byId("table")) : null;
  return visionLayer;
}

const roomDice = window.createDice ? window.createDice(document, window) : null;

async function attackRequest() {
  const scene = currentScene();
  const key = pendingKey(scene);
  const requestKey = sessionStorage.getItem(key) || crypto.randomUUID();
  sessionStorage.setItem(key, requestKey);
  busy = true;
  ++revision;
  status.textContent = "";
  render();
  let outcome = null;
  try {
    outcome = await request("/api/scenes/" + encodeURIComponent(scene.id) + "/attack", { request_key: requestKey });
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
    if (!failedTableMessage) flushSpoken();  // başarısız hamle önce yeniden denenir
  }
  return outcome;
}

/* talk() sonucu yutar; sinematik zar için cevabı yakalar. */
async function captured(operation) {
  let answer = null;
  await talk(async scene => { answer = await operation(scene); return answer; });
  return answer;
}
function adventureRequest() {
  const scene = currentScene();
  const action = scene?.adventure?.check_action;
  if (!action || busy) return Promise.resolve(null);
  return captured(() => request(scenePath(scene) + "/adventure-check", {
    action_id: action, request_key: "adventure-" + action,
  }));
}

const DICE = {
  strike: { title: () => currentScene()?.rules?.strike_with || "Saldırı zarı", run: () => rulesSend("strike") },
  death: { title: "Ölüm zarı", run: () => rulesSend("strike") },
  attack: { title: "Saldırı zarı", run: () => attackRequest() },
  adventure: { title: "Riskli hamle", run: () => adventureRequest() },
  rules: { title: () => currentScene()?.rules?.check_label || "Kader zarı", run: () => rulesSend("check") },
};
function diceReady(kind) {
  if (busy || !connected || roomMic.holdsFloor) return false;
  if (kind === "strike" || kind === "death") return Boolean(currentScene()?.rules?.strike) && Boolean(currentScene().rules.dying) === (kind === "death");
  if (kind === "attack") return !attackButton.hidden && !attackButton.disabled;
  if (kind === "adventure") return !byId("adventure-check").hidden && !byId("adventure-check").disabled;
  return !byId("rules-check").hidden;
}
function rollDie(kind, hint, run = DICE[kind].run, named = "") {
  const entry = DICE[kind];
  if (!roomDice) return run();
  const title = named || (typeof entry.title === "function" ? entry.title() : entry.title);
  const own = kind === "strike" || kind === "attack" || (kind === "rules" && currentScene()?.rules?.check_cancellable);
  // Zar havadayken düşman düşse de arkadaki yüz değişmez.
  const foeArt = document.body?.style?.getPropertyValue?.("--foe-art") || "";
  const stage = byId("dice-stage");
  stage?.style?.setProperty?.("--dice-art", foeArt);
  stage?.classList?.toggle("has-foe", Boolean(foeArt));
  return roomDice.offer({ kind, heavy: Boolean(currentScene()?.vision), title, hint, kicker: kind === "death" ? "Hayatla ölüm arasında" : own ? "Senin hamlen" + (kind === "strike" ? " · " + currentScene().rules.foe_name : "") : "DM zar istedi", run, opener: document.activeElement,
    parts: kind === "rules" ? currentScene()?.rules?.check_parts : null }).finally(() => {
    renderFoe();
    // Pencere açıkken gelen yeni zar isteği (sıradaki ölüm zarı, ikinci vuruş) kapanınca açılır.
    try { render(); } catch { /* Sahne kapandı. */ }
  });
}

attackButton.addEventListener("click", () => {
  if (attackButton.disabled || busy) return;
  if (currentScene()?.rules?.dying) rollDie("death", "10 ve üstü başarı. Üç başarıda ölüm tehlikesi geçer, üç başarısızlıkta karakterin ölür.");
  else if (currentScene()?.rules?.strike) rollDie("strike", "Saldırın hazır. Zarı fırlat.");
  else rollDie("attack");
});

byId("adventure-check").addEventListener("click", () => {
  if (!byId("adventure-check").disabled && !busy) rollDie("adventure");
});

/* Cevabı kaybolan hamlenin anahtarı yalnız aynı sırada yeniden kullanılır; yoksa sonraki zar eskisinin
   sonucunu gösterirdi. */
function rulesKey(scene, path, body) {
  return "rules-" + JSON.stringify([state.player, scene.id, path, body, scene.rules?.round, scene.rules?.turn]);
}
async function rulesSend(path, body = {}) {
  const scene = currentScene();
  if (!scene || busy) return;
  const signature = rulesKey(scene, path, body);
  const key = sessionStorage.getItem(signature) || crypto.randomUUID();
  return captured(async () => {
    sessionStorage.setItem(signature, key);
    const result = await request(scenePath(scene) + "/rules/" + path, { request_key: key, ...body });
    sessionStorage.removeItem(signature);
    return { kind: "success", message: result.text, success: result.success, roll: result.roll };
  });
}
byId("rules-start").addEventListener("submit", event => {
  event.preventDefault();
  rulesSend("start", { distance: Number(new FormData(event.currentTarget).get("distance")) });
});
byId("rules-check").addEventListener("click", () => rollDie("rules"));
byId("rules-check-cancel").addEventListener("click", () => rulesSend("check/cancel"));
byId("turn-skip").addEventListener("click", () => {
  const stalled = currentScene()?.rules?.stalled;
  if (stalled) rulesSend("skip", { player: stalled.player, round: stalled.round });
});
byId("rules-rest").addEventListener("click", () => rulesSend("rest"));
byId("rules-offer").addEventListener("submit", event => {
  event.preventDefault();
  const fields = new FormData(event.currentTarget);
  rulesSend("offer", {
    player: fields.get("player"), ability: fields.get("ability"), dc: Number(fields.get("dc")),
    skill: fields.get("skill") || null, save: fields.has("save"),
    proficient: fields.has("proficient"), advantage: fields.has("advantage"), disadvantage: fields.has("disadvantage"),
    stakes: fields.get("stakes"), success: fields.get("success"), failure: fields.get("failure"),
  });
});
/* Aksiyon tuşu: tuşun sözü masaya oyuncunun kendi sözü olarak gider; mikrofonla söylemekle aynı yoldur. */
function speakMove(text, intent = {}) {
  if (busy || !connected || roomMic.holdsFloor) return;
  roomVoice.unlock?.();
  // Yazma kutusundaki yarım cümleye dokunulmaz.
  sendTableTurn(text, { channel: "character", ...intent }, { value: "" });
}
window.roomStage?.onSpeak(speakMove);
byId("rules-action").addEventListener("submit", event => {
  event.preventDefault();
  const fields = new FormData(event.currentTarget);
  const action = fields.get("action");
  const move = currentScene()?.rules?.moves?.find(item => item.id === action);
  if (!move) return;
  const target = fields.get("target") || "";
  const say = move.to?.find(one => one.id === target)?.say || move.say;
  if (say && state.ai_dm) return speakMove(say);
  // Yürümek ölçü ister; DM'i olmayan masada da hamleyi doğrudan kural motoru işler.
  const send = () => rulesSend("action", {
    action: action === "hit_run" ? "attack" : action,
    feet: action === "move" ? Number(fields.get("feet")) : null,
    target: move.to ? target || null : null,
  });
  if (["attack", "hit_run", "fire_bolt", "eldritch_blast", "reckless", "divine_smite", "scorching_ray", "quickened_spell", "guiding_bolt"].includes(action)) rollDie("strike", "Saldırın hazır. Zarı fırlat.", send, action === "attack" ? "Saldırı zarı" : move.label);
  else if (action === "death_save" && diceReady("death")) attackButton.click();
  else send();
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
  if (!scene || !connected || busy) return;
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
    if (!failedTableMessage) flushSpoken();  // başarısız hamle önce yeniden denenir
  }
}

byId("utterance-form").addEventListener("submit", event => {
  event.preventDefault();
  roomVoice.unlock?.();
  const text = byId("utterance-text").value.trim();
  if (!text) return;
  if (state?.ai_dm && !roomMic.sampleDraft()) {
    sendComposer(text, roomMic.speechDraft(text));
  } else talk(scene => sendUtterance(scene, text, byId("channel").value), true);
});

byId("confirm-attack").addEventListener("click", () => talk(scene =>
  request(scenePath(scene) + "/confirm", { token: replies.get(scene.id).token })));

byId("cancel-attack").addEventListener("click", () => talk(scene =>
  sendUtterance(scene, "Vazgeçtim", "character")));

let failedTableMessage = null;
/* DM'e gönderilen son söz, cevabı gelene kadar sekmede durur: sayfa yenilenirse ya da bağlantı koparsa
   aynı anahtarla yeniden gönderilir. Sunucu aynı sözü iki kez işlemez. */
const RESUME_MS = 120000;
let awaitingDm = null;  // "turn": söz gönderildi, "resume": yenilemeden önceki söz yeniden soruluyor
let resumeChecked = false;
const turnKey = scene => pendingKey(scene).replace("pending", "turn");
function keepTurn(scene, turn) {
  try {
    if (turn) sessionStorage.setItem(turnKey(scene), JSON.stringify({ ...turn, at: Date.now() }));
    else sessionStorage.removeItem(turnKey(scene));
  } catch { /* Private mode. */ }
}
function resumeTurn() {
  if (resumeChecked || busy || !connected || !openGame || !state?.ai_dm) return;
  const scene = currentScene();
  if (!scene) return;
  resumeChecked = true;
  let kept = null;
  try { kept = JSON.parse(sessionStorage.getItem(turnKey(scene))); } catch { /* Private mode. */ }
  if (!kept) return;
  if (!(Date.now() - kept.at < RESUME_MS)) return keepTurn(scene, null);
  const editor = byId("utterance-text");
  if (!editor.value) editor.value = kept.text;  // gönderilemezse metin elde kalsın
  failedTableMessage = { signature: turnSignature(scene, kept.text, kept.speech), key: kept.key };
  sendTableTurn(kept.text, kept.speech, editor, "", false, "resume");
}
/* "Yalnız DM" işareti imzaya girmez: düğmesi değişmiş yeniden gönderme de aynı sözdür, ikinci kez yazılmaz. */
const turnSignature = (scene, text, { dm_only, ...speech }) => JSON.stringify([state.player, scene.id, text, speech]);
/* Masa dışı seçiliyken yazı kutusu bunu söyler: hamle sanılan söz sessizce OOC'ye gitmesin. */
function showChannel() {
  const outside = byId("channel").value === "table";
  byId("utterance-text").placeholder = outside ? "Masa dışı söz: hikâyeye girmez" : "Ne yapıyor ya da söylüyorsun?";
  byId("utterance-form").classList?.toggle("is-ooc", outside);
}
byId("channel").addEventListener("change", showChannel);
showChannel();
// A one-line note on the main stage. The table log is in a drawer, so an off-table
// message that only reached the log looked like it had been dropped.
let stageNoteTimer = null;
function stageNote(text) {
  const note = byId("stage-note");
  if (!note) return;
  clearTimeout(stageNoteTimer);
  note.textContent = text;
  note.hidden = false;
  stageNoteTimer = setTimeout(() => { note.hidden = true; note.textContent = ""; }, 4500);
}

// Opening the panel clears its unread badge; render() recomputes the count.
byId("ooc-panel").addEventListener("toggle", render);

function sendComposer(text, spoken) {
  // The channel field is authoritative on the server; the old "OOC " text prefix is
  // gone so the panel shows the sentence the player actually wrote.
  const outside = byId("channel").value === "table";
  return sendTableTurn(text, { channel: outside ? "table" : "character",
                               ...(spoken ? { spoken: true, alternatives: roomMic.alternativesFor(text) } : {}),
                               dm_only: Boolean(roomMic.draftDmOnly) },
                       byId("utterance-text"), "");
}

// A provider outage (Gemini 503) is retried once by the page itself after the
// server's Retry-After. The room stays usable while it waits: busy is released and
// a newer turn, a scene change or a manual resend cancels the automatic one.
let providerRetryTimer = null;

function scheduleProviderRetry(seconds, signature, sceneKey, run) {
  clearTimeout(providerRetryTimer);
  providerRetryTimer = setTimeout(() => {
    providerRetryTimer = null;
    if (busy || failedTableMessage?.signature !== signature || currentScene()?.id !== sceneKey) return;
    run();
  }, Math.min(seconds, 30) * 1000);
}

async function sendTableTurn(text, speech = {}, input = byId("table-input"), prefix = "", autoRetry = false, waiting = "turn") {
  const scene = currentScene();
  if (!scene || !text || busy || !connected) return;
  clearTimeout(providerRetryTimer);
  providerRetryTimer = null;
  // Düğme açıkken hiçbir söz herkese açık gitmez; özel başlayan söz düğme kapansa da özel kalır.
  speech = { ...speech, dm_only: Boolean(speech.dm_only || roomMic.dmOnly) };
  const signature = turnSignature(scene, prefix + text, speech);
  const key = failedTableMessage?.signature === signature ? failedTableMessage.key : crypto.randomUUID();
  const feedback = byId("turn-status");
  busy = true;
  ++revision;
  awaitingDm = waiting;
  if (!prefix) keepTurn(scene, { key, text, speech });
  feedback.textContent = "DM cevap veriyor…";
  document.body?.classList?.add("dm-thinking");
  window.roomAmbience?.thinking(true);
  render();
  try {
    const result = await request(scenePath(scene) + "/table", { text: prefix + text, request_key: key, ...speech });
    failedTableMessage = null;
    keepTurn(scene, null);
    if (input.value.trim() === text) input.value = "";
    if (input.id === "utterance-text") roomMic.clearDraft();
    const alone = Boolean(result.dm_only);   // sunucudaki kayıt: ilk denemesi açık giden söz özel olmaz
    if (speech.dm_only && !alone && result.kind !== "ignored" && result.kind !== "stopped") {
      feedback.textContent = "Bu söz ilk gönderildiğinde “Yalnız DM” kapalıydı; yanındakiler de gördü.";
      stageNote(feedback.textContent);
    } else if (result.dm_note) {
      // The DM answered from a canned fallback (or repeated itself): say so instead of
      // letting the table think the line was a real reply.
      feedback.textContent = result.dm_note;
      stageNote(result.dm_note);
    } else if (result.outside) {
      // Stored in the off-table channel, out of the story box, so the screen has to
      // say where it went and that the DM will not narrate it.
      feedback.textContent = alone ? "Masa dışı sözün yalnız DM’e gitti." : "Masa dışı sohbete eklendi.";
      stageNote(alone ? "Masa dışı sözün yalnız DM’e gitti, hikâye değişmedi."
        : "Masa dışı sohbete eklendi, hikâye değişmedi. Oyuna söylediysen bir daha söyle.");
    } else {
      feedback.textContent = result.message
        || (result.kind === "ignored" ? "DM’e gönderilmedi."
          : alone ? "Sözün yalnız DM’e gitti." : "Mesaj masaya ulaştı.");
      if (result.kind === "ignored" && result.message) stageNote(result.message);
    }
    if (result.roll_note) {
      // Zar açılamadı (aynı zar tekrarı, bekleyen başka zar, sıra değil): nedeni söylenir.
      feedback.textContent = result.roll_note;
      stageNote(result.roll_note);
    }
    status.textContent = "";
  } catch (error) {
    failedTableMessage = { signature, key };
    if (speech.dm_only && input.id === "utterance-text" && input.value) roomMic.holdDraft();
    if (error.status && error.status < 500) keepTurn(scene, null);
    feedback.textContent = error.status ? error.message : "DM'den zamanında cevap gelmedi. Bağlantını kontrol et ve aynı metni yeniden gönder.";
    // The status line sits under the dock; say it on the stage too, where the eye is.
    stageNote(feedback.textContent);
    if (error.status === 503 && error.retryAfter && !autoRetry) {
      feedback.textContent = "DM’in cevabı gecikti. Yazdığın kayıtlı; " + error.retryAfter
        + " saniye sonra kendiliğinden yeniden denenecek.";
      scheduleProviderRetry(error.retryAfter, signature, scene.id,
                            () => sendTableTurn(text, speech, input, prefix, true));
    }
  } finally {
    busy = false;
    awaitingDm = null;
    document.body?.classList?.remove("dm-thinking");
    window.roomAmbience?.thinking(false);
    try { await refresh(); } catch { render(); }
    if (!failedTableMessage) flushSpoken();  // başarısız hamle önce yeniden denenir
  }
}
byId("table-form").addEventListener("submit", event => {
  event.preventDefault();
  sendTableTurn(byId("table-input").value.trim());
});
/* Mikrofon DM cevap hazırlarken de açıktır. O sırada söylenenler kaybolmaz: sıraya girer ve
   DM boşalınca tek hamle olarak gider (kota ve cevap sayısı artmasın diye birleştirilir). */
let spokenQueue = [];
function flushSpoken() {
  if (!spokenQueue.length || busy || !connected || !state) return;
  const { scope, channel, text, toDm, at } = spokenQueue.shift();
  const scene = currentScene();
  if (!scene || pendingKey(scene) !== scope) return flushSpoken();
  const editor = byId("utterance-text");
  if (!editor.value) editor.value = text;  // gönderilemezse metin elde kalsın
  if (state.ai_dm) {
    sendTableTurn(text, { channel: channel === "table" ? "table" : "character", spoken: true,
                          alternatives: roomMic.alternativesFor(text), dm_only: toDm || Boolean(roomMic.dmSince?.(at)) }, editor);
  } else {
    talk(target => sendUtterance(target, text, channel), true);
  }
}
window.addEventListener("room-mic-final", event => {
  const scene = currentScene();
  if (!scene) return;
  if (window.roomSelves?.hear(event.detail)) {
    if (byId("utterance-text").value === event.detail) byId("utterance-text").value = "";
    return;
  }
  const scope = pendingKey(scene);
  const channel = byId("channel").value;
  // Yalnız DM'e söylenen söz herkese açık sözle birleşmez; ikisi kendi işaretiyle ayrı gider.
  const toDm = Boolean(roomMic.privateFor?.(event.detail));
  const last = spokenQueue.at(-1);
  const joins = last?.scope === scope && last.channel === channel && last.toDm === toDm;
  const waiting = joins ? last.text + " " : "";
  if ((waiting + event.detail).length > 400) {
    stageNote("Sıradaki sözün çok uzadı; son cümle eklenmedi. DM'in cevabını bekle.");
    return;
  }
  if (joins) spokenQueue.pop();
  spokenQueue.push({ scope, channel, text: waiting + event.detail, toDm, at: joins ? last.at : Date.now() });
  if (busy) {
    const editor = byId("utterance-text");
    if (editor.value === event.detail) editor.value = "";
    stageNote("Sözün sırada: " + spokenQueue.at(-1).text);
  }
  flushSpoken();
});
// Oyuncu "DM dur" dedi: aynı yerdeki öbür cihazlarda da DM susar.
window.addEventListener("room-mic-floor", () => {
  const scene = currentScene();
  if (!scene || !connected) return;
  // Açılış konuşması mesaj listesinde değildir; o sürerken söylenen "DM dur" onu da keser.
  const through = Math.max(scene.messages?.at(-1)?.id ?? 0, scene.intro?.id ?? 0);
  const scope = pendingKey(scene);
  const alone = roomMic.dmOnly ? "&dm_only=true" : "";   // özel "DM dur" arkadaşın sesini kesmez
  request(scenePath(scene) + "/voice-floor?through=" + through + alone, {}).catch(() => {
    if (currentScene() && pendingKey(currentScene()) === scope) {
      byId("turn-status").textContent = "Diğer cihazlarda sesin kesildiği doğrulanamadı.";
    }
  });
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

/* Sunucu, masada biri konuşurken DM'e söz vermez: konuşma başlayınca, uzadıkça ve bitince haber verilir. */
let speakingSent = 0;
window.setInterval?.(() => {
  const on = Boolean(window.roomMic?.speaking);
  if (!wsReady || ws?.readyState !== 1) { speakingSent = 0; return; }
  if (on ? Date.now() - speakingSent < 2000 : !speakingSent) return;
  speakingSent = on ? Date.now() : 0;
  try { ws.send(JSON.stringify({ type: "speaking", on })); } catch { /* Bağlantı kapanıyor. */ }
}, 200);

/* Aynı sekme (yenilense de) kopan bağlantısının yerini hemen alır; başka sekme alamaz. */
let tabId = "";
try {
  tabId = sessionStorage.getItem("vaelthar:tab") || crypto.randomUUID();
  sessionStorage.setItem("vaelthar:tab", tabId);
} catch { /* Private mode. */ }

/* Koltuk başka yerde açıkken bekler; orası kapanınca sayfa yenilenmeden masaya döner. */
function watchSeat(seat) {
  setTimeout(async () => {
    if (seatConflict !== seat) return;
    let free = false;
    try { free = (await request("/api/seat-live")).occupied === false; } catch { /* Bağlantı yok; sonra yine bakılır. */ }
    if (seatConflict !== seat) return;
    if (!free) return watchSeat(seat);
    seatConflict = null;
    byId("seat-conflict").hidden = true;
    await refresh();
    connectWs();
  }, 5000);
}

function connectWs() {
  if (typeof WebSocket !== "function" || ws || wsTimer || !state || seatConflict === seatOf(state)) return;
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  try {
    const socket = new WebSocket(proto + "//" + location.host + "/api/ws" + (tabId ? "?tab=" + tabId : ""));
    const openingSeat = seatOf(state);
    let opened = false;
    ws = socket;
    socket.addEventListener("open", () => {
      if (ws !== socket) return;
      opened = true;
      wsReady = true;
      wsDelay = 1000;
      roomVoice.setWsConnected?.(true);
      syncNarrationDemand();
      if (state && !busy) refresh();
    });
    socket.addEventListener("message", event => {
      if (ws !== socket) return;
      try {
        const msg = JSON.parse(event.data);
        const scene = currentScene();
        if (msg.type === "voice_floor" && scene && msg.scene_id === scene.id) {
          roomVoice.onFloor?.(msg.floor);
        } else if (msg.type === "dm_retry" && scene && msg.scene_id === scene.id
                   && msg.player === state?.player && busy) {
          byId("turn-status").textContent = "DM’in cevabı gecikti, yeniden deneniyor…";
        } else if (msg.type === "dm_queue" && scene && msg.scene_id === scene.id
                   && msg.player === state?.player && awaitingDm === "turn") {
          byId("turn-status").textContent = "DM önce arkadaşının sözünü cevaplıyor. Sözün sırada…";
        } else if (msg.type === "dm_listens" && scene && msg.scene_id === scene.id
                   && msg.player === state?.player && awaitingDm === "turn") {
          byId("turn-status").textContent = "DM masayı dinliyor, hepinize birlikte cevap verecek…";
        } else if (msg.type === "campaign_deleted") {
          // Bu çerçeve silme isteğinin yanıtından önce gelebilir; sayfa değişmeden kod burada da düşer.
          window.vaelForgetTable(state?.local_room?.id);
          location.href = "/";
        } else if ((msg.type === "refresh" || msg.type === "lobby" || msg.type === "seats") && (!busy || awaitingDm)) {
          // DM'i beklerken arkadaşının sözü ve cevabı ekrana gelmeye devam eder.
          refresh();
        }
      } catch { /* Ignore malformed push frames. */ }
    });
    const closed = async event => {
      if (ws !== socket) return;
      let conflict = event?.code === 4409;
      if (!opened && event?.code === 1006) {
        // A failed handshake hides the application close code in Chrome.
        try {
          const probe = await request("/api/seat-live");
          conflict = probe.occupied === true;
        } catch { /* Offline: leave the normal reconnect timer in charge. */ }
        if (ws !== socket || seatOf(state) !== openingSeat) return;
      }
      ws = null;
      wsReady = false;
      roomVoice.setWsConnected?.(false);
      if (conflict) {
        seatConflict = seatOf(state);
        const alert = byId("seat-conflict");
        alert.textContent = "Bu masa başka sekmede veya cihazda açık. Orayı kapatınca burası kendiliğinden devam eder.";
        watchSeat(seatConflict);
        alert.hidden = false;
        roomMic.setRoom(null, false);
        roomVoice.setRoom(null, false);
        journal?.sync(null);
        table.inert = true;
        return;
      }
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

/* Sesleri oyuncu seçmez: anlatıcı sabit, karakter sesleri kişiliğe göre atanır. Burada yalnız
   asıl ses servisi çalışmıyorsa nedeni gösterilir. */
let voiceStatusRead = false;
async function loadVoiceStatus() {
  if (voiceStatusRead || !state) return;
  voiceStatusRead = true;
  try {
    const { engine } = await request("/api/voice/narrator");
    byId("voice-status").textContent = engine?.available === false
      ? "Şu an DM’in yedek sesi çalıyor." : "";
  } catch { /* Bilgi satırı; masayı etkilemez. */ }
}

refresh().then(() => { loadVoiceStatus(); connectWs(); resumeTurn(); });
async function pollRoom() {
  if (state && (!busy || awaitingDm) && !seatConflict) {
    if (!wsReady && !wsTimer) connectWs();
    await refresh(true);
    resumeTurn();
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
  const drawerBody = byId("hud-drawer");
  const BOOK = ["party-panel", "inventory"]; // bu ikisi yan panel değil, sahnenin üstüne açılan kitaptır
  drawer.addEventListener("change", () => drawerBody.classList.remove("is-lone", "is-book"));
  // "Paneller" listesinden seçilince de aynı kitap açılır; telefonda tek yol budur.
  for (const id of BOOK) byId(id).querySelector(":scope > summary").addEventListener("click", event => {
    event.preventDefault();
    nav.querySelector("[data-panel=" + id + "]").click();
  });
  for (const button of document.querySelectorAll("#cap-nav [data-panel], .book-tabs [data-panel]")) {
    button.addEventListener("click", () => {
      const panel = byId(button.dataset.panel);
      if (!panel) return;
      if (panel.hidden) {
        status.textContent = "Bu panel bu sahnede kullanılamıyor.";
        return;
      }
      drawer.checked = true;
      const more = panel.closest("#more-panels");
      if (more) more.open = true;
      panel.open = true;
      // Üst çubuktan gelen oyuncu yalnız istediği bölümü görür; "Paneller" hepsini listeler.
      const book = BOOK.includes(panel.id);
      drawerBody.classList.add("is-lone");
      drawerBody.classList.toggle("is-book", book);
      for (const tab of drawerBody.querySelectorAll(".book-tabs button")) tab.setAttribute("aria-current", String(tab.dataset.panel === panel.id));
      for (const node of drawerBody.querySelectorAll(".is-wanted")) node.classList.remove("is-wanted");
      for (const node of [panel, more]) node?.classList.add("is-wanted");
      drawerBody.scrollTop = 0;
      const summary = book ? drawerBody.querySelector(".book-tabs [aria-current=true]") : panel.querySelector(":scope > summary");
      if (summary) summary.focus({ preventScroll: true });
    });
  }
})();
