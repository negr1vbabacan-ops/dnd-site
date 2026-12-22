/* Sinematik masa ve ana sayfa yolculuğu (görsel katman).
   Masa: sağdaki konuşma sütununda önceki sözler, oyuncunun kendi "iç ses"i ve son sözler durur.
   DM'in son satırını room.js yazar (#scene-narration); buradaki listeler onun üstünü ve altını doldurur.
   İç ses sunucudan yalnız sahibine gelir; bu dosya onu yalnız gösterir. Metin hep textContent ile yazılır. */
(function () {
  const byId = id => document.getElementById(id);
  const PAST = 40;            // sütunda tutulan eski satır; tamamı "Masa akışı" panelinde
  const QUIET_MS = 7000;      // bu kadar dokunulmazsa üst çubuk geri çekilir

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  /* Akışı üçe böler: DM'in son satırından öncekiler ve sonrakiler; her fısıltı bağlı olduğu satırın ardında. */
  function split(messages, whispers = []) {
    const last = messages.findLastIndex(message => message.author === "dm");
    const heard = id => whispers.filter(item => item.after === id).map(item => ({ ...item, whisper: true }));
    const lay = list => list.flatMap(message => [message, ...heard(message.id)]);
    return {
      past: lay(messages.slice(0, Math.max(0, last))),
      after: last < 0 ? lay(messages) : [...heard(messages[last].id), ...lay(messages.slice(last + 1))],
    };
  }

  /* Paragrafta kimin konuştuğu: repliği paragrafta geçen kişiler, tekrarsız. */
  function speakersIn(text, voices = []) {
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
      const p = element("p", "prose-p");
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
      item.append(element("b", "", "İç ses · " + entry.skill), " " + entry.text);
      return item;
    }
    if (entry.author === "dm") return narrationLine(entry.text, voices[entry.id]);
    const item = element("li", "story-player" + (entry.author === player ? " is-you" : ""));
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

  const wide = window.matchMedia("(min-width: 60rem)");
  let shown = "";
  let atmosphere = null;
  function render(scene, player) {
    const narration = byId("scene-narration");
    const messages = scene.messages || [];
    const voices = scene.voices || {};
    const { past, after } = split(messages, scene.whispers);
    const changed = [
      fill(byId("story-past"), past.slice(-PAST), player, voices),
      fill(byId("story-after"), after, player, voices),
    ].some(Boolean);
    const lastDm = messages.findLast(message => message.author === "dm");
    if (lastDm) for (const p of narration.children) introduce(p, voices[lastDm.id]);
    document.body.classList.toggle("in-combat", Boolean(scene.rules?.combat));
    const place = scene.id === "alley" ? byId("scene").dataset.art : "ember";
    (atmosphere ||= window.roomAtmosphere?.create(byId("atmosphere")))?.set(place);

    if (document.body.classList.contains("in-lobby")) return;
    const key = scene.id + "/" + (lastDm?.id ?? 0);
    const freshNarration = key !== shown;
    const opening = !shown;
    if (!changed && !freshNarration) return;
    shown = key;
    const box = narration.parentElement;
    if (!wide.matches) {
      // Telefonda bütün masa kayar: ilk açılışta sahnenin adı, sonra her yeni anlatımın başı görünür.
      if (freshNarration) byId("table").scrollTop = opening ? 0 : byId("scene").offsetHeight;
      return;
    }
    const reading = box.scrollHeight - box.scrollTop - box.clientHeight > 260;
    if (freshNarration) {
      // Yeni anlatım baştan okunur; kısa ise üstünde önceki sözler de görünür (tarayıcı sonda durdurur).
      box.scrollTop = narration.offsetTop - 34;
    } else if (!reading) box.scrollTop = box.scrollHeight;
  }

  /* Yazma çubuğu büyüyünce (savaş hamlesi, uyarı satırı) son anlatım arkada kalmasın. */
  function followNarration() {
    const narration = byId("scene-narration");
    const box = narration.parentElement;
    new ResizeObserver(() => { if (wide.matches) box.scrollTop = Math.max(box.scrollTop, narration.offsetTop - 34); }).observe(box);
  }

  /* Arayüz geri çekilir: oyuncu okurken üst çubuk soluklaşır, ilk harekette geri gelir. */
  function quiet() {
    let timer = 0;
    const wake = () => {
      document.body.classList.remove("is-quiet");
      clearTimeout(timer);
      timer = setTimeout(() => document.body.classList.add("is-quiet"), QUIET_MS);
    };
    for (const event of ["pointermove", "pointerdown", "keydown", "wheel"]) window.addEventListener(event, wake, { passive: true });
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

  window.roomStage = { render, split, speakersIn };
  if (byId("scene-narration")) {
    home();
    quiet();
    followNarration();
    // Geniş ekranda eski sözler zaten sütunda durur; "Masa akışı" paneli isteyince açılır.
    if (wide.matches) byId("session-log").open = false;
  }
})();
