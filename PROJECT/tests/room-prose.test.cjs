// Epik metin paneli: paragraf, vurgu, belirme süresi sınırı, tek ekrana sığma sözleşmesi.
const {test} = require("node:test");
const assert = require("node:assert/strict");
const {runInNewContext} = require("node:vm");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");

const source = readFileSync(join(__dirname, "../room-prose.js"), "utf8");
const css = readFileSync(join(__dirname, "../room.css"), "utf8");
const html = readFileSync(join(__dirname, "../room.html"), "utf8");
const js = readFileSync(join(__dirname, "../room.js"), "utf8");
const window = {};
runInNewContext(source, {window});
const prose = window.roomProse;

test("satır sonları paragraf olur, uzun tek parça cümle sınırında bölünür", () => {
  assert.deepEqual([...prose.paragraphs("Bir.\n\nİki.\nÜç.")], ["Bir.", "İki.", "Üç."]);
  const long = Array.from({length: 24}, (_, i) => "Rüzgâr kapıyı " + i + ". kez yokladı.").join(" ");
  const parts = prose.paragraphs(long);
  assert.ok(parts.length >= 3);
  assert.ok(parts.every(part => part.length <= 330));
  assert.equal(parts.join(" "), long);
});

test("vurgu ve konuşma ayrılır, işaretler vurguda silinir", () => {
  const parts = prose.segments("Kapı *gıcırdadı*; “Gir,” dedi.");
  assert.deepEqual([...parts].map(part => part.kind), ["plain", "em", "plain", "say", "plain"]);
  assert.equal(parts[1].text, "gıcırdadı");
  assert.equal(parts[3].text, "“Gir,”");
});

test("belirme toplamı süre bütçesini aşmaz; ilk kelime hemen görünür", () => {
  const plan = prose.delays([300, 300, 300]);
  const last = Math.max(...plan.flat());
  assert.equal(plan[0][0], 0);
  assert.ok(last <= prose.BUDGET_MS + 300, "uzun metin bile ~2 sn içinde biter: " + last);
  const short = prose.delays([5]);
  assert.ok(short[0][4] < 200);
});

test("render DOM'a düz metin koyar (innerHTML yok) ve metin baştan yerindedir", () => {
  assert.doesNotMatch(source, /innerHTML/);
  const made = [];
  const doc = {
    createElement: tag => { const node = {tag, children: [], dataset: {}, style: {setProperty() {}},
      classList: {add() {}, remove() {}, toggle() {}}, append(...c) { this.children.push(...c); },
      set textContent(v) { this.text = v; }}; made.push(node); return node; },
    createTextNode: text => ({text}),
  };
  const container = {ownerDocument: doc, dataset: {}, classList: {add() {}, remove() {}, toggle() {}},
    offsetWidth: 0, replaceChildren(...c) { this.children = c; }};
  prose.render(container, "Merhaba <b>dünya</b>.\nİkinci.");
  assert.equal(container.children.length, 2);
  assert.equal(container.dataset.raw, "Merhaba <b>dünya</b>.\nİkinci.");
  assert.ok(made.some(node => node.text === "<b>dünya</b>."), "etiket düz metin kalır");
});

test("sayfa sözleşmesi: tek ekrana sığma, atlama, reduced-motion, çerçevesiz tooltip", () => {
  assert.match(html, /<div id="scene-narration" class="prose"/);
  assert.match(html, /<script defer src="\/room-prose\.js">/);
  assert.match(js, /roomProse\.render\(byId\("scene-narration"\)/);
  assert.match(css, /#scene-narration\.prose \{ max-width: 35em/);
  assert.match(css, /\.prose\.skip \.w \{ animation: none !important/);
  assert.match(css, /\.prose\.reveal\.animate \.w \{ animation: none !important; \}/);
  assert.match(css, /\.prose \.prose-p:first-child::first-letter/);
  // 1366x768 kuralları dokunulmadan duruyor: dock kendi içinde kayar, başlık küçülür.
  assert.match(css, /\.hud-bottom \.dialogue-dock \{ flex: 0 1 auto; min-height: 0; max-height: none; width: 100%; overflow-y: auto/);
  // Tooltip çerçevesiz kalır.
  assert.doesNotMatch(css.match(/\[data-tip\]::after \{[^}]*\}/)[0], /border:\s*[^0n]/);
});
