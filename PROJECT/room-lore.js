/* Evren tanıtımı: masaya oturan oyuncunun gördüğü ilk ekran. Vaelthar'ı, maceranın başladığı yeri ve oradaki
   kişileri anlatır, sonra karakter hazırlamaya geçilir. Bu tarayıcıda masa başına bir kez kendiliğinden açılır;
   [data-open-lore] düğmeleri onu yeniden açar. Harita ana sayfadaki haritanın sınırlarını kullanır. */
(function () {
  const SVG = "http://www.w3.org/2000/svg";

  /* Kendiliğinden ne zaman açılır: oyuncu lobide ve bu masanın tanıtımını henüz görmemiş. */
  const due = (state, seen) => Boolean(state?.opening) && state.player !== "dm" && state.lobby?.phase === "lobby" && !seen;

  function create(doc, win) {
    const byId = id => doc.getElementById(id);
    const box = byId("lore");
    let drawn = null, key = null, opener = null;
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

    function map(opening) {
      const picture = doc.createElement("img");
      picture.src = "/art/world-map.jpg";
      picture.alt = "Vaelthar haritası: " + opening.where;
      picture.width = 1600;
      picture.height = 1000;
      const board = svg("svg", {viewBox: "0 0 1600 1000", "aria-hidden": "true"});
      for (const link of doc.querySelectorAll(".home-lands .world-map a")) {
        const shape = link.querySelector(".map-land"), name = link.querySelector(".map-name");
        const here = name?.textContent === opening.region;
        if (shape) board.append(svg("path", {class: "map-land" + (here ? " is-here" : ""), d: shape.getAttribute("d")}));
        if (name) board.append(svg("text", {class: "map-name" + (here ? " is-here" : ""), x: name.getAttribute("x"), y: name.getAttribute("y")}, name.textContent));
      }
      if (opening.spot) {
        const [x, y] = opening.spot;
        board.append(svg("circle", {class: "lore-pin-glow", cx: x, cy: y, r: 34}), svg("circle", {class: "lore-pin", cx: x, cy: y, r: 13}));
      }
      return [picture, board];
    }

    function draw(opening) {
      if (drawn === opening.id) return;
      drawn = opening.id;
      byId("lore-map").replaceChildren(...map(opening));
      byId("lore-where").textContent = opening.where;
      byId("lore-land").textContent = "Maceran burada başlıyor · " + opening.region;
      byId("lore-place").textContent = opening.place;
      byId("lore-culture").textContent = opening.culture;
      byId("lore-people").replaceChildren(...opening.people.flatMap(person => {
        const name = doc.createElement("dt");
        name.textContent = person.name;
        const role = doc.createElement("small");
        role.textContent = person.role;
        name.append(role);
        const about = doc.createElement("dd");
        about.textContent = person.about;
        return [name, about];
      }));
    }

    function show() {
      box.hidden = false;
      box.scrollTop = 0;
      byId("table").inert = true;
      byId("lore-go").focus({preventScroll: true});
    }

    function close() {
      if (box.hidden) return;
      closed.add(key);
      try { win.localStorage.setItem(key, "1"); } catch { /* Private mode. */ }
      box.hidden = true;
      byId("table").inert = false;
      opener?.focus?.();
      opener = null;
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
        if (!opening?.people) { box.hidden = true; return; }
        draw(opening);
        const next = "vaelthar:lore:" + (state.local_room?.id || "fixed");
        if (key !== next) { key = next; box.hidden = true; }
        const inLobby = state.lobby?.phase === "lobby";
        byId("lore-map").hidden = !inLobby;   // oyunda harita bulunur ve açılır (DX68); burada baştan verilmez
        byId("lore-go").textContent = inLobby ? "Karakterini hazırla" : "Oyuna dön";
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
