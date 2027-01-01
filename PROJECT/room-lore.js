/* Evren tanıtımı: masaya oturan oyuncunun gördüğü ilk ekran. Vaelthar'ı birkaç cümleyle anlatır, harita çizilir ve altı
   toprak yerinde görünür (çizim room-ash.js), sonra oyuncu hikâyesini yazmaya geçer. Maceranın başladığı yer ve amaç, karakter kurulduktan sonra bu ekrana eklenir (LB49). Bu tarayıcıda masa başına bir kez kendiliğinden açılır;
   [data-open-lore] düğmeleri onu yeniden açar. Toprak adlarının yeri ana sayfadaki haritadan gelir. */
(function () {
  /* Kendiliğinden ne zaman açılır: oyuncu lobide ve bu masanın tanıtımını henüz görmemiş. */
  const due = (state, seen) => Boolean(state?.opening) && state.player !== "dm" && state.lobby?.phase === "lobby" && !seen;

  function create(doc, win) {
    const byId = id => doc.getElementById(id);
    const box = byId("lore");
    let drawn = null, key = null, opener = null, toWrite = false;
    const closed = new Set();
    const wasSeen = () => {
      if (closed.has(key)) return true;
      try { return win.localStorage.getItem(key) === "1"; } catch { return false; }
    };

    const tale = [...byId("lore-tale").children], lands = [...byId("lore-lands").querySelectorAll("button")];
    let beat = -1, timer = 0, tracking = 0, spot = null;
    const ash = () => win.roomAsh;

    /* Tanıtım cümle cümle akar: önceki silinir, sıradaki külden yazılır. "Devam" beklemeden geçer. */
    function turn(index) {
      win.clearTimeout(timer);
      if (index >= tale.length) { settle(); return; }
      beat = index;
      tale.forEach((line, at) => line.classList.toggle("is-now", at === index));
      byId("lore-tale").classList.toggle("is-low", index > 1);
      if ("map" in tale[index].dataset) ash()?.inkMap();
      ash()?.write(tale[index]);
      timer = win.setTimeout(() => turn(index + 1), 2600 + tale[index].textContent.length * 55);
    }

    /* Tanıtım bitti: harita ortada, altı toprağın adı yerinde durur. */
    function settle() {
      win.clearTimeout(timer);
      beat = tale.length;
      tale.forEach(line => line.classList.toggle("is-now", false));
      byId("lore-next").hidden = true;
      ash()?.inkMap(1200);
      byId("lore-lands").hidden = Boolean(spot);
      if (spot) ash()?.travel({x: spot[0] + 190, y: spot[1] + 20, h: 520}, 2600);
      else ash()?.home();
    }

    function choose(button) {
      const chosen = button.getAttribute("aria-pressed") !== "true";
      for (const other of lands) other.setAttribute("aria-pressed", String(chosen && other === button));
      const line = byId("lore-land-tale");
      line.textContent = chosen ? button.dataset.tale : "Merak ettiğin toprağa dokun.";
      if (!chosen) { ash()?.home(); return; }
      const at = namesAt.get(button.dataset.land);
      if (at) ash()?.travel({x: at[0], y: at[1] + 90, h: 640});
      ash()?.write(line, 900);
    }

    /* Toprakların adı haritanın üstünde durur ve kamerayla birlikte kayar. */
    const namesAt = new Map([...doc.querySelectorAll(".home-lands .world-map .map-name")].map(name => [name.textContent, [Number(name.getAttribute("x")), Number(name.getAttribute("y"))]]));
    function track() {
      tracking = 0;
      if (box.hidden) return;
      const {x, y, h} = ash()?.camera || {x: 800, y: 500, h: 1130}, unit = win.innerHeight / h;
      for (const button of lands) {
        const at = namesAt.get(button.dataset.land);
        if (at) button.style.transform = "translate(-50%, -50%) translate(" + ((at[0] - x) * unit + win.innerWidth / 2).toFixed(1) + "px, " + ((at[1] - y) * unit + win.innerHeight / 2).toFixed(1) + "px)";
      }
      tracking = win.requestAnimationFrame(track);
    }

    function draw(opening, started) {
      const now = [opening.id, started, opening.where].join();
      if (drawn === now) return;
      drawn = now;
      spot = started ? opening.spot || [800, 500] : null;
      byId("lore-start").hidden = !started;
      byId("lore-where").textContent = opening.where;
      byId("lore-land").textContent = "Maceran burada başlıyor · " + opening.region;
      byId("lore-place").textContent = opening.place;
      byId("lore-culture").textContent = opening.culture;
      byId("lore-aim").textContent = opening.aim;
    }

    function show() {
      box.hidden = false;
      box.scrollTop = 0;
      byId("table").inert = true;
      byId("lore-next").hidden = false;
      byId("lore-lands").hidden = true;
      win.roomAsh?.sync();
      if (opener || spot) settle(); else win.setTimeout(() => { if (!box.hidden && beat < 0) turn(0); }, 700);
      if (!tracking) track();
      box.focus?.({preventScroll: true});
    }

    function close() {
      if (box.hidden) return;
      const first = !opener;
      win.clearTimeout(timer);
      beat = -1;
      closed.add(key);
      try { win.localStorage.setItem(key, "1"); } catch { /* Private mode. */ }
      box.hidden = true;
      byId("table").inert = false;
      opener?.focus?.();
      opener = null;
      if (first && toWrite) win.dispatchEvent?.(new win.CustomEvent("creator-open", {detail: {step: "hikaye"}}));
    }

    byId("lore-go").addEventListener("click", close);
    byId("lore-next").addEventListener("click", () => turn(beat + 1));
    for (const button of lands) button.addEventListener("click", () => choose(button));
    byId("lore-code").querySelector("button").addEventListener("click", () => byId("lobby-code-copy").click());
    box.addEventListener("keydown", event => {
      event.stopPropagation();
      if (event.key === "Escape") close();
    });
    for (const button of doc.querySelectorAll("[data-open-lore]")) button.addEventListener("click", () => {
      opener = button;
      show();
    });

    return {
      render(state) {
        const opening = state?.opening;
        if (!opening?.where) { box.hidden = true; return; }
        const mine = state.lobby?.seats?.find(seat => seat.you);
        const started = state.lobby?.phase !== "lobby" || Boolean(mine?.has_sheet);
        // Kâğıdı olmayan oyuncu tanıtımdan doğruca hikâyesini yazmaya geçer; hazır karakterli masada sihirbaz yoktur.
        toWrite = !started && Boolean(state.scenes?.some(scene => scene.id === "alley" && scene.rules?.creator));
        draw({...opening, ...(state.solo && opening.solo)}, started);
        const next = "vaelthar:lore:" + (state.local_room?.id || "fixed");
        if (key !== next) { key = next; box.hidden = true; }
        const inLobby = state.lobby?.phase === "lobby";
        if (win.roomAsh) win.roomAsh.place = opening;
        byId("lore-go").textContent = !inLobby ? "Oyuna dön" : started ? "Kapat" : "Hikâyeni yaz";
        const code = state.solo ? "" : state.local_room?.room_code || "";
        byId("lore-code").hidden = !code || !inLobby;
        byId("lore-code").querySelector("strong").textContent = code;
        if (box.hidden && due(state, wasSeen())) show();
        if (!box.hidden) byId("table").inert = true;
      },
    };
  }

  if (typeof window !== "undefined" && typeof document !== "undefined" && document.getElementById?.("lore")) {
    window.roomLore = create(document, window);
  }
  if (typeof module !== "undefined") module.exports = {create, due};
})();
