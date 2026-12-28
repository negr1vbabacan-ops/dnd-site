/* Açılış konuşması: masa açılınca DM karakterleri tanıtır, sonra ilk sahne gelir (intro.py).
   Metin sunucudan hazır gelir. Ses çalarken paragraflar sırayla aydınlanır, anlatılan karakterin yüzü öne
   çıkar; ses yoksa metnin tamamı okunur ve oyuncu kendisi başlatır. Bu tarayıcıda bir kez gösterilir. */
(function () {
  /* Ses parçası -> aydınlanan son paragraf: ilk parça karşılama ile ilk karakteri birlikte söyler. */
  const reached = (part, paragraphs) => Math.min(part + 1, paragraphs - 1);

  /* Konuşma ne zaman gösterilir: masa açık, kimse söz söylememiş, bu tarayıcı görmemiş. */
  function due(state, scene, seen) {
    return Boolean(scene?.intro) && state.player !== "dm" && state.lobby?.phase === "playing"
      && !seen && (scene.messages || []).every(message => message.author === "dm");
  }

  function create(doc, win) {
    const byId = id => doc.getElementById(id);
    const box = byId("intro");
    let open = null;      // {key, intro, path, done}
    let timer = 0;
    const closed = new Set();
    const wasSeen = key => {
      if (closed.has(key)) return true;
      try { return win.localStorage.getItem(key) === "1"; } catch { return false; }
    };

    function light(upTo, face) {
      [...byId("intro-text").children].forEach((p, index) => {
        if (index === upTo && !p.classList.contains("is-now") && !box.classList.contains("is-voiced")) win.roomAsh?.write(p);
        p.classList.toggle("is-told", index <= upTo);
        p.classList.toggle("is-now", index === upTo);
      });
      [...byId("intro-faces").children].forEach((item, index) => item.classList.toggle("is-now", index === face));
    }

    function follow() {
      const part = win.roomVoice.part;
      light(reached(part, open.intro.paragraphs.length), part);
      byId("intro-status").textContent = byId("narration-status").textContent;
    }

    async function speak() {
      const mine = open;
      byId("intro-listen").hidden = true;
      byId("intro-go").textContent = "Geç";
      clearInterval(timer);
      const telling = win.roomVoice.tell({id: mine.intro.id, url: mine.path + "/narration/" + mine.intro.id + ".wav", parts: mine.intro.parts,
        text: mine.intro.paragraphs.join(" ")});
      box.classList.toggle("is-voiced", Boolean(win.roomVoice.playing));   // sesi duyulan söz ekranda ayrıca yazmaz
      if (win.roomVoice.playing) { follow(); timer = setInterval(follow, 200); }
      const finished = await telling;
      if (open !== mine) return;
      clearInterval(timer);
      if (finished) {
        timer = setTimeout(() => close(true), 900);
        return;
      }
      // Ses kapalı, engelli ya da kesildi: metin tamamlanır, başlatmak oyuncunundur.
      box.classList.toggle("is-voiced", false);
      light(mine.intro.paragraphs.length, -1);
      byId("intro-status").textContent = byId("narration-status").textContent;
      byId("intro-listen").hidden = !win.roomVoice.enabled;
      byId("intro-go").textContent = "Hikâyeye başla";
    }

    function close(start) {
      if (!open) return;
      const {key, done} = open;
      open = null;
      clearInterval(timer);
      clearTimeout(timer);
      closed.add(key);
      try { win.localStorage.setItem(key, "1"); } catch { /* Private mode. */ }
      box.hidden = true;
      byId("table").inert = false;
      win.roomVoice.interrupt();   // kapanan ekranın sesi masada sürmez, biri söze girince de
      if (start) done();
    }

    function draw(intro) {
      byId("intro-text").replaceChildren(...intro.paragraphs.map(text => {
        const p = doc.createElement("p");
        p.textContent = text;
        return p;
      }));
      byId("intro-faces").replaceChildren(...intro.faces.map(face => {
        const item = doc.createElement("li");
        if (!face) return item;
        const art = doc.createElement("span");
        art.className = "avatar " + face.art;
        if (face.portrait) art.style.backgroundImage = "url('/art/" + face.portrait + "')";
        const name = doc.createElement("span");
        name.textContent = face.name;
        item.append(art, name);
        return item;
      }));
    }

    byId("intro-go").addEventListener("click", () => close(true));
    byId("intro-listen").addEventListener("click", speak);
    box.addEventListener("keydown", event => {
      event.stopPropagation();   // masanın kısayolları (harita, zar) arkada çalışmaz
      if (event.key === "Escape") close(true);
    });

    return {
      /* Her çizimde çağrılır; konuşma ekrandaysa true döner. */
      render(state, scene, path, done) {
        const key = scene?.intro && "vaelthar:intro:" + (state.local_room?.id || "fixed") + ":" + scene.intro.id;
        const show = due(state, scene, key && wasSeen(key));
        if (!show) {
          if (open) close(false);
          return false;
        }
        if (!open) {
          open = {key, intro: scene.intro, path, done};
          draw(scene.intro);
          box.hidden = false;
          byId("intro-go").focus({preventScroll: true});
          speak();
        }
        byId("table").inert = true;
        return true;
      },
    };
  }

  if (typeof window !== "undefined" && typeof document !== "undefined" && document.getElementById?.("intro")) {
    window.roomIntro = create(document, window);
  }
  if (typeof module !== "undefined") module.exports = {create, due, reached};
})();
