/* Oyun içi dünya haritası: çizilmiş kıta ve toprakların yakın planı. Adlar ve yerleri
   tools/build_world_map.py'nin yazdığı harita/veri/yerler.json'dan gelir; 3B wiki haritası da onu okur.
   [data-open-map] düğmeleri ve ana sayfadaki haritanın toprakları bu pencereyi açar. */
(() => {
  /** Sahnenin geçtiği toprak: "Veradan · Korvath yolu" gibi bir metinden kimliği bulur. */
  const landIn = (text, lands) => lands.find(name => String(text || "").includes(name))?.toLowerCase() || "butun";
  if (typeof window !== "undefined") window.vaeltharWorldMap = { landIn };
  if (typeof document === "undefined" || !document.getElementById || !document.body) return;

  const el = (tag, text, props) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    return Object.assign(node, props || {});
  };
  const svg = (tag, attributes, text) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
    if (text !== undefined) node.textContent = text;
    return node;
  };
  let world = null;

  const dialog = el("dialog", undefined, { id: "map-dialog" });
  dialog.setAttribute("aria-labelledby", "map-title");
  const head = el("header"), title = el("h3", "Vaelthar", { id: "map-title" });
  const tabs = el("div", undefined, { className: "map-tabs" });
  tabs.setAttribute("role", "group");
  tabs.setAttribute("aria-label", "Topraklar");
  const close = el("button", "Kapat", { type: "button", className: "map-close" });
  const view = el("div", undefined, { className: "map-view", tabIndex: 0 });
  view.setAttribute("role", "region");
  view.setAttribute("aria-label", "Harita");
  const note = el("div", undefined, { className: "map-note" });
  note.setAttribute("aria-live", "polite");
  head.append(title, tabs, close);
  dialog.append(head, view, note);
  document.body.append(dialog);

  function tell(name, text, page) {
    note.replaceChildren(el("p"));
    note.firstChild.append(el("strong", name), " " + text);
    if (page) note.append(el("a", "Wiki'de oku", { href: page, target: "_blank", rel: "noopener" }));
  }

  function show(key) {
    const plan = world.cizim[key] || world.cizim.butun, [left, top, wide, tall] = plan.kutu, unit = wide / 1600;
    const land = world.topraklar.find(item => item.ad.toLowerCase() === key);
    title.textContent = land ? land.ad : "Vaelthar";
    for (const tab of tabs.children) {
      tab.setAttribute("aria-pressed", String(tab.dataset.land === key));
      if (tab.dataset.land === key) tabs.scrollLeft = tab.offsetLeft - tabs.offsetLeft - (tabs.clientWidth - tab.offsetWidth) / 2;
    }
    const picture = el("img", undefined, { src: "/art/" + plan.resim, alt: "", width: 1600, height: 1000 });
    const board = svg("svg", { viewBox: plan.kutu.join(" "), role: "group", "aria-label": title.textContent + " haritası" });
    board.style.setProperty("--unit", unit);
    if (!land) for (const item of world.topraklar) {
      const area = svg("a", { role: "button", tabindex: 0, "aria-label": item.ad + ", yakından bak" });
      const middle = plan.topraklar[item.ad];
      area.append(svg("path", { class: "map-land", d: "M" + item.sinir.map(point => point.join()).join(" ") + "Z" }),
        svg("text", { class: "map-name", x: middle[0], y: middle[1] }, item.ad));
      act(area, () => show(item.ad.toLowerCase()));
      board.append(area);
    }
    for (const spot of plan.adlar) {
      const about = world.yerler.find(item => item.id === spot.id);
      const label = svg("a", { role: "button", tabindex: 0, class: "map-spot" });
      if (!spot.id.startsWith("~")) label.append(svg("circle", { class: "map-ring", cx: about.x, cy: about.y, r: 24 * unit }));
      if (land && about.toprak !== land.ad) label.classList.add("is-outside");
      label.append(svg("text", { class: "map-city" + (spot.onem > 1 ? " is-small" : ""), x: spot.x, y: spot.y, "text-anchor": spot.hiza }, spot.ad));
      act(label, () => {
        for (const other of board.querySelectorAll(".is-chosen")) other.classList.remove("is-chosen");
        label.classList.add("is-chosen");
        tell(spot.ad, about.metin, spot.id.startsWith("~") ? "" : `/dunya/wiki/mekanlar/${spot.id}.html`);
      });
      board.append(label);
    }
    const map = el("div", undefined, { className: "world-map" });
    map.append(picture, board);
    view.replaceChildren(map);
    view.classList.toggle("is-whole", !land);
    if (!land) {
      // telefonda kıta enine sığar, altındaki boşluğu toprakların listesi doldurur
      const list = el("ul", undefined, { className: "map-lands" });
      for (const item of world.topraklar) {
        const row = el("li"), button = el("button", undefined, { type: "button" });
        button.append(el("strong", item.ad), el("span", item.metin));
        button.addEventListener("click", () => show(item.ad.toLowerCase()));
        row.append(button); list.append(row);
      }
      view.append(list);
    }
    // telefonda yakın plan ekrandan geniştir: toprağın kendi yerlerini ortala
    const xs = plan.adlar.filter(spot => land && spot.toprak === land.ad).map(spot => spot.x);
    const middle = xs.length ? ((Math.min(...xs) + Math.max(...xs)) / 2 - left) / wide : 0.5;
    view.scrollLeft = map.scrollWidth * middle - view.clientWidth / 2;
    if (land) tell(land.ad, land.metin + ". Bir yerin adına dokun.", `/dunya/wiki/mekanlar/${key}.html`);
    else tell("Altı toprak.", "Yakından bakmak için birine dokun.", "/harita/");
    if (!land) note.lastChild.textContent = "3B haritayı aç";
    dialog.dataset.view = `${left},${top},${wide},${tall}`;
  }
  function act(node, run) {
    node.addEventListener("click", run);
    node.addEventListener("keydown", event => {
      if (event.key === "Enter" || event.key === " ") { event.preventDefault(); run(); }
    });
  }

  async function open(key) {
    dialog.showModal?.();
    if (!world) {
      note.replaceChildren(el("p", "Harita açılıyor…"));
      try {
        const response = await fetch("/harita/veri/yerler.json");
        if (!response.ok) throw new Error();
        world = await response.json();
      } catch {
        note.replaceChildren(el("p", "Harita yüklenemedi. Pencereyi kapatıp yeniden aç."));
        return;
      }
      for (const [land, name] of [["butun", "Bütün kıta"], ...world.topraklar.map(item => [item.ad.toLowerCase(), item.ad])]) {
        const tab = el("button", name, { type: "button" });
        tab.dataset.land = land;
        tab.addEventListener("click", () => show(land));
        tabs.append(tab);
      }
    }
    show(key || landIn(document.getElementById("scene-land")?.textContent, world.topraklar.map(item => item.ad)));
  }

  close.addEventListener("click", () => dialog.close?.());
  for (const button of document.querySelectorAll("[data-open-map]")) button.addEventListener("click", () => {
    // Masada sisli harita büyür; bütün kıta yalnız ana sayfada ve masanın yeri bilinmiyorsa açılır.
    if (button.closest("#table") && window.roomMinimap?.ready()) window.roomMinimap.grow(true);
    else open();
  });
  // Ana sayfa: toprağa tıklayınca bölge sayfasına gitmek yerine yakın plan açılır (yeni sekme kısayolları bozulmaz).
  for (const link of document.querySelectorAll(".home-lands .world-map a")) link.addEventListener("click", event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || !dialog.showModal) return;
    event.preventDefault();
    open(link.getAttribute("href").split("#")[1]);
  });
})();
