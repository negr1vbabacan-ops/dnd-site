/* Sahne resimleri: yer değişince resim yumuşakça değişir (room.js `show`), hikâyenin başındaki buluşma da
   kare kare anlatılır (sunucunun `gathering` alanı; tam ekran yalnız "Büyüt" ile). Resimler hazır dosyalardır, üretilmez.
   Ses çalarken ekranda yalnız resim durur, kareyi sesin parçası çevirir. Ses yoksa ya da kesilirse DM'in sözü
   yazıyla görünür ve oyuncu "Devam" ile kendisi çevirir. */
(function () {
  const FADE_MS = 1800;
  /* Resmin havası: masadaki parçacıklarla aynı (room-atmosphere.js). Adı geçmeyen karede hava çizilmez. */
  const AIR = [[/gecit/, "alley"], [/buz-(?:yer|kapi)/, "hrafnvik"], [/kok/, "lethariel"], [/mercek-yer/, "astravel"]];
  const airOf = art => AIR.find(([pattern]) => pattern.test(art))?.[1] || "";
  const source = art => "/art/scene-" + art + ".jpg";

  /* Buluşma ne zaman gösterilir: masa açık, kimse söz söylememiş, bu tarayıcı görmemiş. */
  const due = (state, scene, seen) => Boolean(scene?.gathering?.shots?.length) && state.player !== "dm"
    && state.lobby?.phase === "playing" && !seen && (scene.messages || []).every(message => message.author === "dm");

  /* Üst üste duran resimler: yenisi indikten sonra eskisinin üstünde belirir. İnmeyen resim eskisini bozmaz. */
  function stack(host, doc, win) {
    let wanted = "";
    return art => {
      if (art === wanted) return;
      wanted = art;
      if (!art) { host.replaceChildren(); return; }
      const image = new win.Image();
      image.onload = () => {
        if (wanted !== art) return;
        const old = [...host.children];
        const shot = doc.createElement("i");
        shot.className = old.length ? "shot is-new" : "shot";
        shot.style.backgroundImage = "url('" + source(art) + "')";
        host.append(shot);
        win.setTimeout(() => old.forEach(node => node.remove()), FADE_MS);
      };
      image.src = source(art);
    };
  }

  function create(doc, win) {
    const byId = id => doc.getElementById(id);
    const box = byId("gathering");
    const behind = doc.querySelector(".scene-canvas");
    const layer = doc.createElement("div");
    layer.className = "scene-shots shot-stack";
    behind.prepend(layer);
    const table = stack(layer, doc, win), stage = stack(byId("gathering-art"), doc, win);
    let open = null;      // {key, id, shots, path, done}
    let at = 0, timer = 0, air = null, base = "", big = false;
    const grow = doc.createElement("button");
    grow.type = "button";
    byId("gathering-skip").before(grow);

    /* Buluşma masanın sahne yerinde açılır; ekranı ancak oyuncu isterse kaplar. */
    function enlarge(on) {
      big = on;
      box.classList.toggle("is-big", on);
      box.setAttribute("aria-modal", String(on));
      grow.textContent = on ? "Küçült" : "Büyüt";
      byId("table").inert = on;
    }
    const closed = new Set();
    const wasSeen = key => {
      if (closed.has(key)) return true;
      try { return win.localStorage.getItem(key) === "1"; } catch { return false; }
    };

    function turn(index) {
      at = Math.min(index, open.shots.length - 1);
      const { art, text } = open.shots[at];
      stage(art);
      const next = open.shots[at + 1];
      if (next) new win.Image().src = source(next.art);   // sıradaki kare geç kalmasın
      const line = byId("gathering-text");
      line.textContent = text;
      line.classList.remove("is-new");
      void line.offsetWidth;
      line.classList.add("is-new");
      const kind = airOf(art);
      byId("gathering-air").hidden = !kind;
      if (kind) (air ||= win.roomAtmosphere?.create(byId("gathering-air")))?.set(kind);
      byId("gathering-next").textContent = next ? "Devam" : "Masaya geç";
      open.done();        // ortam sesi kareye uysun
    }

    function follow() {
      const part = win.roomVoice.part;
      if (part !== at) turn(part);
    }

    /* Duyulan söz ekranda ayrıca yazmaz. */
    function voicedNow(voiced) {
      for (const id of ["gathering-text", "gathering-status", "gathering-next"]) byId(id).hidden = voiced;
      box.classList.toggle("is-voiced", voiced);
    }

    async function speak() {
      const mine = open;
      byId("gathering-listen").hidden = true;
      win.clearInterval(timer);
      const telling = win.roomVoice.tell({ id: mine.id, url: mine.path + "/narration/" + mine.id + ".wav", parts: mine.shots.length,
        text: mine.shots.map(shot => shot.text).join(" ") });
      const voiced = win.roomVoice.playing;
      voicedNow(voiced);
      if (voiced) { if (at) turn(0); timer = win.setInterval(follow, 200); }
      const finished = await telling;
      if (open !== mine) return;
      win.clearInterval(timer);
      if (finished) { timer = win.setTimeout(close, 900); return; }
      // Ses kapalı, engelli ya da kesildi: kalan kareleri oyuncu çevirir.
      voicedNow(false);
      byId("gathering-status").textContent = byId("narration-status").textContent;
      byId("gathering-listen").hidden = !win.roomVoice.enabled;
    }

    function close() {
      if (!open) return;
      const { key, done } = open;
      open = null;
      win.clearInterval(timer);
      win.clearTimeout(timer);
      closed.add(key);
      try { win.localStorage.setItem(key, "1"); } catch { /* Private mode. */ }
      box.hidden = true;
      enlarge(false);
      win.roomVoice.interrupt();
      done();
    }

    const advance = () => { if (at + 1 < open.shots.length) turn(at + 1); else close(); };
    byId("gathering-next").addEventListener("click", advance);
    byId("gathering-skip").addEventListener("click", close);
    byId("gathering-listen").addEventListener("click", speak);
    box.addEventListener("keydown", event => {
      event.stopPropagation();   // masanın kısayolları arkada çalışmaz
      if (event.key !== "Escape") return;
      if (big) enlarge(false); else close();
    });
    grow.addEventListener("click", () => enlarge(!big));

    return {
      /* Masadaki sahnenin resmi; boş ad (menü, özel sahne) katmanı kaldırır. */
      show(art) {
        if (art === base) return;
        base = art;
        table(art);
        // Açılış konuşması, tanıtım ve zar perdesi aynı resmi kullanır.
        if (art) doc.body.style.setProperty("--scene-art", "url('" + source(art) + "')");
        else doc.body.style.removeProperty("--scene-art");
      },
      get showing() { return base; },
      /* Buluşma ekrandaysa karesinin adı: ortam sesi ona uyar. */
      get telling() { return open ? open.shots[at].art : ""; },
      /* Her çizimde çağrılır; buluşma ekrandaysa true döner. ``done``: masayı yeniden çizer. */
      gather(state, scene, path, done) {
        const key = scene?.gathering && "vaelthar:gathering:" + (state.local_room?.id || "fixed") + ":" + scene.gathering.id;
        if (!due(state, scene, key && wasSeen(key))) {
          if (open) {
            // Biri söze girdi: anlatım biter, masa açılır. Çizim zaten sürüyor.
            open.done = () => {};
            close();
          }
          return false;
        }
        if (open) {
          byId("table").inert = big;   // her çizim masayı açar; büyükken arkada kalsın
          return true;
        }
        enlarge(false);
        open = { key, id: scene.gathering.id, shots: scene.gathering.shots, path, done };
        box.hidden = false;
        win.setTimeout(() => {          // çizim bitsin, sonra ilk kare ve ses
          if (!open) return;
          turn(0);
          speak();
        });
        return true;
      },
    };
  }

  if (typeof window !== "undefined" && typeof document !== "undefined" && document.getElementById?.("gathering")) {
    window.roomShots = create(document, window);
  }
  if (typeof module !== "undefined") module.exports = { create, due, airOf };
})();
