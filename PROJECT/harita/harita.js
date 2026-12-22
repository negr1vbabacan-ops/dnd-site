// 3B haritanın kumandası: kamera, iğneler, paneller, yer kartı. Sahne arazi.js'te kurulur.
import { MapControls } from "./three.min.js";
import {
  T, W, H, $, DEFAULTS, settings, calm, level, shared, loadHeights, setHeights, json, texture, heightAt, place,
  buildGround, buildSea, buildTrees, thin, buildHouses, buildRoads, buildShips, buildLamps, layName, sun, sky, lightFor, PAGE,
} from "./arazi.js";

const ICONS = {
  baskent: ["Başkent", "M4 18V9l4 3 4-7 4 7 4-3v9z"], sehir: ["Şehir", "M4 20V10l5-4 5 4v10M14 20V8h6v12M3 20h18M8 14h2"],
  liman: ["Liman", "M12 8v12M5 13c0 4 3 7 7 7s7-3 7-7M8 11h8M12 4a2 2 0 1 0 0 4 2 2 0 0 0 0-4"], koy: ["Köy", "M4 12l8-7 8 7M6 10v9h12v-9M10 19v-5h4v5"],
  kale: ["Kale", "M5 20V6h3v3h3V6h2v3h3V6h3v14zM10 20v-5h4v5"], manastir: ["Manastır", "M12 3v7M9 6h6M6 20v-7l6-4 6 4v7zM11 20v-4h2v4"],
  ocak: ["Ocak", "M5 19L14 8M10 5c4 0 8 3 9 8M4 20h7"], gecit: ["Geçit", "M5 20V11a7 7 0 0 1 14 0v9M9 20v-8a3 3 0 0 1 6 0v8M3 20h18"],
  harabe: ["Harabe ve kalıntı", "M5 20V6l3 2v12M11 20V10l3-2v12M17 20v-6l3 2v4M3 20h18"], ada: ["Ada", "M3 17c3-2 5 2 8 0s6 2 10 0M7 14c1-5 8-6 10 0"],
  bataklik: ["Bataklık", "M4 18h16M7 18V9M12 18V6M17 18v-8M7 9c-1-2 0-3 0-4M12 6c1-1 1-2 0-3"], dag: ["Dağ", "M3 19l6-11 4 6 2-3 6 8z"],
  vaha: ["Vaha", "M12 20c0-5 0-7 1-10M13 10c-3-4-7-3-8-1M13 10c3-4 7-2 7 1M13 10c0-4-2-6-4-6M6 20h12"], konak: ["Konak", "M3 20V11l5-4 5 4M13 20V8l4-3 4 3v12zM3 20h18"],
  rasathane: ["Rasathane", "M5 20v-7a7 7 0 0 1 14 0v7zM12 13l5-7M3 20h18"], ova: ["Ova", "M3 16c4-3 6 1 9-1s5-2 9 0M3 20c4-3 6 1 9-1s5-2 9 0M8 11V6M12 10V5M16 11V6"],
};
const icon = (kind) => {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"), path = document.createElementNS(svg.namespaceURI, "path");
  svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("aria-hidden", "true");
  path.setAttribute("d", ICONS[kind][1]); svg.append(path);
  return svg;
};
const el = (name, text, parent) => { const node = document.createElement(name); if (text) node.textContent = text; parent?.append(node); return node; };

function flat(message) {
  $("veil").classList.add("is-gone"); $("stage").hidden = true; $("flat").hidden = false; $("flat-text").textContent = message;
  for (const id of ["compass", "scale"]) $(id).hidden = true;
  document.querySelector(".zoom").hidden = true;
  document.querySelector(".bar").hidden = true;
}

