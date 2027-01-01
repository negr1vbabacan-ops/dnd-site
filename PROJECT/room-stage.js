/* Sinematik masa ve ana sayfa yolculuğu (görsel katman).
   Masa: sağdaki konuşma sütununda önceki sözler, oyuncunun kendi "iç ses"i ve son sözler durur.
   DM'in son satırını room.js yazar (#scene-narration); buradaki listeler onun üstünü ve altını doldurur.
   İç ses sunucudan yalnız sahibine gelir; bu dosya onu yalnız gösterir. Metin hep textContent ile yazılır. */
(function () {
  const byId = id => document.getElementById(id);
  const PAST = 40;            // sütunda tutulan eski satır; tamamı "Masa akışı" panelinde
  const OUTSIDE = { snow: "hrafnvik", blaze: "marhaal", ash: "hollowspire", forest: "lethariel", rain: "alley" };
  const QUIET_MS = 7000;      // bu kadar dokunulmazsa üst çubuk geri çekilir
  const TELLING_MS = 2500;    // DM konuşurken bu kadar dokunulmazsa ekranda yalnız sahne kalır

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  /* Akışı üçe böler: DM'in son sözünden (`told` satır) öncekiler ve sonrakiler; her fısıltı bağlı olduğu satırın ardında. */
  function split(messages, whispers = [], told = 1) {
    const last = messages.findLastIndex(message => message.author === "dm");
    const heard = id => whispers.filter(item => item.after === id).map(item => ({ ...item, whisper: true }));
    const lay = list => list.flatMap(message => [message, ...heard(message.id)]);
    return {
      past: lay(messages.slice(0, Math.max(0, last + 1 - told))),
      after: last < 0 ? lay(messages) : [...messages.slice(last + 1 - told, last + 1).flatMap(message => heard(message.id)), ...lay(messages.slice(last + 1))],
    };
  }

  /* Paragrafta kimin konuştuğu: repliği paragrafta geçen kişiler, tekrarsız. */
  function speakersIn(text, voices = []) {
    // Tırnaksız cümle anlatımdır: orada yüz göstermek anlatıcıyı o kişi sandırır.
    const quoted = (text.match(/["“«][^"”»]*/g) || []).join("").length;
    if (quoted < text.length * .28) return [];
    const found = voices.filter(voice => text.includes(voice.text));
    return found.filter((voice, index) => found.findIndex(other => other.name === voice.name) === index);
  }

  /* Repliğin üstüne adı, resmi varsa yanına yüzü koyar. */
  function introduce(p, voices) {
    if (p.dataset.speaker) return;
    const people = speakersIn(p.textContent, voices);
    if (!people.length) return;
    p.dataset.speaker = people.map(person => person.name).join(" · ");
    // Ad ve yüz, paragrafın ilk kelimesiyle birlikte belirir.
    p.style.setProperty("--in", p.querySelector(".w")?.style.getPropertyValue("--d") || "0ms");
    const faces = people.filter(person => person.art);
    if (!faces.length) return;
    p.classList.add("has-face");
    p.prepend(...faces.slice(0, 1).map(person => {
      const face = element("img", "voice-face");
      face.src = "/art/" + person.art;
      face.alt = "";
      return face;
    }));
  }

  function narrationLine(text, voices) {
    const item = element("li", "story-dm prose");
    for (const paragraph of window.roomProse.paragraphs(text)) {
      const p = element("p", window.roomProse.kindOf(window.roomProse.segments(paragraph)) === "roll" ? "prose-p is-roll" : "prose-p");
      for (const part of window.roomProse.segments(paragraph)) {
        p.append(part.kind === "plain" ? part.text : element("span", "prose-" + part.kind, part.text));
      }
      introduce(p, voices);
      item.append(p);
    }
    return item;
  }

  function line(entry, player, voices) {
    if (entry.whisper) {
      const item = element("li", "whisper");
      item.append(element("b", "", "Yalnız sen fark ettin · " + entry.skill), " " + entry.text);
      return item;
    }
    if (entry.author === "dm") {
      const told = narrationLine(entry.text, voices[entry.id]);
      told.classList.toggle("is-own", Boolean(entry.own));
      return told;
    }
    const item = element("li", "story-player" + (entry.author === player ? " is-you" : ""));
    item.dataset.seat = entry.author;
    item.classList.toggle("is-own", Boolean(entry.own));
    item.append(element("strong", "", entry.author === player ? "Sen" : entry.speaker), " " + entry.text);
    return item;
  }

  /* Satır satır ekler; değişmeyen satıra dokunmaz ki seçim ve okuma yeri bozulmasın. */
  function fill(list, entries, player, voices) {
    const keys = entries.map(entry => (entry.whisper ? "w" : "m") + entry.id);
    const kept = new Map([...list.children].map(node => [node.dataset.key, node]));
    if (keys.join() === [...kept.keys()].join()) return false;
    list.replaceChildren(...entries.map((entry, index) => {
      const node = kept.get(keys[index]) || line(entry, player, voices);
      node.dataset.key = keys[index];
      return node;
    }));
    return true;
  }

  const seatFace = id => {
    const avatar = byId("party").querySelector('[data-player="' + id + '"] .avatar');
    return avatar ? getComputedStyle(avatar).backgroundImage : "";
  };

  /* Savaşta sahnenin yerini, çizimi olan rakibin kendi sahnesi alır. */
  function setFoeScene(rules) {
    const scene = rules?.combat && rules.foe_art?.scene;
    if (scene) document.body.style.setProperty("--foe-art", "url('/art/" + scene + "')");
    else document.body.style.removeProperty("--foe-art");
    document.body.classList.toggle("has-foe-scene", Boolean(scene));
  }

  /* Hamlenin altındaki bilgi oyuncunun kendi kâğıdındandır; hangi hamlenin iyi olduğunu söylemez (D03, K36). */
  function moveDetails(rules) {
    const sheet = rules.sheet;
    const weapon = sheet && window.roomPack?.contents(sheet, null).find(item => item.kind === "silah");
    return {
      attack: weapon && { art: window.roomPack.artName(weapon), text: weapon.name + " · " + weapon.damage },
      potion: { art: "potion", text: rules.potions + " adet" },
      cure_wounds: { text: rules.slots + " spell slot" },
      dodge: { text: "vurulman zorlaşır" },
      disengage: { text: "güvenle uzaklaş" },
      breath_weapon: { text: (sheet?.breath || 0) + " kullanım" },
      ...Object.fromEntries((rules.powers || []).filter(power => power.left !== null)
        .map(power => [power.id, { text: power.left + (power.id === "lay_on_hands" ? " can" : " kullanım") }])),
    };
  }

  const MOVE_ICONS = {
    fire_bolt: "M12 3c1 4 5 6 5 11a5 5 0 0 1-10 0c0-3 2-4 2-7 1 1 2 2 2 4 1-2 1-5 1-8",
    cure_wounds: "M12 20C5 15 3 11 5 7.5c1.6-2.6 5-2.300 7 .5 2-2.8 5.4-3.1 7-.5 2 3.5 0 7.5-7 12.5M12 9.5v5M9.5 12h5",
    breath_weapon: "M3 12h7M9 8c4-3 8-3 12-2-2 1-3 2-3 3 2 0 3 1 3 3s-1 3-3 3c0 1 1 2 3 3-4 1-8 1-12-2",
    shove: "M4 12h11M11 7l5 5-5 5M20 5v14",
    dodge: "M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6z",
    rage: "M13 2L6 13h5l-1 9 8-12h-5z",
    reckless: "M5 19L17 7M14 5l5 5M5 14l5 5M19 19L9 9",
    martial_arts: "M7 11V7a2 2 0 0 1 4 0V6a2 2 0 0 1 4 0v2a2 2 0 0 1 3 2v4a6 6 0 0 1-6 6h-1a5 5 0 0 1-5-5v-2a2 2 0 0 1 1-2",
    flurry: "M4 8h9M4 12h13M4 16h9M15 5l5 7-5 7",
    sacred_weapon: "M12 2v14M8 12h8M10 20h4M12 16v4M5 5l2 2M19 5l-2 2",
    scorching_ray: "M3 6l18 3M3 12h18M3 18l18-3",
    shatter: "M12 3l3 6 6 1-4 4 1 7-6-4-6 4 1-7-4-4 6-1zM12 8v5l3 3",
    cure_wounds_2: "M12 20C5 15 3 11 5 7.5c1.6-2.6 5-2.300 7 .5 2-2.8 5.4-3.1 7-.5 2 3.5 0 7.5-7 12.5M12 9.5v5M9.5 12h5",
    eldritch_blast: "M2 12h13M15 12l-4-3M15 12l-4 3M18 7l3-2M18 17l3 2M19 12h3M2 9h5M2 15h5",
    divine_smite: "M12 2v13M8 11h8M12 15v5M10 20h4M4 4l3 3M20 4l-3 3M3 10h3M21 10h-3",
    action_surge: "M4 5l7 7-7 7M12 5l7 7-7 7",
    second_wind: "M3 9h11a3 3 0 1 0-3-3M3 13h15a3 3 0 1 1-3 3M3 17h7",
    lay_on_hands: "M7 13V7a1.500 1.500 0 0 1 3 0V5a1.500 1.500 0 0 1 3 0v2a1.500 1.500 0 0 1 3 1v6a5 5 0 0 1-5 5 5 5 0 0 1-5-4l-1-3M19 3v4M17 5h4",
    hunters_mark: "M12 5a7 7 0 1 0 0 14 7 7 0 0 0 0-14M12 2v6M12 16v6M2 12h6M16 12h6",
    bardic_inspiration: "M9 18V6l10-2v12M9 18a3 2.500 0 1 1-6 0 3 2.500 0 0 1 6 0M19 16a3 2.500 0 1 1-6 0 3 2.500 0 0 1 6 0",
    divine_spark: "M12 2v5M12 17v5M2 12h5M17 12h5M12 9l1 2 2 1-2 1-1 2-1-2-2-1 2-1z",
    preserve_life: "M12 20C5 15 3 11 5 7.500c1.600-2.600 5-2.300 7 .5 2-2.800 5.400-3.100 7-.5 2 3.500 0 7.500-7 12.500M12 2v2M4 3l1 2M20 3l-1 2",
    wild_shape: "M4 4l3 5M20 4l-3 5M7 9c-2 5 1 11 5 11s7-6 5-11c-3-2-7-2-10 0M10 13h.01M14 13h.01M11 17h2",
    innate_sorcery: "M12 21c-5 0-7-4-5-8 1 2 2 2 2 2-1-5 2-8 5-12 0 4 5 6 5 11a7 7 0 0 1-7 7",
    quickened_spell: "M3 7h6M2 12h5M3 17h6M14 3c1 4 5 6 5 11a5 5 0 0 1-10 0c0-3 3-5 5-11",
    steady_aim: "M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16M12 11a1 1 0 1 0 0 2 1 1 0 0 0 0-2M12 1v5M12 18v5M1 12h5M18 12h5",
    magic_missile: "M3 6h12l-3-2M15 6l-3 2M5 12h14l-3-2M19 12l-3 2M3 18h12l-3-2M15 18l-3 2",
    guiding_bolt: "M3 21L14 10M17 3l1 3 3 1-3 1-1 3-1-3-3-1 3-1z",
    thunderwave: "M4 8c3 2 3 6 0 8M9 5c5 4 5 10 0 14M14 3c7 5 7 13 0 18",
    help: "M4 12h5M15 12h5M9 8l-5 4 5 4M15 8l5 4-5 4",
    hit_run: "M4 4l9 9M9 15l6-6M20 13v7h-7M20 20l-6-6",
    disengage: "M20 12H7M11 7l-5 5 5 5M20 5v14",
    retreat: "M21 7H9a5 5 0 0 0 0 10h4M13 3L9 7l4 4",
    stand: "M12 20V5M6 11l6-6 6 6",
    move: "M12 3v18M3 12h18M12 3l-3 3M12 3l3 3M12 21l-3-3M12 21l3-3M3 12l3-3M3 12l3 3M21 12l-3-3M21 12l-3 3",
    death_save: "M12 3a7 7 0 0 0-7 7c0 3 1 4 3 5v4h8v-4c2-1 3-2 3-5a7 7 0 0 0-7-7M9 11h.01M15 11h.01M12 14v1",
  };
  function moveIcon(value, art) {
    const holder = element("span", "turn-art");
    holder.setAttribute("aria-hidden", "true");
    if (art) {
      const image = element("img");
      image.src = "/art/item-" + art + ".jpg";
      image.alt = "";
      holder.append(image);
    } else holder.innerHTML = '<svg viewBox="0 0 24 24"><path d="' + (MOVE_ICONS[value] || MOVE_ICONS.dodge) + '"/></svg>';
    return holder;
  }

  let turnSeen = "";
  /* Savaş sırası ve tek dokunuşluk hamleler. Neyin yapılabildiğini sunucu söyler (moves.py). */
  function turn(rules, player, fresh, locked = false) {
    const order = byId("turn-order");
    order.hidden = !rules?.combat;
    // "Savaş başladı. Sıra sende." sıra değişince eskir; sırayı üstteki yüzler ve hamle paneli söyler.
    const now = order.hidden ? "" : rules.turn + "/" + rules.round;
    if (now !== turnSeen) {
      const note = byId("turn-status");
      if (turnSeen && /^(Savaş başladı|Sıra)/.test(note.textContent)) note.textContent = "";
      turnSeen = now;
    }
    if (!order.hidden && rules.turn === player) {
      const note = byId("turn-status");
      if (/^Savaş başladı/.test(note.textContent)) note.textContent = "";
    }
    setFoeScene(rules);
    if (order.hidden) return;
    const names = Object.fromEntries((rules.party || []).map(member => [member.id, member.name]));
    order.replaceChildren(...(rules.order || []).map(id => {
      const foe = !(id in names);
      const item = element("li", foe ? "is-foe" : "");
      const face = element("span", "turn-face");
      face.setAttribute("aria-hidden", "true");
      const image = foe ? rules.foe_art?.face && "url('/art/" + rules.foe_art.face + "')" : seatFace(id);
      if (image) face.style.backgroundImage = image;
      else face.textContent = (names[id] || rules.foe_name || "?").slice(0, 1);
      item.append(face, element("span", "turn-name", id === player ? "Sen" : names[id] || rules.foe_name || "Rakip"));
      const member = (rules.party || []).find(other => other.id === id);
      if (member) {
        const life = element("i", "turn-life");
        life.style.setProperty("--left", String(member.max_hp ? member.hp / member.max_hp : 0));
        item.append(life);
      }
      if (id === rules.turn) item.setAttribute("aria-current", "true");
      return item;
    }));
    const form = byId("rules-action");
    if (rules.turn !== player) return;
    byId("turn-round").textContent = rules.round ? rules.round + ". tur" : "";
    const action = form.elements.namedItem("action");
    const target = form.elements.namedItem("target");
    const list = byId("turn-actions");
    const details = moveDetails(rules);
    const moves = rules.moves || [];
    const signature = JSON.stringify([moves, moves.map(move => details[move.id]?.text), rules.round]);
    if (list.dataset.key !== signature || fresh) {
      list.dataset.key = signature;
      form.classList.remove("asks");
      for (const box of form.querySelectorAll("[data-rules-target], [data-rules-feet]")) box.hidden = true;
      list.replaceChildren(...moves.map(move => {
        const button = element("button", move.id === "end" ? "turn-end" : "turn-move");
        if (move.id !== "end") button.append(moveIcon(move.id, details[move.id]?.art));
        const words = element("span", "turn-words", move.label);
        const note = [details[move.id]?.text, move.extra ? "sıran geçmez" : ""].filter(Boolean).join(" · ");
        if (note) words.append(element("small", "", note));
        button.append(words);
        button.type = "button";
        button.dataset.action = move.id;
        button.addEventListener("click", () => {
          action.value = move.id;
          const asks = move.id === "move" || Boolean(move.to);
          form.classList.toggle("asks", asks);
          form.querySelector("[data-rules-feet]").hidden = move.id !== "move";
          form.querySelector("[data-rules-target]").hidden = !move.to;
          if (move.to) target.replaceChildren(...move.to.map(one => new Option(one.name, one.id)));
          for (const other of list.children) other.setAttribute("aria-pressed", String(other === button));
          if (!asks) form.requestSubmit();
        });
        return button;
      }));
    }
    for (const button of form.querySelectorAll("button")) button.disabled = locked;
  }

  let speak = () => {};
  let allRolls = false;
  const signed = value => (value < 0 ? "−" : "+") + Math.abs(value);
  const intent = byId("roll-intent");
  const target = byId("roll-target");
  const goal = byId("roll-goal");
  const reason = byId("roll-reason");
  const social = new Set(["insight", "persuasion", "intimidation", "deception"]);
  let editing = null;
  let rollLocked = false;

  function validateIntent() {
    byId("roll-submit").disabled = rollLocked || !target.value.trim() || !goal.value.trim();
  }

  function closeIntent(restoreFocus = false) {
    if (!editing) return;
    const { button } = editing;
    editing = null;
    intent.hidden = true;
    target.value = goal.value = "";
    byId("roll-keys").hidden = false;
    if (restoreFocus) button.focus();
  }

  function askIntent(item, button, people) {
    editing = { item, button };
    byId("roll-keys").hidden = true;
    byId("roll-skill").textContent = item.label;
    target.value = social.has(item.id) && people.length === 1 ? people[0].name : "";
    intent.hidden = false;
    validateIntent();
    (target.value ? goal : target).focus();
  }

  intent?.addEventListener("input", validateIntent);
  intent?.addEventListener("keydown", event => {
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      closeIntent(true);
    }
  });
  byId("roll-cancel")?.addEventListener("click", () => closeIntent(true));
  intent?.addEventListener("submit", event => {
    event.preventDefault();
    validateIntent();
    if (!editing || byId("roll-submit").disabled) return;
    const text = editing.item.say;
    const detail = { roll_target: target.value.trim(), roll_goal: goal.value.trim() };
    closeIntent(true);
    speak(text, detail);
  });

  /* Zar tuşları: dört sık zar açıkta, ötekiler istenince. Sıra sabittir, hiçbiri önerilmez (D03). */
  function rolls(list = [], locked = false, fighting = false, context = {}) {
    const dock = byId("roll-dock");
    dock.hidden = !list.length;
    rollLocked = locked;
    if (!list.length) return closeIntent();
    dock.classList.toggle("in-fight", fighting);
    const keys = byId("roll-keys");
    const { scope, reasons = {}, people = [] } = context;
    const visible = people.filter(person => !person.down);
    const signature = JSON.stringify([scope, list, allRolls, fighting, reasons, visible.map(person => person.name)]);
    if (keys.dataset.key !== signature) {
      closeIntent();
      reason.hidden = true;
      keys.dataset.key = signature;
      const had = document.activeElement?.closest?.("#roll-keys button")?.dataset.roll;
      const toggle = element("button", "roll-more", allRolls ? "Daha az" : "Diğer zarlar");
      toggle.type = "button";
      toggle.dataset.roll = "more";
      toggle.setAttribute("aria-expanded", String(allRolls));
      toggle.addEventListener("click", () => { allRolls = !allRolls; rolls(list, rollLocked, fighting, context); });
      keys.replaceChildren(...list.filter(item => allRolls || !item.more).map(item => {
        const button = element("button", "roll-key");
        button.type = "button";
        button.dataset.roll = item.id;
        const name = element("b", "", item.label);
        name.lang = "en";
        button.append(name, element("i", "", signed(item.bonus)), element("small", "", item.about));
        const blocked = (!fighting && reasons[item.id]) ||
          (item.tired && "Bunu az önce denedin. Sahnede bir şey değişince yeniden atabilirsin.");
        button.classList.toggle("is-tired", Boolean(blocked));
        if (blocked) {
          button.dataset.tip = blocked;
          button.setAttribute("aria-label", item.label + ". " + blocked);
        }
        button.addEventListener("click", () => {
          if (rollLocked) return;
          reason.hidden = !blocked;
          if (blocked) {
            reason.textContent = blocked;
            return;
          }
          if (fighting) speak(item.say);
          else askIntent(item, button, visible);
        });
        return button;
      }), toggle);
      if (had) keys.querySelector('[data-roll="' + had + '"]')?.focus();
    }
    if (editing) validateIntent();
    for (const button of keys.children) {
      button.disabled = locked;
      button.setAttribute("aria-disabled", String(button.classList.contains("is-tired")));
    }
  }

  const wide = window.matchMedia("(min-width: 60rem)");
  let shown = "";
  let atmosphere = null;
  function render(scene, player) {
    const narration = byId("scene-narration");
    const messages = scene.messages || [];
    const voices = scene.voices || {};
    const told = window.roomVoice.block(messages);
    const { past, after } = split(messages, scene.whispers, told.length || 1);
    const changed = [
      fill(byId("story-past"), past.slice(-PAST), player, voices),
      fill(byId("story-after"), after, player, voices),
    ].some(Boolean);
    const lastDm = messages.findLast(message => message.author === "dm");
    const speaking = told.flatMap(message => voices[message.id] || []);
    for (const p of narration.children) introduce(p, speaking);
    // Kısa sistem sözü ("Savaş sırası belirlendi.") büyük baş harfle açılmaz.
    narration.classList.toggle("is-brief", told.reduce((length, message) => length + message.text.length, 0) < 130);
    document.body.classList.toggle("in-combat", Boolean(scene.rules?.combat));
    // Yolun dışında içerinin havası sürmez: gidilen yerin karı, külü ya da kıvılcımı görünür.
    const art = byId("scene").dataset.art;
    const outside = (scene.vision?.framed || (!scene.vision && /^(?:dis|bulusma)-/.test(art))) && window.roomAmbienceMath?.placeOf(scene, art, false);
    const place = outside ? OUTSIDE[outside] || "kale-dust" : scene.vision ? "kale-" + scene.vision.air : scene.id === "alley" ? art : "ember";
    (atmosphere ||= window.roomAtmosphere?.create(byId("atmosphere")))?.set(place);

    if (document.body.classList.contains("in-lobby")) return;
    const key = scene.id + "/" + (lastDm?.id ?? 0);
    const freshNarration = key !== shown;
    const opening = !shown;
    if (!changed && !freshNarration) return;
    shown = key;
    const box = narration.parentElement;
    // Hayal gücü ekranında telefonda da sözler kendi kutusunda kayar; yer hep görünür.
    if (!wide.matches && !scene.vision) {
      // Telefonda bütün masa kayar: ilk açılışta sahnenin adı, sonra her yeni anlatımın başı görünür.
      if (freshNarration) byId("table").scrollTop = opening ? 0 : byId("scene").offsetHeight;
      // Anlatımdan sonra gelen iç ses de görünür; geri kaydırılmaz, yalnız ileri gidilir.
      else if (!opening) byId("table").scrollTop = Math.max(byId("table").scrollTop, byId("scene").offsetHeight);
      const dock = document.querySelector(".voice-dock");
      if (!opening && dock) {
        // Son söz çubuğun arkasında kalıyorsa, anlatımın başı üst çubuğa değene kadar kaydırılır.
        const hidden = byId("story-after").getBoundingClientRect().bottom + 44 - dock.getBoundingClientRect().top;
        const room = narration.getBoundingClientRect().top - 84;
        if (hidden > 0 && room > 0) byId("table").scrollTop += Math.min(hidden, room);
      }
      return;
    }
    const reading = box.scrollHeight - box.scrollTop - box.clientHeight > 260;
    if (freshNarration) {
      // Yeni anlatım baştan okunur; kısa ise üstünde önceki sözler de görünür (tarayıcı sonda durdurur).
      box.scrollTop = narration.offsetTop - 34;
      showWhole(box, narration);
    } else if (!reading) box.scrollTop = box.scrollHeight;
  }

  /* Son anlatım ve ardından gelen iç ses kutunun altında kesik kalmaz; anlatımın başı yine görünür. */
  function showWhole(box, narration) {
    const after = byId("story-after");
    const last = after.childElementCount ? after : narration;
    const skip = last === narration && box.querySelector(".prose-skip:not([hidden])");   // düğme son satırın üstüne binmez
    const below = last.offsetTop + last.offsetHeight + (skip ? skip.offsetHeight + 34 : 26) - box.clientHeight;
    box.scrollTop = Math.max(box.scrollTop, Math.min(below, narration.offsetTop - 34));
  }

  /* Yazma çubuğu büyüyünce (savaş hamlesi, uyarı satırı) son anlatım arkada kalmasın. */
  function followNarration() {
    const narration = byId("scene-narration");
    const box = narration.parentElement;
    const dock = document.querySelector(".voice-dock");
    const table = byId("table");
    table.addEventListener("scroll", () => table.classList.toggle("is-scrolled", table.scrollTop > 8), { passive: true });
    if (dock) new ResizeObserver(() => byId("table").style.setProperty("--dock", dock.offsetHeight + "px")).observe(dock);
    new ResizeObserver(() => { if (wide.matches) box.scrollTop = Math.max(box.scrollTop, narration.offsetTop - 34); }).observe(box);
    // Konuşanın adı sonradan eklenince metin uzar.
    const whole = new ResizeObserver(() => { if (wide.matches) showWhole(box, narration); });
    for (const part of [narration, box.querySelector(".prose-skip")]) if (part) whole.observe(part);
  }

  /* Arayüz geri çekilir: oyuncu okurken üst çubuk soluklaşır, ilk harekette geri gelir. */
  function quiet() {
    let timer = 0;
    const wake = () => {
      document.body.classList.remove("is-quiet");
      clearTimeout(timer);
      timer = setTimeout(() => document.body.classList.add("is-quiet"), QUIET_MS);
    };
    let moved = 0;
    const stir = () => { moved = Date.now(); wake(); listen(); };
    /* DM konuşurken yalnız sahne görünür: söz duyulur, ekranda ayrıca yazmaz. Fare, tuş, yazı ya da açık panel
       arayüzü hemen geri getirir; söz bitince de gelir. Dövüşte sıra ve zar tuşları gerektiği için çekilmez. */
    const listen = () => {
      const body = document.body;
      const alone = wide.matches && Boolean(window.roomVoice?.playing) && !byId("table").hidden && byId("lobby-panel").hidden && !body.classList.contains("in-combat")
        && !body.classList.contains("has-vision") && Date.now() - moved > TELLING_MS && !byId("utterance-text").value && !byId("table-input").value
        && !byId("drawer-toggle").checked && !editing;
      body.classList.toggle("is-telling", alone);
    };
    for (const event of ["pointermove", "pointerdown", "keydown", "wheel"]) window.addEventListener(event, stir, { passive: true });
    setInterval(listen, 300);
    wake();
  }

  /* Ana sayfa: ocak bir kez tutuşur, altı toprak kaydırdıkça birbirine dönüşür. */
  function home() {
    const joining = byId("joining");
    if (!joining) return;
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const base = window.roomAtmosphere?.create(byId("atmosphere"));
    atmosphere = base;
    base?.set("ember");
    let lit = true;
    try { lit = sessionStorage.getItem("vaelthar:lit") === "1"; sessionStorage.setItem("vaelthar:lit", "1"); } catch { /* Private mode. */ }
    if (!lit && !calm) document.body.classList.add("ignite");

    // Açılış resmi ekrandan çıkınca altta çizilmeye devam etmez.
    new IntersectionObserver(entries => {
      document.body.classList.toggle("past-hero", !entries.at(-1).isIntersecting && !joining.hidden);
    }).observe(joining);

    const journey = byId("home-journey");
    if (!journey || calm || !wide.matches) return;
    const stage = journey.querySelector(".journey-stage");
    const lands = [...journey.querySelectorAll(".journey-land")];
    const buttons = [...journey.querySelectorAll(".journey-index button")];
    const air = window.roomAtmosphere?.create(stage.querySelector("canvas"));
    let now = -1;
    journey.classList.add("is-live");
    const span = () => journey.offsetHeight - window.innerHeight;
    const travel = () => {
      const passed = -journey.getBoundingClientRect().top / Math.max(1, span());
      const index = Math.min(lands.length - 1, Math.max(0, Math.floor(passed * lands.length)));
      if (index === now) return;
      now = index;
      lands.forEach((land, i) => { land.classList.toggle("is-now", i === index); land.inert = i !== index; });
      buttons.forEach((button, i) => button.setAttribute("aria-current", String(i === index)));
      air?.set(lands[index].dataset.land);
    };
    let queued = false;
    window.addEventListener("scroll", () => {
      if (queued) return;
      queued = true;
      requestAnimationFrame(() => { queued = false; travel(); });
    }, { passive: true });
    buttons.forEach((button, i) => button.addEventListener("click", () => {
      const top = window.scrollY + journey.getBoundingClientRect().top;
      window.scrollTo({ top: top + span() * (i + .5) / lands.length, behavior: "smooth" });
    }));
    travel();
  }

  window.roomStage = { line, render, turn, rolls, split, speakersIn, onSpeak: said => { speak = said; } };
  if (byId("scene-narration")) {
    home();
    quiet();
    followNarration();
    // "Masa akışı" isteyince açılır; geniş ekranda eski sözler zaten sütunda durur.
    byId("session-log").open = false;
  }
})();
