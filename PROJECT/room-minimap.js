/* Köşedeki sisli harita. Gidilen yerin çevresi açılır, adı duyulan yer sisin üstünde ad olarak görünür.
   Sürükle: gez, tekerlek: yakınlaş, M: büyüt ya da küçült, sol üstteki ok: sayfanın altındaki sekmeye saklan. */
(() => {
  const WIDE = 1600, TALL = 1000, CLOSEST = 220, OPEN = 74;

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
  const around = (spot, wide, ratio) => fit({ x: spot.x - wide / 2, y: spot.y - wide / ratio / 2, wide }, ratio);
  if (typeof window !== "undefined") window.roomMinimapMath = { fit, zoom, around };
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
  const holes = svg("g"), marks = svg("g");
  // Sis düz bir örtü değil: üst üste binen soluk kümeler. Durağandır, her karede yeniden çizilmez.
  const clouds = Array.from({ length: 46 }, (_, index) => svg("ellipse", {
    cx: (index * .7549 % 1) * WIDE, cy: (index * .5698 % 1) * TALL, rx: 90 + (index * 53) % 120, ry: 34 + (index * 31) % 46, fill: "url(#minimap-cloud)",
  }));
  const board = svg("svg", { role: "img", "aria-label": "Bildiğin yerlerin haritası" },
    svg("defs", {},
      svg("radialGradient", { id: "minimap-hole" }, svg("stop", { offset: "0" }), svg("stop", { offset: ".55" }), svg("stop", { offset: "1", "stop-opacity": "0" })),
      svg("linearGradient", { id: "minimap-mist", x2: "1", y2: "1" }, svg("stop", { offset: "0", "stop-color": "#4B4C4E" }), svg("stop", { offset: ".5", "stop-color": "#35363A" }), svg("stop", { offset: "1", "stop-color": "#47464A" })),
      svg("radialGradient", { id: "minimap-cloud" }, svg("stop", { offset: "0", "stop-color": "#8B8C90", "stop-opacity": ".42" }), svg("stop", { offset: "1", "stop-color": "#8B8C90", "stop-opacity": "0" })),
      svg("mask", { id: "minimap-seen", maskUnits: "userSpaceOnUse", x: 0, y: 0, width: WIDE, height: TALL }, svg("rect", { width: WIDE, height: TALL, fill: "#fff" }), holes)),
    svg("image", { href: "/art/world-map.jpg", width: WIDE, height: TALL }),
    svg("g", { mask: "url(#minimap-seen)" }, svg("rect", { width: WIDE, height: TALL, fill: "url(#minimap-mist)", "fill-opacity": ".97" }), ...clouds), marks);
  panel.append(board, hide, size);
  const tab = document.createElement("button");
  tab.type = "button";
  tab.className = "minimap-tab";
  tab.textContent = "Harita";
  tab.hidden = true;
  document.body.append(panel, tab);

  let map = null, box = null, shown = "", without = false;
  let away = false;
  try { away = localStorage.getItem("vaelthar:minimap") === "away"; } catch { /* Private mode. */ }
  const large = () => panel.classList.contains("is-large");
  const ratio = () => (panel.clientWidth || 264) / (panel.clientHeight || 165);

  function draw() {
    if (!box) return;
    board.setAttribute("viewBox", [box.x, box.y, box.wide, box.tall].join(" "));
    // Yazılar ve noktalar yakınlaşınca büyümez: ekranda hep aynı boydadır.
    const unit = box.wide / (panel.clientWidth || 264);
    for (const mark of marks.children) mark.setAttribute("transform", `translate(${mark.dataset.x} ${mark.dataset.y}) scale(${unit})`);
    // Üst üste binen adlardan önce bulunulan yerin, sonra son gidilenlerin adı kalır; yakınlaşınca hepsi açılır.
    const kept = [];
    for (const mark of [...marks.children].reverse().sort((a, b) => b.classList.contains("is-here") - a.classList.contains("is-here"))) {
      const name = mark.querySelector("text"), area = name.getBoundingClientRect();
      const free = kept.every(other => area.right < other.left || area.left > other.right || area.bottom < other.top || area.top > other.bottom);
      name.style.opacity = free ? "" : "0";
      if (free) kept.push(area);
    }
  }
  function place() {
    panel.hidden = !map || (away && !large());
    tab.hidden = !map || !away || large();
  }
  function centre() {
    const here = map.places.find(item => item.id === map.here);
    box = around(here, large() ? 620 : 400, ratio());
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
    holes.replaceChildren(...map.places.filter(item => item.seen).map(item => svg("circle", { cx: item.x, cy: item.y, r: OPEN, fill: "url(#minimap-hole)" })));
    marks.replaceChildren(...map.places.map(item => {
      const here = item.id === map.here;
      const mark = svg("g", { class: here ? "is-here" : item.seen ? "is-seen" : "is-heard" }, svg("circle", { r: here ? 6 : 4 }), svg("text", { y: -12 }, item.ad));
      if (here) mark.append(svg("circle", { class: "minimap-pulse", r: 14 }));
      mark.dataset.x = item.x;
      mark.dataset.y = item.y;
      return mark;
    }));
    board.setAttribute("aria-label", "Bulunduğun yer: " + map.places.find(item => item.id === map.here).ad
      + ". Bildiğin yerler: " + map.places.map(item => item.ad).join(", "));
    if (moved) centre();
    draw();
  }

  function grow(on) {
    if (large() === on) return;
    panel.classList.toggle("is-large", on);
    size.setAttribute("aria-label", on ? "Haritayı küçült (M)" : "Haritayı büyüt (M)");
    size.title = size.getAttribute("aria-label");
    hide.hidden = on;
    place();
    if (map) { centre(); draw(); }
  }
  function stow(on) {
    away = on;
    try { localStorage.setItem("vaelthar:minimap", on ? "away" : "open"); } catch { /* Private mode. */ }
    place();
    if (!on && map) { centre(); draw(); }
    (on ? tab : hide).focus();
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
  for (const name of ["pointerup", "pointercancel"]) board.addEventListener(name, () => { grip = null; });
  addEventListener("resize", () => { if (box) { box = fit(box, ratio()); draw(); } });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && large()) return grow(false);
    if (event.key.toLowerCase() !== "m" || event.ctrlKey || event.metaKey || event.altKey || event.repeat || !map) return;
    if (event.target?.closest?.("input, textarea, select, [contenteditable='true']") || document.querySelector("dialog[open]")) return;
    grow(!large());
  });
  window.roomMinimap = { render, grow, ready: () => Boolean(map) };
})();
