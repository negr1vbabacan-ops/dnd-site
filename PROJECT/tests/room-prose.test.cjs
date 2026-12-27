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
runInNewContext(source, {window, setTimeout, clearTimeout});
const prose = window.roomProse;

test("satır sonları paragraf olur, uzun tek parça cümle sınırında bölünür", () => {
  assert.deepEqual([...prose.paragraphs("Bir.\n\nİki.\nÜç.")], ["Bir.", "İki.", "Üç."]);
  const long = Array.from({length: 24}, (_, i) => "Rüzgâr kapıyı " + i + ". kez yokladı.").join(" ");
  const speech = "“" + "Altmış bir kişi saydım. ".repeat(20) + "Baştan sayacağım.”";
  assert.equal(prose.paragraphs(speech).length, 1);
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

test("DM'in araya giren zarı kendi bandında durur, anlatım ayrı kalır", () => {
  const [roll, story] = prose.paragraphs("Bir dakika, araya giriyorum. Sesin ne kadar yükseliyor? Zar atıyorum… On yedi.\nSelma dönüyor.");
  assert.equal(prose.kindOf(prose.segments(roll)), "roll");
  assert.notEqual(prose.kindOf(prose.segments(story)), "roll");
});

test("belirme toplamı süre bütçesini aşmaz; ilk kelime hemen görünür", () => {
  const plan = prose.delays([300, 300, 300]);
  const last = Math.max(...plan.flat());
  assert.equal(plan[0][0], 0);
  assert.ok(last <= prose.BUDGET_MS + 300, "uzun metin bile ~9 sn içinde biter: " + last);
  const short = prose.delays([5]);
  assert.ok(short[0][4] < 400);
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
  assert.match(readFileSync(join(__dirname, "../room-tips.css"), "utf8"), /^\.tip \{[^}]*border: 0;/m);
  assert.doesNotMatch(css, /\[data-tip\]::after/); // tek bileşen: room-tips.js
});

test("paragraf türleri: diyalog, aksiyon, sahne görsel olarak ayrışır", () => {
  const kind = text => prose.kindOf(prose.segments(text));
  assert.equal(kind("“Çanı çal, kapağı tut,” dedi Selma."), "dialogue");
  assert.equal(kind("— Kapıyı aç."), "dialogue");
  assert.equal(kind("Selma kapağı tutar."), "action");
  assert.equal(kind("*Su yükseliyor.*"), "action");
  const scene = "Yağmurun taşı döven sert sesi kulaklarında yankılanırken, koridorun nemli duvarları ışığı yutuyor, uzaktan demir bir zincirin sesi geliyor.";
  assert.equal(kind(scene), "scene");
  assert.match(css, /\.prose \.prose-p\.is-dialogue/);
  assert.match(css, /\.prose \.prose-p\.is-action/);
});

test("belirme sürerken skip tamamlar; tamamsa skip hiçbir şey yapmaz", () => {
  const made = [];
  const classes = new Set();
  const doc = {
    createElement: () => ({children: [], dataset: {}, style: {setProperty() {}}, classList: {add() {}, remove() {}, toggle() {}},
      append() {}, set textContent(v) {}}),
    createTextNode: text => ({text}),
  };
  const container = {ownerDocument: doc, dataset: {}, offsetWidth: 0, replaceChildren() {},
    classList: {add: c => classes.add(c), remove: c => classes.delete(c), toggle(c, on) { on ? classes.add(c) : classes.delete(c); }}};
  let started = 0, done = 0;
  prose.render(container, "Bir iki üç.\nDört beş.", {onStart: () => { started += 1; }, onDone: () => { done += 1; }});
  assert.equal(started, 1);
  assert.equal(prose.isRevealing(container), true);
  assert.equal(prose.skip(container), true);
  assert.equal(done, 1);
  assert.ok(classes.has("skip"));
  assert.equal(prose.isRevealing(container), false);
  assert.equal(prose.skip(container), false, "tamamsa tıklama yutulmaz");
  // Anında gösterim: animasyon hiç başlamaz, onDone hemen çağrılır.
  prose.render(container, "Merhaba.", {animate: false, onDone: () => { done += 1; }});
  assert.equal(done, 2);
  assert.equal(prose.isRevealing(container), false);
});

test("sayfa sözleşmesi: Tümünü göster, Space/Esc, kalıcı anında göster ayarı", () => {
  assert.match(html, /id="prose-skip"[^>]*>Tümünü göster</);
  assert.match(html, /id="prose-instant"/);
  assert.match(js, /vaelthar:prose-instant/);
  assert.match(js, /event\.key !== " " && event\.key !== "Escape"/);
  assert.match(js, /animate: !proseInstant/);
});

test("Space odak düğmedeyken ya da boş kutudayken de metni açar; yazarken dokunmaz", () => {
  // Mikrofon düğmesi odakta kalırsa eski kural Space'i yutuyordu ("hiçbir şey yapmıyor").
  assert.match(js, /select, summary, a, \[contenteditable='true'\]/);
  assert.match(js, /field && String\(field\.value \?\? ""\)\.length/);
  assert.doesNotMatch(js, /input, textarea, select, button, summary/);
  assert.match(js, /swallowSpaceUp/);
  assert.match(js, /fetch\("\/api\/build"\)/);
});