async function start() {
  let renderer;
  try {
    renderer = new T.WebGLRenderer({ canvas: $("stage"), antialias: true, powerPreference: "high-performance" });
  } catch {
    flat("Bu tarayıcı 3B haritayı açamıyor. Kıtanın çizilmiş hâlini görüyorsun.");
    return;
  }
  const [heights, scenery, world, ground, normal, mask] = await Promise.all([
    loadHeights(), json("sahne.json"), json("yerler.json"), texture(level.ground, T.SRGBColorSpace),
    texture("egim.jpg", T.NoColorSpace), texture("maske.jpg", T.NoColorSpace),
    document.fonts.load("600 40px 'Cormorant Garamond'", "Çığşö"), document.fonts.load("600 40px 'Cormorant Garamond'", "Abc"),
  ]);
  setHeights(heights);

  renderer.setPixelRatio(Math.min(devicePixelRatio, level.pixel));
  renderer.toneMapping = T.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.02;
  renderer.shadowMap.enabled = level.shadow > 0;
  renderer.shadowMap.type = T.PCFShadowMap;
  renderer.shadowMap.autoUpdate = false;

  const scene = new T.Scene();
  scene.background = PAGE;
  scene.add(sun, sun.target, sky, buildGround({ ground, normal, mask }), buildSea());
  buildRoads(scenery.yollar, scene, world.yerler.filter((spot) => !["dag", "ova", "gecit"].includes(spot.tur)));
  buildShips(scenery.gemiler, scene);
  buildTrees(scenery.agaclar, scene);
  buildHouses(scenery.yapilar, scene);
  const lamps = buildLamps(scenery.isiklar, scene);
  const names = world.sular.map((l) => layName(l.ad, l.kemer, l.boy));
  scene.add(...names);
  sun.castShadow = level.shadow > 0;
  sun.shadow.mapSize.set(level.shadow || 512, level.shadow || 512);
  sun.shadow.bias = -0.0006; sun.shadow.normalBias = 0.35;

  // ---- kamera
  const camera = new T.PerspectiveCamera(38, 1, 2, 6000);
  const controls = new MapControls(camera, renderer.domElement);
  Object.assign(controls, { enableDamping: !calm, dampingFactor: 0.09, minDistance: 70, maxDistance: 1750, minPolarAngle: 0.12, maxPolarAngle: 1.18, zoomToCursor: true, screenSpacePanning: false });
  const HOME = { target: new T.Vector3(0, 0, 20), away: 1480, tilt: 0.62, turn: 0 };
  const eyeFrom = ({ target, away, tilt, turn }) => new T.Vector3().setFromSphericalCoords(away, tilt, turn).add(target);
  const fit = () => Math.max(1, 1.55 / camera.aspect);
  // dik ekranda kıta enine sığar, kamera tepeye yaklaşır; deniz ekranın kalanını doldurur
  const home = () => ({ ...HOME, away: HOME.away * fit() * (camera.aspect < 1 ? 0.88 : 1), tilt: camera.aspect < 1 ? 0.3 : HOME.tilt });
  let flight = null, dirty = true;
  function fly(to, quick = calm) {
    const from = { target: controls.target.clone(), away: controls.getDistance(), tilt: controls.getPolarAngle(), turn: controls.getAzimuthalAngle() };
    const end = { ...from, ...to };
    end.turn = from.turn + Math.atan2(Math.sin(end.turn - from.turn), Math.cos(end.turn - from.turn));
    flight = { from, end, at: performance.now(), long: quick ? 1 : 1500 };
    dirty = true;
  }
  controls.addEventListener("start", () => { flight = null; });
  controls.addEventListener("change", () => {
    const t = controls.target, x = T.MathUtils.clamp(t.x, -W / 2, W / 2), z = T.MathUtils.clamp(t.z, -H / 2, H / 2);
    camera.position.x += x - t.x; camera.position.z += z - t.z; t.x = x; t.z = z;
    dirty = true;
  });

  // Açık kart ya da panel haritanın bir yanını örter: görüntü boş kalan yere kayar.
  const tabs = [...document.querySelectorAll("[data-panel]")], shift = { x: 0, y: 0 };
  function slide() {
    const w = innerWidth, h = innerHeight, card = $("card").hidden ? null : $("card").getBoundingClientRect();
    const panel = tabs.map((tab) => $(tab.dataset.panel)).find((node) => !node.hidden)?.getBoundingClientRect();
    const want = { x: 0, y: 0 };
    if (w < 700) want.y = card ? (h - card.top) / 2 - 52 : 0;
    else want.x = (card ? w - card.left : 0) / 2 - (panel ? panel.right : 0) / 2;
    const pace = calm || location.search.includes("dur") ? 1 : 0.14;
    for (const axis of ["x", "y"]) {
      const gap = want[axis] - shift[axis];
      if (Math.abs(gap) < 0.5) continue;
      shift[axis] += gap * pace; dirty = true;
    }
    if (dirty) camera.setViewOffset(w, h, shift.x, shift.y, w, h);
  }

  // ---- iğneler
  const pins = world.yerler.map((spot) => {
    const button = el("button", "", $("pins"));
    button.type = "button"; button.className = "pin" + (spot.onem === 1 ? " is-capital" : "");
    button.append(icon(spot.tur)); el("span", spot.ad, button);
    button.addEventListener("click", () => choose(spot));
    return { spot, button, at: place(spot.x, spot.y, spot.onem === 1 ? 26 : 13), wide: 0, on: false };
  });
  // Toprak adları: araziye değil ekrana yazılır, böylece her açıdan okunur.
  const titles = world.topraklar.map((l) => {
    const button = el("button", l.ad.toUpperCase(), $("pins"));
    button.type = "button"; button.className = "land";
    button.setAttribute("aria-label", `${l.ad}, toprağı göster`);
    button.addEventListener("click", () => visit(l.ad.toLowerCase()));
    return { button, at: place(...l.kemer[1], 6), on: false, slot: 0 };
  });
  // toprağından kopmadan kayabileceği yerler; hiçbiri boş değilse ad gizlenir
  const SLOTS = [[0, 0], [0, 40], [0, -40], [-60, 0], [60, 0], [-50, 40], [50, 40], [0, 66], [0, -66], [-95, 0], [95, 0], [-95, -34], [95, -34]];
  const fixed = [document.querySelector(".top"), $("compass"), document.querySelector(".zoom")];
  const eye = new T.Vector3();
  let chosen = null;
  function setPins() {
    const { clientWidth: w, clientHeight: h } = renderer.domElement, narrow = w < 700, away = controls.getDistance() / (narrow ? fit() * 0.75 : fit());
    const covers = [...fixed, $("card"), ...tabs.map((tab) => $(tab.dataset.panel))].filter((node) => node.offsetWidth);
    const taken = covers.map((node) => { const r = node.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; });
    const reach = narrow && away > 1300 ? 0 : away > 1050 ? 1 : away > 420 ? 2 : 3;
    $("ask").hidden = reach > 0 || covers.length > fixed.length;
    const clear = (box) => taken.every((b) => box[0] > b[2] || box[2] < b[0] || box[1] > b[3] || box[3] < b[1]);
    const spotOf = (at) => { eye.copy(at).project(camera); return [(eye.x + 1) * w / 2, (1 - eye.y) * h / 2]; };
    const move = (item, on, x, y, shift) => {
      if (on) item.button.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) translate(-50%, ${shift})`;
      if (on !== item.on) { item.on = on; item.button.classList.toggle("is-on", on); }
    };
    const setPin = (pin) => {
      const [x, y] = spotOf(pin.at), picked = pin.spot === chosen;
      pin.wide ||= pin.button.offsetWidth;
      const box = [x - pin.wide / 2 - 3, y - 62, x + pin.wide / 2 + 3, y + 2];
      const on = (picked || (pin.spot.onem <= reach && clear(box))) && eye.z < 1 && x > -60 && x < w + 60 && y > 0 && y < h + 60;
      if (on) taken.push(box);
      move(pin, on, x, y, "-100%");
    };
    // önce seçili yer ve başkentler, sonra toprak adları, kalan iğneler boş yere
    const first = (pin) => pin.spot === chosen || (pin.spot.onem === 1 && reach > 0);
    pins.filter(first).sort((a, b) => (b.spot === chosen) - (a.spot === chosen)).forEach(setPin);
    for (const title of titles) {
      const [x, y] = spotOf(title.at);
      title.size ||= [title.button.offsetWidth / 2, title.button.offsetHeight / 2];
      const boxAt = (i) => { const [dx, dy] = SLOTS[i], [a, b] = title.size; return [x + dx - a, y + dy - b, x + dx + a, y + dy + b]; };
      const fits = (i) => { const b = boxAt(i); return b[0] > 4 && b[2] < w - 4 && b[1] > 4 && b[3] < h - 4 && clear(b); };
      // yerinde kalabiliyorsa kalır; ad kamera dönerken zıplamasın
      const slot = away > 300 && eye.z < 1 && x > 0 && x < w && y > 60 && y < h ? (fits(title.slot) ? title.slot : SLOTS.findIndex((_, i) => fits(i))) : -1;
      if (slot >= 0) { const [l, t, r, b] = boxAt(slot); title.slot = slot; taken.push([l, t - 16, r, b + 16]); }
      move(title, slot >= 0, x + SLOTS[title.slot][0], y + SLOTS[title.slot][1], "-50%");
    }
    pins.filter((pin) => !first(pin)).forEach(setPin);
    for (const name of names) name.material.opacity = T.MathUtils.smoothstep(away, 200, 420) * (1 - T.MathUtils.smoothstep(controls.getPolarAngle(), 0.95, 1.12));
  }

  // ---- yer kartı
  const byId = Object.fromEntries(world.yerler.map((s) => [s.id, s])), land = Object.fromEntries(world.topraklar.map((l) => [l.ad.toLowerCase(), l]));
  const days = (n) => (n < 0.3 ? "4 saat" : n < 1 ? "yarım gün" : `${n} gün`);
  function show({ kind, title, text, art, roads = [], href }) {
    $("card-kind").textContent = kind; $("card-title").textContent = title; $("card-text").textContent = text;
    $("card-art").hidden = !art; if (art) $("card-art").src = `/art/scene-${art}.jpg`;
    $("card-roads").replaceChildren(...roads.flatMap(([to, n]) => [el("dt", to), el("dd", n)]));
    $("card-roads-title").hidden = !roads.length;
    $("card-link").hidden = !href; if (href) $("card-link").href = href;
    openPanel(null);
    $("card").hidden = false; $("card").scrollTop = 0;
    $("card-title").focus({ preventScroll: true });
  }
  function closeCard() {
    $("card").hidden = true; chosen = null; mark(); history.replaceState(null, "", location.pathname); dirty = true;
  }
  const mark = () => pins.forEach((p) => p.button.classList.toggle("is-chosen", p.spot === chosen));
  function choose(spot, quick) {
    chosen = spot; mark();
    const roads = world.yolculuk.filter((j) => j.includes(spot.id)).map(([a, b, n]) => [byId[a === spot.id ? b : a], n])
      .sort((a, b) => a[1] - b[1]).map(([to, n]) => [`${to.ad}${[to.id, spot.id].includes("rothek") ? " (deniz yolu)" : ""}`, days(n)]);
    show({ kind: `${ICONS[spot.tur][0]} · ${spot.toprak}`, title: spot.ad, text: spot.metin, roads,
      art: spot.resim, href: spot.id.startsWith("~") ? "" : `/dunya/wiki/mekanlar/${spot.id}.html` });
    history.replaceState(null, "", "#yer-" + spot.id.replace("~", ""));
    fly({ target: place(spot.x, spot.y), away: spot.onem === 1 ? 190 : 150, tilt: 0.92 }, quick);
  }
  function visit(name, quick) {
    const l = land[name], xs = l.sinir.map((p) => p[0]), ys = l.sinir.map((p) => p[1]);
    const mid = [(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2];
    chosen = null; mark();
    show({ kind: "Bölge", title: l.ad, text: l.metin, art: l.resim, href: `/dunya/wiki/mekanlar/${name}.html` });
    history.replaceState(null, "", "#" + name);
    fly({ target: place(...mid), away: Math.max(...xs) * 1.02 - Math.min(...xs) + 60, tilt: 0.82, turn: 0 }, quick);
  }
  $("card-close").addEventListener("click", closeCard);

  // ---- paneller
  function openPanel(id) {
    for (const tab of tabs) {
      const on = tab.dataset.panel === id;
      tab.setAttribute("aria-expanded", on); $(tab.dataset.panel).hidden = !on;
    }
  }
  for (const tab of tabs) tab.addEventListener("click", () => openPanel(tab.getAttribute("aria-expanded") === "true" ? null : tab.dataset.panel));
  addEventListener("keydown", (event) => {
    if (event.key === "Escape") { if (tabs.some((t) => t.getAttribute("aria-expanded") === "true")) openPanel(null); else if (!$("card").hidden) closeCard(); }
    if (event.target !== $("stage")) return;
    const step = controls.getDistance() * 0.08, move = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[event.key];
    if (move) {
      event.preventDefault();
      const turn = controls.getAzimuthalAngle(), delta = new T.Vector3(move[0], 0, move[1]).applyAxisAngle(new T.Vector3(0, 1, 0), turn);
      controls.target.add(delta); camera.position.add(delta); dirty = true;
    } else if (event.key === "+" || event.key === "=") zoom(0.7); else if (event.key === "-") zoom(1.4);
  });
  const fold = (s) => s.toLocaleLowerCase("tr").normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/ı/g, "i");
  function listPlaces() {
    const want = fold($("find").value.trim());
    $("place-list").replaceChildren();
    for (const l of world.topraklar) {
      const some = world.yerler.filter((s) => s.toprak === l.ad && fold(s.ad + " " + l.ad).includes(want));
      if (!some.length) continue;
      el("h3", l.ad, $("place-list"));
      const ul = el("ul", "", $("place-list"));
      const all = el("button", `Bütün ${l.ad}`, el("li", "", ul));
      all.type = "button"; all.addEventListener("click", () => visit(l.ad.toLowerCase()));
      for (const s of some) { const b = el("button", s.ad, el("li", "", ul)); b.type = "button"; b.addEventListener("click", () => choose(s)); }
    }
    if (!$("place-list").children.length) el("p", "Bu adla bir yer yok.", $("place-list"));
  }
  $("find").addEventListener("input", listPlaces); listPlaces();
  for (const kind of Object.keys(ICONS).filter((k) => world.yerler.some((s) => s.tur === k))) { const li = el("li", "", $("legend-list")); li.append(icon(kind)); el("span", ICONS[kind][0], li); }
  { const li = el("li", "", $("legend-list")); el("i", "", li).className = "dots"; el("span", "Yol", li); }

  // ---- ayarlar
  const save = () => { try { localStorage.setItem("vaelthar-harita", JSON.stringify(settings)); } catch { /* özel pencere */ } };
  let hour = 0, lit = -1;
  function applyTime(now) {
    if (settings.saat === "gercek") { const d = new Date(); hour = d.getHours() + d.getMinutes() / 60; }
    else if (settings.saat === "dongu") hour = (now / 4000 + 15) % 24;
    else hour = settings.saat === "gece" ? 23 : 15.6;
    if (Math.abs(hour - lit) > 0.04) { lit = hour; lightFor(hour); dirty = true; }
    const text = ["dongu", "gercek"].includes(settings.saat) ? `${String(Math.floor(hour)).padStart(2, "0")}.${String(Math.floor((hour % 1) * 60)).padStart(2, "0")}` : "";
    if ($("hour").textContent !== text) { $("hour").textContent = text; $("hour").hidden = !text; }
  }
  function applySettings() {
    for (const name of ["saat", "mevsim", "kalite"]) for (const input of document.getElementsByName(name)) input.checked = input.value === settings[name];
    $("trees").value = settings.agac; $("trees-out").textContent = `%${settings.agac}`;
    $("wind").checked = settings.ruzgar; $("waves").checked = settings.dalga;
    shared.uSnow.value = settings.mevsim === "kis" ? 1 : 0; shared.uAutumn.value = settings.mevsim === "sonbahar" ? 1 : 0;
    shared.uWind.value = settings.ruzgar && !calm ? 1 : 0;
    thin(); dirty = true;
  }
  $("options").addEventListener("change", (event) => {
    const t = event.target;
    if (t.type === "radio") settings[t.name] = t.value;
    if (t.id === "trees") settings.agac = Number(t.value);
    if (t.id === "wind") settings.ruzgar = t.checked;
    if (t.id === "waves") settings.dalga = t.checked;
    save();
    if (t.name === "kalite") location.reload(); else applySettings();
  });
  $("trees").addEventListener("input", () => { settings.agac = Number($("trees").value); applySettings(); });
  $("reset").addEventListener("click", () => { const was = settings.kalite; Object.assign(settings, DEFAULTS); save(); if (was !== settings.kalite) location.reload(); else applySettings(); });

  const whole = (quick) => fly(home(), quick);
  const zoom = (k) => fly({ away: T.MathUtils.clamp(controls.getDistance() * k, controls.minDistance, controls.maxDistance) });
  $("closer").addEventListener("click", () => zoom(0.6)); $("farther").addEventListener("click", () => zoom(1.6));
  $("whole").addEventListener("click", () => { if (!$("card").hidden) closeCard(); whole(); });
  $("compass").addEventListener("click", () => fly({ turn: 0 }));

  // ---- çizim döngüsü
  function resize() {
    const w = innerWidth, h = innerHeight;
    renderer.setSize(w, h, false); camera.aspect = w / h; controls.maxDistance = 1750 * fit(); camera.far = 7000 * fit(); camera.updateProjectionMatrix();
    lamps.uniforms.uScale.value = renderer.getDrawingBufferSize(new T.Vector2()).y / 2 / Math.tan((camera.fov * Math.PI) / 360) / 2;
    for (const pin of pins) pin.wide = 0;
    for (const title of titles) title.size = null;
    dirty = true;
  }
  addEventListener("resize", resize); resize();
  const shaded = new T.Vector3(1e9, 0, 0);
  let shadedAway = 0, shadedHour = -1;
  function castShadows() {
    if (!level.shadow) return;
    const t = controls.target, away = controls.getDistance(), reach = Math.min(Math.max(away * 0.85, 110), 920);
    if (shaded.distanceTo(t) < reach * 0.12 && Math.abs(away / shadedAway - 1) < 0.15 && shadedHour === lit) return;
    shaded.copy(t); shadedAway = away; shadedHour = lit;
    sun.target.position.copy(t);
    Object.assign(sun.shadow.camera, { left: -reach, right: reach, top: reach, bottom: -reach, near: 10, far: 2600 });
    sun.shadow.camera.updateProjectionMatrix();
    renderer.shadowMap.needsUpdate = true;
  }
  function frame(now) {
    applyTime(now);
    if (flight) {
      const k = Math.min((now - flight.at) / flight.long, 1), s = k * k * (3 - 2 * k), { from, end } = flight, mix = (a, b) => a + (b - a) * s;
      controls.target.lerpVectors(from.target, end.target, s);
      camera.position.copy(eyeFrom({ target: controls.target, away: Math.exp(mix(Math.log(from.away), Math.log(end.away))), tilt: mix(from.tilt, end.tilt), turn: mix(from.turn, end.turn) }));
      dirty = true;
      if (k === 1) flight = null;
    }
    slide();
    controls.update();
    // kamera yamacın içine girmesin
    const floor = heightAt(camera.position.x + W / 2, camera.position.z + H / 2) + 14;
    if (camera.position.y < floor) camera.position.y = floor;
    if (!calm && settings.dalga) shared.uTime.value = now / 1000;
    const alive = !calm && (settings.dalga || settings.ruzgar);
    if (!alive && !dirty) return;
    sun.position.copy(shared.uSun.value).multiplyScalar(1300).add(sun.target.position);
    castShadows();
    sun.position.copy(shared.uSun.value).multiplyScalar(1300).add(sun.target.position);
    renderer.render(scene, camera);
    if (dirty) {
      setPins();
      $("compass").firstElementChild.style.transform = `rotate(${controls.getAzimuthalAngle()}rad)`;
      const perPixel = (2 * controls.getDistance() * Math.tan((camera.fov * Math.PI) / 360)) / renderer.domElement.clientHeight;
      const step = [0.5, 1, 2, 5, 10].find((d) => (d * 38) / perPixel > 70) || 20; // 38 birim ≈ bir günlük yürüyüş
      $("scale").firstElementChild.style.width = `${(step * 38) / perPixel}px`;
      // yakın planda çizim kentleri büyütür, ölçek yanıltır: yalnız uzaktan görünür
      $("scale").hidden = step < 2;
      $("scale").lastElementChild.textContent = `${step} günlük yol`;
    }
    dirty = false;
  }
  applySettings();
  function follow(quick) {
    const hash = decodeURIComponent(location.hash.slice(1));
    const spot = hash.startsWith("yer-") && (byId[hash.slice(4)] || byId["~" + hash.slice(4)]);
    if (spot) choose(spot, quick); else if (land[hash]) visit(hash, quick); else whole(quick);
  }
  camera.position.copy(eyeFrom(HOME)); controls.target.copy(HOME.target);
  follow(true);
  addEventListener("hashchange", () => follow());
  renderer.domElement.addEventListener("webglcontextlost", (event) => { event.preventDefault(); renderer.setAnimationLoop(null); flat("Ekran kartı haritayı bıraktı. Sayfayı yenileyince geri gelir."); });
  if (!location.search.includes("dur")) renderer.setAnimationLoop(frame);
  window.vaeltharMap = { fly, frame, controls, renderer, place, choose, visit, settings, applySettings }; // sınama için
  requestAnimationFrame(() => $("veil").classList.add("is-gone"));
}

start().catch((error) => { console.error(error); flat("3B harita yüklenemedi. Sayfayı yenileyince düzelebilir; şimdilik çizilmiş hâli burada."); });
