/* Evren tanıtımı: masaya oturan oyuncunun gördüğü ilk ekran. Vaelthar'ı ve altı toprağını kısaca anlatır, sonra oyuncu
   hikâyesini yazmaya geçer. Maceranın başladığı yer ve amaç, karakter kurulduktan sonra bu ekrana eklenir (LB49). Bu tarayıcıda masa başına bir kez kendiliğinden açılır;
   [data-open-lore] düğmeleri onu yeniden açar. Harita ana sayfadaki haritanın sınırlarını kullanır. */
(function () {
  const SVG = "http://www.w3.org/2000/svg";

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

    function svg(tag, attributes, text) {
      const node = doc.createElementNS(SVG, tag);
      for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
      if (text) node.textContent = text;
      return node;
    }

    function map(opening, started) {
      const picture = doc.createElement("img");
      picture.src = "/art/world-map.jpg";
      picture.alt = "Vaelthar haritası" + (started ? ": " + opening.where : "");
      picture.width = 1600;
      picture.height = 1000;
      const board = svg("svg", {viewBox: "0 0 1600 1000", "aria-hidden": "true"});
      for (const link of doc.querySelectorAll(".home-lands .world-map a")) {
        const shape = link.querySelector(".map-land"), name = link.querySelector(".map-name");
        const here = started && name?.textContent === opening.region;
        if (shape) board.append(svg("path", {class: "map-land" + (here ? " is-here" : ""), d: shape.getAttribute("d")}));
        if (name) board.append(svg("text", {class: "map-name" + (here ? " is-here" : ""), x: name.getAttribute("x"), y: name.getAttribute("y")}, name.textContent));
      }
      if (started && opening.spot) {
        const [x, y] = opening.spot;
        board.append(svg("circle", {class: "lore-pin-glow", cx: x, cy: y, r: 34}), svg("circle", {class: "lore-pin", cx: x, cy: y, r: 13}));
      }
      return [picture, board];
    }

    function draw(opening, started) {
      if (drawn === opening.id + started) return;
      drawn = opening.id + started;
      byId("lore-map").replaceChildren(...map(opening, started));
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
      byId("lore-go").focus({preventScroll: true});
    }

    function close() {
      if (box.hidden) return;
      const first = !opener;
      closed.add(key);
      try { win.localStorage.setItem(key, "1"); } catch { /* Private mode. */ }
      box.hidden = true;
      byId("table").inert = false;
      opener?.focus?.();
      opener = null;
      if (first && toWrite) win.dispatchEvent?.(new win.CustomEvent("creator-open", {detail: {step: "hikaye"}}));
    }

    byId("lore-go").addEventListener("click", close);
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
        draw(opening, started);
        const next = "vaelthar:lore:" + (state.local_room?.id || "fixed");
        if (key !== next) { key = next; box.hidden = true; }
        const inLobby = state.lobby?.phase === "lobby";
        byId("lore-map").hidden = !inLobby;   // oyunda harita bulunur ve açılır (DX68); burada baştan verilmez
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
