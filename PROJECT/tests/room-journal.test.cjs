const {test} = require("node:test");
const assert = require("node:assert/strict");
const {runInNewContext} = require("node:vm");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");

test("Defter sayfadan ayrılınca kapanır ve geç gelen yanıtı göstermez", async () => {
  const events = {};
  const listen = (name, fn) => { events[name] = fn; };
  const panel = {addEventListener: listen};
  const body = {children: [], append(el){this.children.push(el);},
    replaceChildren(...items){this.children = items;}};
  const nodes = {"journal-panel":panel, "journal-body":body, "journal-label":{}};
  const document = {getElementById:id=>nodes[id], createElement:()=>({}), addEventListener:listen};
  const window = {addEventListener:listen};
  runInNewContext(readFileSync(join(__dirname,"../room-journal.js"),"utf8"), {document,window});
  let finish;
  const journal = window.createJournal(()=>new Promise(resolve=>{finish=resolve;}), ()=>"A/dm");
  journal.sync("A/dm");
  panel.open=true;
  const pending=events.toggle();
  assert.equal(body.children.length,1);
  events.pagehide({persisted:true});
  assert.equal(panel.open,false);
  assert.equal(body.children.length,0);
  panel.open=true;
  finish({});
  await pending;
  assert.equal(body.children.length,0);
});

test("Oyuncu defteri takvimi gösterir, dünya rehberini göstermez", async () => {
  const events = {};
  const listen = (name, fn) => { events[name] = fn; };
  const makeEl = (tag, text) => ({
    tag, textContent: text || "", children: [], style: {},
    setAttribute() {}, addEventListener: listen,
    append(...items) { this.children.push(...items); },
    replaceChildren(...items) { this.children = items; },
  });
  const panel = makeEl("details");
  const body = makeEl("div");
  const nodes = {"journal-panel": panel, "journal-body": body, "journal-label": makeEl("span")};
  const document = {getElementById: id => nodes[id], createElement: tag => makeEl(tag), addEventListener: listen};
  const window = {addEventListener: listen};
  runInNewContext(readFileSync(join(__dirname, "../room-journal.js"), "utf8"), {document, window});
  const journal = window.createJournal(async () => ({
    card: {name: "Ekin", archetype: "Cleric", people: "Elf", background: "Sage", local: "Tasdikhan Kâtibi",
           witness: "Kayıtlı", answer: "Bir.", hp: 8, max_hp: 8, hit_dice: 1, chime: 125},
    questions: {Elf: "Kaç bedel taşıdın?"},
    calendar_date: "1328 KS · Kış · Frostwake 1",
    calendar_era: "Solan Taçlar Çağı 82. yıl",
    world_locations: [{name: "Korvath", region: "Veradan", summary: "Geçiş kenti."}],
    rumors: [], clues: [],
  }), () => "A/player");
  journal.sync("A/player");
  panel.open = true;
  await events.toggle();
  const texts = body.children.map(c => c.textContent).join(" | ");
  assert.match(texts, /1328 KS · Kış · Frostwake 1 · Solan Taçlar Çağı 82\. yıl/);
  assert.doesNotMatch(texts, /Dünya rehberi|Korvath/);
});

test("Oyuncu defteri kalıcı son ekonomi işlemlerini gösterir", async () => {
  const events = {};
  const listen = (name, fn) => { events[name] = fn; };
  const makeEl = (tag, text) => ({
    tag, textContent: text || "", children: [], style: {},
    setAttribute() {}, addEventListener: listen,
    append(...items) { this.children.push(...items); },
    replaceChildren(...items) { this.children = items; },
  });
  const panel = makeEl("details");
  const body = makeEl("div");
  const nodes = {"journal-panel": panel, "journal-body": body, "journal-label": makeEl("span")};
  const document = {getElementById: id => nodes[id], createElement: tag => makeEl(tag), addEventListener: listen};
  const window = {addEventListener: listen};
  runInNewContext(readFileSync(join(__dirname, "../room-journal.js"), "utf8"), {document, window});
  const journal = window.createJournal(async () => ({
    card: {name: "Ekin", archetype: "Cleric", people: "Elf", background: "Sage", local: "Tasdikhan Kâtibi",
           witness: "Kayıtlı", answer: "Bir.", hp: 8, max_hp: 8, hit_dice: 1, chime: 125},
    questions: {Elf: "Kaç bedel taşıdın?"},
    calendar_date: "1328 KS · Kış · Frostwake 1",
    rumors: [], clues: [],
    recent_economy: [{day: 1, player: "p1", op: "rent", summary: "Kira sözleşmesi yenilendi."}]
  }), () => "A/player");
  journal.sync("A/player");
  panel.open = true;
  await events.toggle();
  const texts = body.children.map(c => c.textContent + (c.children ? c.children.map(x => x.textContent).join(" ") : "")).join(" | ");
  assert.match(texts, /Son işlemler/);
  assert.match(texts, /Kira sözleşmesi yenilendi/);
});

