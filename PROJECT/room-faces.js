/* Konuşan yüzler: sözünü duyduğun kişiler sahnenin sağ altında durur, konuşan öne çıkar.
   Sözün kendisi sağ sütundadır; burada kimin konuştuğu, tavrı ve ona verdiğin sözler görünür.
   Ses çalarken yüz sesi izler, ses yoksa yazının belirişini. Kişi bilgisi sunucudan gelir (speaking_faces.py). */
(function () {
  const WEIGHT_REST = 45000;

  /* Ses parçasının neresindeysek o an konuşan: parça, konuşanların söz uzunluğuna göre bölünür. */
  function speakerAt(part, progress) {
    const total = (part || []).reduce((sum, [, length]) => sum + length, 0);
    let passed = 0;
    for (const [id, length, mood] of part || []) {
      passed += length;
      if (progress * total < passed) return { id, mood };
    }
    return { id: null, mood: "" };
  }

  /* Hangi yüz büyük girer: yalnız bu ekran açıkken ilk kez konuşan. Sayfa yenilenince kimse yeniden girmez. */
  function newcomers(people, met, opening) {
    return people.filter(person => person.entrance && !person.down && !met?.has(person.id) && (met || opening));
  }

  /* Ekran ne zaman kararır: yalnız bu ekran açıkken söylenen yeni ağır sözde, art arda değil. */
  function weighs(before, weight, since) {
    return before !== null && weight > before && since >= WEIGHT_REST;
  }

  window.roomFacesMath = { speakerAt, newcomers, weighs };
  if (typeof document === "undefined") return;

  const TURN = 1500;
  const HOLD = { plain: 3600, grand: 6200 };
  const RECALL = 8000, DIM = 5200;
  const row = document.getElementById("faces");
  const stage = document.getElementById("face-entrance");
  const voice = document.getElementById("narration-player");
  const wide = window.matchMedia("(min-width: 60rem)");
  let signature = "", told = 0, met = null, scope = "", parts = [], timers = [], queue = [], showing = 0;
  let whispered = null, weight = null, dimmed = -Infinity, dimming = 0;
  const buried = new Set();   // öldüğü bilinenler: yüz yalnız ilk seferinde, göz önünde kararır

  // Açılamayan ses öğesi "duraklatılmamış" kalır; gerçekten çalıp çalmadığını hazır veri söyler.
  const sounding = () => !voice.paused && !voice.ended && voice.readyState >= 2;

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function portrait(person, className) {
    const frame = element("span", className + (person.art ? "" : " is-unpainted"));
    if (!person.art) frame.textContent = person.name.slice(0, 1);
    else {
      const image = element("img");
      image.src = "/art/" + person.art;
      image.alt = "";
      frame.append(image);
    }
    return frame;
  }

  const worded = deed => deed.what + (deed.said ? ": “" + deed.said + "”" : "");

  function face(person) {
    const item = element("li", "face" + (person.dead ? " is-dead" : person.down ? " is-down" : "") + (person.entrance === "grand" ? " is-grand" : ""));
    if (person.dead && !buried.has(person.id)) {
      buried.add(person.id);
      item.classList.toggle("is-dying", met !== null);   // sayfa yenilenince yeniden ölmez
    }
    item.dataset.id = person.id;
    if (person.mood) item.dataset.mood = person.mood;
    const button = element("button", "face-button");
    button.type = "button";
    button.append(portrait(person, "face-frame"), element("span", "face-name", person.name));
    const card = element("div", "face-card");
    card.id = "face-card-" + person.id;
    button.setAttribute("aria-describedby", card.id);
    card.append(element("strong", "", person.name));
    if (person.look) card.append(element("p", "face-look", person.look));
    const facts = element("dl");
    facts.append(element("dt", "", person.down ? "Hâli" : "Sana karşı"), element("dd", "", person.dead ? "öldü" : person.down ? "baygın" : person.mood || "?"));
    facts.append(element("dt", "", "Aranızda"));
    if (!person.deeds.length) facts.append(element("dd", "", "?"));
    for (const deed of person.deeds) facts.append(element("dd", "", worded(deed)));
    card.append(facts);
    item.append(button, card);
    if (person.recalls) {
      const memory = element("p", "face-recall");
      memory.setAttribute("aria-hidden", "true");   // aynı söz kartta da yazar
      memory.append(element("b", "", "Unutmamış"), worded(person.recalls));
      item.append(memory);
    }
    return item;
  }

  function light(id, mood = "") {
    row.classList.toggle("has-speaker", Boolean(id && row.querySelector('[data-id="' + id + '"]')));
    for (const item of row.children) {
      const speaking = item.dataset.id === id;
      if (speaking && mood && item.dataset.feels !== mood) item.dataset.feels = mood;
      else if (!speaking || !mood) delete item.dataset.feels;
      item.classList.toggle("is-speaking", speaking);
    }
    hush(mood === "whispering" ? id : whispered);
  }

  /* Fısıltı: iki kişi baş başa kalır, sahne ve öbür yüzler geri çekilir. */
  function hush(id) {
    const near = id && row.querySelector('[data-id="' + id + '"]');
    row.classList.toggle("is-hushed", Boolean(near));
    document.body.classList.toggle("is-whispering", Boolean(near));
    for (const item of row.children) item.classList.toggle("is-near", item === near);
  }

  /* Uzun aradan sonra konuşan kişi aranızdaki izi bir kez hatırlatır. */
  function remember(id) {
    const item = row.querySelector('[data-id="' + id + '"]');
    if (!item?.querySelector(".face-recall") || item.classList.contains("is-recalling")) return;
    item.classList.add("is-recalling");
    setTimeout(() => item.classList.remove("is-recalling"), RECALL);
  }

  /* Küçük karar anı: sahne hafifçe kararıp açılır. Neyin önemli olduğu yazılmaz. */
  function weigh(next) {
    const now = performance.now();
    if (weighs(weight, next, now - dimmed) && !document.body.classList.contains("in-combat")) {
      dimmed = now;
      document.body.classList.add("is-weighty");
      clearTimeout(dimming);
      dimming = setTimeout(() => document.body.classList.remove("is-weighty"), DIM);
    }
    weight = next;
  }

  function enter() {
    if (showing || !queue.length) return;
    const person = queue.shift();
    stage.className = "face-entrance is-" + person.entrance;
    const words = element("div", "entrance-words");
    words.append(element("strong", "", person.name));
    if (person.look) words.append(element("p", "", person.look));
    stage.replaceChildren(...(person.art ? [portrait(person, "entrance-frame")] : []), words);
    stage.hidden = false;
    document.body.classList.toggle("is-grand-entrance", person.entrance === "grand");
    showing = setTimeout(() => {
      showing = 0;
      stage.hidden = true;
      document.body.classList.remove("is-grand-entrance");
      enter();
    }, HOLD[person.entrance]);
  }

  function clear() {
    timers.forEach(clearTimeout);
    timers = [];
  }

  /* Sözün ilk kelimesinin belirme gecikmesi (room-prose.js her kelimeye --d yazar). */
  function delay(paragraph, text) {
    const start = paragraph?.textContent.indexOf(text) ?? -1;
    if (start < 0 || document.querySelector("#scene-narration.skip, #scene-narration:not(.animate)")) return 0;
    let passed = 0;
    for (const node of paragraph.querySelectorAll(".w")) {
      passed = paragraph.textContent.indexOf(node.textContent, passed) + node.textContent.length;
      if (passed > start) return parseInt(node.style.getPropertyValue("--d"), 10) || 0;
    }
    return 0;
  }

  /* Ses yokken yüz, sözünün yazıda belirdiği anda öne çıkar; son konuşan öyle kalır. */
  function follow(lines, fresh, coming) {
    clear();
    const paragraphs = [...document.querySelectorAll("#scene-narration .prose-p")];
    let wait = -TURN;
    for (const line of lines) {
      const at = paragraphs.find(p => p.textContent.includes(line.text));
      wait = fresh ? Math.max(delay(at, line.text), wait + TURN) : 0;   // art arda konuşanların her biri görünür
      timers.push(setTimeout(() => {
        const person = coming.find(other => other.id === line.id);
        if (person) { coming.splice(coming.indexOf(person), 1); queue.push(person); enter(); }
        if (fresh) remember(line.id);
        if (!sounding()) light(line.id, fresh ? line.mood : "");
      }, wait));
    }
  }

  function render(scene) {
    const faces = scene?.faces;
    if (!faces || !wide.matches) { row.hidden = stage.hidden = true; clear(); whispered = null; light(null); return; }
    if (scope !== scene.id) { scope = scene.id; met = weight = null; queue = []; buried.clear(); }
    weigh(faces.weight);
    whispered = faces.whisper;
    parts = faces.parts;
    row.hidden = !faces.people.length;
    const next = JSON.stringify(faces.people);
    if (next !== signature) {
      const held = document.activeElement?.closest?.("#faces .face")?.dataset.id;
      signature = next;
      row.replaceChildren(...faces.people.map(face));
      if (held) row.querySelector('[data-id="' + held + '"] button')?.focus();
    }
    hush(whispered);
    const last = scene.messages?.findLast(message => message.author === "dm")?.id ?? 0;
    if (last === told && met) {
      if (scene.messages.at(-1)?.author !== "dm" && !sounding()) light(null);
      return;
    }
    const opening = scene.messages?.filter(message => message.author === "dm").length === 1;
    const fresh = met !== null || opening;
    const coming = newcomers(faces.people, met, opening);
    met = new Set([...(met || []), ...faces.people.map(person => person.id)]);
    told = last;
    const lines = faces.lines.filter(line => faces.people.some(person => person.id === line.id));
    // Oda yazıyı bu çağrıdan sonra canlandırabilir; gecikmeler bir kare sonra okunur.
    requestAnimationFrame(() => { light(null); follow(lines, fresh, coming); });
  }

  voice.addEventListener("timeupdate", () => {
    if (!sounding() || !voice.duration) return;
    const now = speakerAt(parts[window.roomVoice?.part ?? 0], voice.currentTime / voice.duration);
    light(now.id, now.mood);
  });

  window.roomFaces = { render };
})();
