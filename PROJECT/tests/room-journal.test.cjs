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

test("Oyuncu defteri takvim ve dünya rehberini gösterir", async () => {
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
  assert.match(texts, /Dünya rehberi/);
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
    world_locations: [],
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