function drawer(request) {
  const events = {};
  const makeEl = tag => ({
    tag, textContent: "", value: "", children: [],
    setAttribute() {}, addEventListener(name, fn) { events[name] = fn; },
    append(...items) { this.children.push(...items); },
    replaceChildren(...items) { this.children = items; },
  });
  const nodes = {"journal-panel": makeEl("details"), "journal-body": makeEl("div"), "journal-label": makeEl("span")};
  const panel = nodes["journal-panel"], body = nodes["journal-body"];
  let toggle;
  panel.addEventListener = (name, fn) => { toggle = fn; };
  const document = {getElementById: id => nodes[id], createElement: makeEl, addEventListener() {}};
  const window = {addEventListener() {}};
  // Beklemeler sayılır ama beklenmez.
  const waits = [];
  const setTimeout = (fn, ms) => { waits.push(ms); setImmediate(fn); };
  runInNewContext(readFileSync(join(__dirname, "../room-journal.js"), "utf8"), {document, window, setTimeout});
  window.createJournal(request, () => "A/player").sync("A/player");
  panel.open = true;
  return {body, waits, events, open: () => toggle(), text: () => body.children.map(c => c.textContent).join(" | ")};
}
const offline = () => Object.assign(new Error("Oyuna ulaşılamıyor."), {offline: true});
const page = {calendar_date: "1328 KS", rumors: ["Kapı gece açılıyor."], clues: [], card: null,
  options: {archetype: [], background: [], local: [], witness: [], people: []}, questions: {}};

test("Defter bir anlık kopmayı göstermez, uzayan kopmada nedeni yazar ve kendiliğinden açılır", async () => {
  let left = 1;
  const short = drawer(async () => { if (left-- > 0) throw offline(); return page; });
  await short.open();
  assert.deepEqual(short.waits, [500]);
  assert.match(short.text(), /Kapı gece açılıyor/);

  for (const [alive, told] of [[false, /Oyuna ulaşılamıyor/], [true, /tarayıcın defteri getiremedi/]]) {
    let fails = 3;
    const seen = [];
    const long = drawer(async path => {
      if (path === "/api/seat-live") { if (alive) return {occupied: true}; throw offline(); }
      seen.push(long.text());
      if (fails-- > 0) throw offline();
      return page;
    });
    await long.open();
    assert.match(seen.at(-1), told);
    assert.match(long.text(), /Kapı gece açılıyor/);
  }
});

test("Sunucunun reddi yeniden denenmez", async () => {
  let calls = 0;
  const refused = drawer(async () => { calls++; throw Object.assign(new Error("Yetkin yok."), {status: 403}); });
  await refused.open();
  assert.equal(calls, 1);
  assert.match(refused.text(), /Yetkin yok/);
});

test("Kaydedilemeyen geçmiş yazısı formda kalır", async () => {
  let fail = false;
  const view = drawer(async () => { if (fail) throw offline(); return page; });
  await view.open();
  const before = view.body.children;
  fail = true;
  view.events.submit({preventDefault() {}});
  await new Promise(setImmediate);
  assert.equal(view.body.children[0].textContent, "Oyuna ulaşılamıyor.");
  assert.deepEqual(view.body.children.slice(1), before);
});
