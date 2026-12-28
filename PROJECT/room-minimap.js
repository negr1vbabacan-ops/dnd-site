/* Köşedeki sisli harita, mürekkep çizimi (tools/render_ink_map.py). Sis kademeli açılır: adı duyulan yer ad olarak durur,
   anlatılan yerin çevresi incelir, gidilen yer bütünüyle açılır. Her yeni bilgi haritanın altında kısa bir haberle bildirilir.
   Sürükle: gez, tekerlek: yakınlaş, M: büyüt ya da küçült, sol üstteki ok: sayfanın altındaki sekmeye saklan.
   Bir yere tıkla: harita büyür, o yerin açıklaması altında açılır.
   Büyük haritada gidilen toprağın yakın çizimi, yürünen yol ve köprü, iskele gibi küçük yerler de görünür. */
(() => {
  const WIDE = 1600, TALL = 1000, CLOSEST = 220, NAMED = 520, SEEN = 3, TOLD = 2;
  /** Bilgi kademesine göre sisin açıldığı yarıçap ve açıklığı. */
  const OPEN = { 1: [44, .45], 2: [92, .8], 3: [128, 1] };
  /** Haritanın çizdiği toprağın sisi: üst üste binen çizgiler kenarı yumuşatır; bulanıklık süzgeci sürüklerken yavaştı. */
  const HAZE = Array.from({ length: 10 }, (_, index) => index * 9);
  const NEWS_SECONDS = 11, NEWS_MOST = 2;
  /** Küçük yerlerin işaretleri; 24 birimlik kutuya çizilir. */
  const SIGNS = {
    kopru: "M3 15c4-7 14-7 18 0M3 9h18M8 9v3M16 9v3M12 9v1", iskele: "M12 4v16M6 8h12M6 14h12M6 8v9M18 8v9", gemi: "M4 15h16l-3 5H7zM12 4v11M12 5l6 7h-6",
    set: "M4 8v12M9 6v14M14 6v14M19 8v12M3 12h18", kule: "M8 20V8h8v12M7 8V4h2v2h2V4h2v2h2V4h2v4M12 20v-4", koy: "M3 12l6-6 6 6M5 11v9h8v-9M15 12l3-3 3 3v8h-6",
    tarla: "M12 20V8M12 12c-4 0-5-3-5-5 4 0 5 2 5 5zM12 16c4 0 5-3 5-5-4 0-5 2-5 5z", su: "M3 9c3-3 6 3 9 0s6 3 9 0M3 15c3-3 6 3 9 0s6 3 9 0", tas: "M6 20V9l3-4 2 4v11M14 20v-8l2-3 3 3v8M3 20h18",
    agac: "M12 21v-7M12 3l6 11H6z", yarik: "M14 3l-5 7 4 2-5 9", yol: "M8 21c0-6 8-5 8-10 0-4-5-3-5-8" };

  /** Gidilen yerlerin çizimi; sunucu gidilmemiş yerin türünü göndermez, o yer boş bir halkadır. */
  const TOWNS = {
    baskent: "M2 21V11h2V9h2v2h1V6h1V4h2v2h1l1-4 1 4h1V4h2v2h1v5h1V9h2v2h2v10h-7v-4a3 3 0 0 0-6 0v4z",
    sehir: "M2 21v-8l3-3 3 3V9l2-5 2 5v4h2V9l3-3 3 3v4l2 1v7h-8v-4h-4v4z",
    liman: "M3 17v-7l3-3 3 3V7l3-5 3 5v4h1l3-3 3 3v6zM2 19c2-2 4 2 6 0s4 2 6 0 4 2 8 0v2c-4 2-6-2-8 0s-4-2-6 0-4-2-6 0z",
    ocak: "M1 21L9 6l3 5 2-3 9 13h-8v-5h-5v5z", gecit: "M3 21V6h3V3h3v3h6V3h3v3h3v15h-5v-7a4 4 0 0 0-8 0v7z",
    manastir: "M3 21v-9h4V8l3-3V3.5H8V2h2V0h1.5v2h2v1.5h-2V5l3 3v4h6v9h-6v-4h-4v4z",
    rasathane: "M4 21v-9a8 8 0 0 1 16 0v9zM11 3l9-3 1 2-8 3z", harabe: "M3 21V9l2 2V6l3 4v4l3-1V4l2 3 1-2v9l3 2v-3l3 3v5z" };

  /** Görünen kutu haritanın dışına taşmaz; en boy oranı korunur. Saf işlev. */
  function fit(box, ratio) {
    const wide = Math.min(Math.max(box.wide, CLOSEST), WIDE, TALL * ratio), tall = wide / ratio;
    const clamp = (value, most) => Math.min(Math.max(value, 0), Math.max(most, 0));
    return { x: clamp(box.x, WIDE - wide), y: clamp(box.y, TALL - tall), wide, tall };
  }
  /** Tekerlek: imlecin altındaki nokta yerinde kalır. */
  function zoom(box, factor, at, ratio) {
    const next = fit({ ...box, wide: box.wide * factor }, ratio);
    return fit({ ...next, x: box.x + (box.wide - next.wide) * at.x, y: box.y + (box.tall - next.tall) * at.y }, ratio);
  }
  /** Gidilen iki yer arasındaki yol, düz bir çizgi yerine hafif bir yay. Saf işlev. */
  const road = spots => spots.slice(1).map((to, index) => {
    const from = spots[index], bend = index % 2 ? -.14 : .14;
    return `M${from.x} ${from.y}Q${Math.round((from.x + to.x) / 2 + (to.y - from.y) * bend)} ${Math.round((from.y + to.y) / 2 - (to.x - from.x) * bend)} ${to.x} ${to.y}`;
  }).join("");
  /** Yeni öğrenilenler: ``seen`` oyuncuya daha önce bildirilen kademeler. Saf işlev; metinler ekrana aynen yazılır. */
  function learned(seen, known, mapped) {
    const news = known.filter(item => item.level > (seen[item.id] || 0) && (mapped || item.level < SEEN)).map(item => ({
      id: item.id, level: item.level,
      title: item.level === SEEN ? "Haritada açıldı: " + item.ad : item.level === TOLD ? "Artık bilgin var: " + item.ad : "Adını duydun: " + item.ad,
      text: item.level === SEEN ? (item.near ? "Çevresindeki " + item.near + " küçük yer de işaretlendi." : "") : item.said || "",
    }));
    if (mapped && !seen.map) news.unshift({ id: "", level: SEEN, title: "Artık bir haritan var", text: "Bulunduğun toprağın dağları, nehirleri ve yolları göründü." });
    if (news.length <= NEWS_MOST) return news;
    const rest = news.slice(NEWS_MOST - 1);
    return [...news.slice(0, NEWS_MOST - 1), { id: "", level: 1, title: rest.length + " yer daha öğrendin", text: rest.map(item => known.find(place => place.id === item.id)?.ad).filter(Boolean).join(", ") }];
  }
  const around = (spot, wide, ratio) => fit({ x: spot.x - wide / 2, y: spot.y - wide / ratio / 2, wide }, ratio);
  if (typeof window !== "undefined") window.roomMinimapMath = { fit, zoom, around, road, learned };
  if (typeof document === "undefined" || !document.getElementById?.("table")) return;

  const svg = (tag, attributes = {}, ...children) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
    node.append(...children);
    return node;
  };
  const icon = path => svg("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }, svg("path", { d: path }));
  const button = (name, label, path) => {
    const node = document.createElement("button");
    node.type = "button";
    node.className = name;
    node.setAttribute("aria-label", label);
    node.title = label;
    node.append(icon(path));
    return node;
  };

  const panel = document.createElement("section");
  panel.className = "minimap";
  panel.id = "minimap";
  panel.hidden = true;
  panel.setAttribute("aria-label", "Harita");
  const hide = button("minimap-hide", "Haritayı sakla", "M7 7l10 10M17 9v8H9");
  const size = button("minimap-size", "Haritayı büyüt (M)", "M14 4h6v6M20 4l-7 7M10 20H4v-6M4 20l7-7");
  const holes = svg("g"), thinned = svg("g"), sheets = svg("g"), lands = svg("g", { class: "minimap-lands" }), way = svg("path", { class: "minimap-way" }), small = svg("g", { class: "minimap-small" }), marks = svg("g");
  // Yolun üstündeki sis: üst üste binen üç kalınlık, kenarı yumuşatır.
  const trodden = [70, 48, 26].map(wide => svg("path", { class: "minimap-trodden", "stroke-width": wide }));
  // Sis düz bir örtü değil: altından dağların ve kıyının karaltısı seçilir, adı ve ayrıntısı seçilmez. Üstünde soluk kümeler durur. Durağandır, her karede yeniden çizilmez.
  const clouds = Array.from({ length: 46 }, (_, index) => svg("ellipse", {
    cx: (index * .7549 % 1) * WIDE, cy: (index * .5698 % 1) * TALL, rx: 90 + (index * 53) % 120, ry: 34 + (index * 31) % 46, fill: "url(#minimap-cloud)",
  }));
  const board = svg("svg", { role: "group", "aria-label": "Bildiğin yerlerin haritası" },
    svg("defs", {},
      svg("radialGradient", { id: "minimap-hole" }, svg("stop", { offset: "0" }), svg("stop", { offset: ".55" }), svg("stop", { offset: "1", "stop-opacity": "0" })),
      svg("linearGradient", { id: "minimap-mist", x2: "1", y2: "1" }, svg("stop", { offset: "0", "stop-color": "#4A3B2E" }), svg("stop", { offset: ".5", "stop-color": "#3A2E25" }), svg("stop", { offset: "1", "stop-color": "#4E3D30" })),
      svg("radialGradient", { id: "minimap-cloud" }, svg("stop", { offset: "0", "stop-color": "#C9B28E", "stop-opacity": ".2" }), svg("stop", { offset: "1", "stop-color": "#C9B28E", "stop-opacity": "0" })),
      svg("mask", { id: "minimap-seen", maskUnits: "userSpaceOnUse", x: 0, y: 0, width: WIDE, height: TALL }, svg("rect", { width: WIDE, height: TALL, fill: "#fff" }), thinned, ...trodden, holes)),
    svg("image", { href: "/art/ink-map.jpg", width: WIDE, height: TALL }), sheets,
    svg("g", { mask: "url(#minimap-seen)" }, svg("rect", { width: WIDE, height: TALL, fill: "url(#minimap-mist)", "fill-opacity": ".88" }), ...clouds), lands, way, small, marks);
  const card = document.createElement("div");
  card.className = "minimap-card";
  const rose = svg("svg", { class: "minimap-rose", viewBox: "0 0 80 92", "aria-hidden": "true" },
    svg("circle", { cx: 40, cy: 52, r: 27 }), svg("circle", { cx: 40, cy: 52, r: 22 }), svg("path", { d: "M40 17l5 30 30 5-30 5-5 30-5-30-30-5 30-5z" }), svg("text", { x: 40, y: 12 }, "K"));
  card.setAttribute("aria-live", "polite");
  panel.append(board, rose, card, hide, size);
  const tab = document.createElement("button");
  tab.type = "button";
  tab.className = "minimap-tab";
  tab.textContent = "Harita";
  tab.hidden = true;
  const notes = document.createElement("div");
  notes.className = "minimap-news";
  notes.setAttribute("role", "status");
  document.body.append(panel, tab, notes);

  let told = null;
  let map = null, box = null, shown = "", without = false, chosen = "";
  let away = false;
  try { away = localStorage.getItem("vaelthar:minimap") === "away"; } catch { /* Private mode. */ }
  const large = () => panel.classList.contains("is-large");
  const ratio = () => (board.clientWidth || 264) / (board.clientHeight || 165);

  function draw() {
    if (!box) return;
    board.setAttribute("viewBox", [box.x, box.y, box.wide, box.tall].join(" "));
    // Yazılar ve noktalar yakınlaşınca büyümez: ekranda hep aynı boydadır.
    const unit = box.wide / (board.clientWidth || 264);
    for (const mark of [...marks.children, ...small.children, ...lands.children]) {
      const boy = unit * (large() ? (mark.parentNode === marks ? 1.15 : 1) : mark.parentNode === small ? .72 : .85);
      mark.setAttribute("transform", `translate(${mark.dataset.x} ${mark.dataset.y}) scale(${boy})`);
    }
    way.style.strokeWidth = 3 * unit;
    way.style.strokeDasharray = `${9 * unit} ${8 * unit}`;
    // Küçük yerlerin adı yalnız yakından okunur; uzaktan işareti kalır.
    panel.classList.toggle("is-near", large() && box.wide < NAMED);
    // Üst üste binen adlardan önce seçilenin, bulunulan yerin, sonra son gidilenlerin adı kalır; yakınlaşınca hepsi açılır.
    const kept = [];
    const weight = mark => 2 * mark.classList.contains("is-chosen") + mark.classList.contains("is-here");
    const named = [...[...marks.children].reverse(), ...(large() ? small.children : [])].sort((a, b) => weight(b) - weight(a));
    for (const mark of named) {
      const name = mark.querySelector(".minimap-name"), area = name.getBoundingClientRect();
      if (!area.width) continue;
      const free = kept.every(other => area.right < other.left || area.left > other.right || area.bottom < other.top || area.top > other.bottom);
      name.style.opacity = free ? "" : "0";
      if (free) kept.push(area);
    }
  }
  function place() {
    panel.hidden = !map || (away && !large());
    tab.hidden = !map || !away || large();
  }
  function centre(id = map.here) {
    const here = [...map.places, ...(map.marks || [])].find(item => item.id === id);
    box = around(here, large() ? 480 : 320, ratio());
  }

  /** Seçilen yerin kartı. Gidilmemiş yerin açıklaması sunucudan hiç gelmez; yalnız duyulan söz yazar. */
  function choose(id) {
    const minor = (map.marks || []).find(item => item.id === id);
    const spot = minor || map.places.find(item => item.id === id) || map.places.find(item => item.id === map.here);
    chosen = spot.id;
    for (const mark of [...marks.children, ...small.children]) {
      mark.classList.toggle("is-chosen", mark.dataset.id === chosen);
      mark.setAttribute("aria-pressed", String(mark.dataset.id === chosen));
    }
    const line = (tag, text, name = "") => Object.assign(document.createElement(tag), { textContent: text, className: name });
    const words = document.createElement("div");
    const state = minor ? minor.near + " yakınında" : chosen === map.here ? "Buradasın" : spot.level === SEEN ? "Gittiğin yer" : spot.level === TOLD ? "Anlatılanları biliyorsun, gitmedin" : "Adını duydun, gitmedin";
    words.append(line("small", [spot.land, state].filter(Boolean).join(" · ")), line("h3", spot.ad),
      ...(minor ? [line("p", spot.metin)] : spot.level === SEEN ? [line("p", spot.about)] : spot.heard.map(said => line("p", said, "is-said"))));
    if (spot.trail?.length) {
      const list = document.createElement("ul");
      list.append(...spot.trail.map(said => line("li", said)));
      words.append(line("small", "Burada yaşadıkların"), list);
    }
    card.replaceChildren(...(spot.art ? [Object.assign(document.createElement("img"), { src: "/art/" + spot.art + "?w=640", alt: "" })] : []), words);
    draw();
  }

  function render(next) {
    // Oyun sürerken bulunan harita köşede açılarak gelir; sayfa haritayla yüklendiyse sessizce durur.
    panel.classList.toggle("is-found", Boolean(next) && (without || panel.classList.contains("is-found")));
    without = !next;
    map = next || null;
    if (!map) grow(false);
    place();
    const key = JSON.stringify(map);
    if (!map || key === shown) return;
    const moved = !shown || JSON.parse(shown)?.here !== map.here;
    shown = key;
    holes.replaceChildren(...map.places.map(item => svg("circle", { cx: item.x, cy: item.y, r: OPEN[item.level][0], fill: "url(#minimap-hole)", "fill-opacity": OPEN[item.level][1] })));
    thinned.replaceChildren(...(map.sheets || []).flatMap(({ edge }) => HAZE.map(wide => svg("polygon", { points: edge.join(" "), "stroke-width": wide }))));
    // Yakın çizimler ağırdır: yalnız harita ilk büyütüldüğünde yüklenir.
    if (large()) detail();
    const walked = road((map.way || []).map(id => map.places.find(item => item.id === id)));
    for (const line of [way, ...trodden]) line.setAttribute("d", walked);
    lands.replaceChildren(...(map.sheets || []).map(({ land, at }) => {
      const name = svg("g", {}, svg("text", {}, land));
      [name.dataset.x, name.dataset.y] = at;
      return name;
    }));
    small.replaceChildren(...(map.marks || []).map(item => {
      const mark = svg("g", { role: "button", tabindex: large() ? 0 : -1, "aria-label": item.ad }, svg("circle", { class: "minimap-touch", r: 15 }),
        svg("circle", { class: "minimap-seat", r: 11 }), svg("path", { d: SIGNS[item.tur] || SIGNS.tas, transform: "scale(.62) translate(-12 -12)" }), svg("g", { class: "minimap-name" }, svg("text", { y: 25 }, item.ad)));
      Object.assign(mark.dataset, { id: item.id, x: item.x, y: item.y });
      return mark;
    }));
    marks.replaceChildren(...map.places.map(item => {
      const here = item.id === map.here;
      const mark = svg("g", { class: here ? "is-here" : item.level === SEEN ? "is-seen" : item.level === TOLD ? "is-told" : "is-heard", role: "button", tabindex: large() ? 0 : -1, "aria-label": item.ad },
        svg("circle", { class: "minimap-touch", r: 20 }), item.level === SEEN ? svg("path", { class: "minimap-town", d: TOWNS[item.kind] || TOWNS.sehir, transform: "scale(1.35) translate(-12 -14)" }) : svg("circle", { class: "minimap-dot", r: 5 }),
        ribbon(item.ad, item.level === SEEN ? -24 : -15));
      if (item.trail?.length) mark.append(svg("path", { class: "minimap-star", d: "M29-9l2.4 6.6L38 0l-6.6 2.4L29 9l-2.4-6.6L20 0l6.6-2.4z" }));
      if (here) mark.append(svg("circle", { class: "minimap-pulse", r: 22 }));
      mark.dataset.id = item.id;
      mark.dataset.x = item.x;
      mark.dataset.y = item.y;
      return mark;
    }));
    board.setAttribute("aria-label", "Bulunduğun yer: " + map.places.find(item => item.id === map.here).ad
      + ". Bildiğin yerler: " + map.places.map(item => item.ad).join(", "));
    if (moved) centre();
    choose(moved ? map.here : chosen);
  }

  /** Adın yazıldığı parşömen şerit. */
  function ribbon(name, y) {
    const half = name.length * 4.4 + 12;
    return svg("g", { class: "minimap-name", transform: `translate(0 ${y})` },
      svg("path", { d: `M${-half} -9l-13 4 6 7-6 8 16-2zM${half} -9l13 4-6 7 6 8-16-2z` }),
      svg("path", { d: `M${-half} -11Q0 -15 ${half} -11V7Q0 3 ${-half} 7z` }), svg("text", { y: 2 }, name));
  }

  function detail() {
    const wanted = map.sheets || [];
    if (sheets.children.length === wanted.length) return;
    sheets.replaceChildren(...wanted.map(({ art, box: [x, y, width, height] }) => svg("image", { href: "/art/" + art, x, y, width, height })));
  }

  function grow(on, id) {
    if (large() === on || (on && !map)) return;
    panel.classList.toggle("is-large", on);
    size.setAttribute("aria-label", on ? "Haritayı küçült (M)" : "Haritayı büyüt (M)");
    size.title = size.getAttribute("aria-label");
    hide.hidden = on;
    for (const mark of [...marks.children, ...small.children]) mark.setAttribute("tabindex", on ? 0 : -1);
    if (on) detail();
    place();
    if (map) { centre(on ? id : undefined); choose(id); }
  }
  function stow(on) {
    away = on;
    try { localStorage.setItem("vaelthar:minimap", on ? "away" : "open"); } catch { /* Private mode. */ }
    place();
    if (!on && map) { centre(); draw(); }
    (on ? tab : hide).focus();
  }

  /** Yeni öğrenilen yerin haberi. Neyin bildirildiği bu tarayıcıda durur; sayfa yenilenince aynı haber yeniden çıkmaz. */
  function news(known, table) {
    if (!known) return;
    const key = "vaelthar:map-news:" + table;
    if (told?.key !== key) {
      told = { key, levels: {} };
      try { told.levels = JSON.parse(localStorage.getItem(key)) || {}; } catch { /* Private mode. */ }
      notes.replaceChildren();
    }
    const fresh = learned(told.levels, known, Boolean(map));
    if (!fresh.length && known.every(item => told.levels[item.id] >= item.level)) return;
    for (const item of known) told.levels[item.id] = Math.max(item.level, told.levels[item.id] || 0);
    if (map) told.levels.map = 1;
    try { localStorage.setItem(key, JSON.stringify(told.levels)); } catch { /* Private mode. */ }
    for (const item of fresh) announce(item);
    while (notes.children.length > NEWS_MOST) notes.firstChild.remove();
  }
  function announce(item) {
    // Aynı yerin yeni haberi eskisinin yerine geçer.
    if (item.id) [...notes.children].find(other => other.dataset.id === item.id)?.remove();
    const note = document.createElement("button");
    note.dataset.id = item.id;
    note.type = "button";
    note.append(icon(SIGNS.yol), Object.assign(document.createElement("strong"), { textContent: item.title }), Object.assign(document.createElement("span"), { textContent: item.text }));
    note.addEventListener("click", () => {
      if (map) grow(true, map.places.some(place => place.id === item.id) ? item.id : map.here);
      note.remove();
    });
    notes.append(note);
    // Süre yalnız sekme görünürken ve imleç üstünde değilken işler.
    let left = NEWS_SECONDS;
    const clock = setInterval(() => {
      if (note.isConnected && (document.hidden || note.matches(":hover, :focus-visible") || --left > 0)) return;
      clearInterval(clock);
      note.remove();
    }, 1000);
  }

  hide.addEventListener("click", () => stow(true));
  tab.addEventListener("click", () => stow(false));
  size.addEventListener("click", () => grow(!large()));
  board.addEventListener("wheel", event => {
    event.preventDefault();
    const area = board.getBoundingClientRect();
    box = zoom(box, event.deltaY > 0 ? 1.18 : 1 / 1.18, { x: (event.clientX - area.left) / area.width, y: (event.clientY - area.top) / area.height }, ratio());
    draw();
  }, { passive: false });
  panel.addEventListener("animationend", event => { if (event.target === panel) panel.classList.remove("is-found"); });
  let grip = null;
  board.addEventListener("pointerdown", event => {
    if (event.button) return;
    grip = { x: event.clientX, y: event.clientY, box };
    board.setPointerCapture(event.pointerId);
  });
  board.addEventListener("pointermove", event => {
    if (!grip) return;
    const unit = box.wide / board.clientWidth;
    box = fit({ ...grip.box, x: grip.box.x - (event.clientX - grip.x) * unit, y: grip.box.y - (event.clientY - grip.y) * unit }, ratio());
    draw();
  });
  const pick = id => large() ? choose(id) : grow(true, id);
  board.addEventListener("pointerup", event => {
    const still = grip && Math.hypot(event.clientX - grip.x, event.clientY - grip.y) < 5;
    grip = null;
    // Sürüklemek için tutulan haritada tıklamanın hedefi hep haritadır; altındaki yer imleçten bulunur.
    const mark = still && document.elementFromPoint(event.clientX, event.clientY)?.closest(".minimap g[data-id]");
    if (mark) pick(mark.dataset.id);
  });
  board.addEventListener("pointercancel", () => { grip = null; });
  for (const group of [small, marks]) group.addEventListener("keydown", event => {
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    pick(event.target.closest("g[data-id]").dataset.id);
  });
  addEventListener("resize", () => { if (box) { box = fit(box, ratio()); draw(); } });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && large()) return grow(false);
    if (event.key.toLowerCase() !== "m" || event.ctrlKey || event.metaKey || event.altKey || event.repeat || !map) return;
    if (event.target?.closest?.("input, textarea, select, [contenteditable='true']") || document.querySelector("dialog[open]")) return;
    grow(!large());
  });
  window.roomMinimap = { render, grow, news };
})();
