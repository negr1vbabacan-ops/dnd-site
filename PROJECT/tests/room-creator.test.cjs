const test = require("node:test");
const assert = require("node:assert/strict");
const {storyFits, canRaise} = require("../room-creator.js");

test("Büyüdüm büyü sayılmaz, hırsızın eylemleri Rogue ve Criminal önerir", () => {
  for (const phrase of ["Para çalardım.", "Bir hanı soyduk.", "Kilit açardım.", "Kilitleri kırardım."]) {
    const {classes, backgrounds} = storyFits("Sokakta büyüdüm. " + phrase);
    assert.ok(classes.has("rogue") && backgrounds.has("criminal"), phrase);
    assert.ok(!classes.has("wizard") && !classes.has("sorcerer") && !backgrounds.has("sage"));
  }
  const musician = storyFits("Büyük bir köyde büyürken saz çalardım.");
  assert.ok(!musician.classes.has("wizard") && !musician.classes.has("rogue"));
  for (const story of ["Büyü yaptım.", "Büyücüyüm.", "Büyüyü öğrendim.", "Büyüler biliyorum."]) {
    assert.ok(storyFits(story).classes.has("wizard"), story);
  }
});

test("Point Buy artışı kalan puanı ve 13 sonrası iki puanlık maliyeti gözetir", () => {
  const options = {costs: [0,1,2,3,4,5,7,9], budget: 27};
  const scores = {str:15, dex:14, con:13, int:12, wis:9, cha:8};
  assert.equal(canRaise(scores, "dex", options), false);
  assert.equal(canRaise(scores, "cha", options), true);
  assert.equal(canRaise({...scores, cha:9}, "cha", options), false);
  assert.equal(canRaise({...scores, wis:8}, "dex", options), true);
  assert.equal(canRaise({...scores, dex:8}, "str", options), false);
});
