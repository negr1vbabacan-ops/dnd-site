// Contract test for the two main-screen surfaces that must stay apart:
// the story box (in-fiction narration) and the off-table ("masa dışı / OOC") panel.
// The server side of the same contract is covered by tests/test_ooc.py; here the
// browser wiring is pinned by source contract because room.js needs the whole room DOM.
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");

const js = readFileSync(join(__dirname, "../room.js"), "utf8");
const html = readFileSync(join(__dirname, "../room.html"), "utf8");
const css = readFileSync(join(__dirname, "../room.css"), "utf8");
const mic = readFileSync(join(__dirname, "../room-mic.js"), "utf8");

test("an off-table message says where it went", () => {
  assert.match(js, /if \(result\.outside\) \{/, "sendTableTurn branches on the outside flag");
  assert.match(js, /Masa dışı mesaj OOC paneline eklendi\./);
  const outside = js.indexOf("if (result.outside) {");
  const fallback = js.indexOf('result.kind === "ignored" ? "DM’ye gönderilmedi."');
  assert.ok(outside > 0 && fallback > outside,
    "the outside branch runs before the generic ignored/ok fallback");
});

test("the OOC panel exists, is collapsible and carries an unread badge", () => {
  assert.match(html, /<details id="ooc-panel">/);
  assert.match(html, /<summary>Masa Dışı \(OOC\)/);
  assert.match(html, /<span id="ooc-badge" class="ooc-badge" hidden>/);
  assert.match(html, /<ol id="ooc-lines"><\/ol>/);
  assert.match(html, /data-panel="ooc-panel"/, "reachable from the top bar");
  assert.match(js, /function renderOoc\(scene\)/);
  assert.match(js, /oocSeen\.set\(scene\.id, lines\.length\)/, "opening the panel marks it read");
  assert.match(js, /badge\.hidden = unread === 0/);
  assert.match(css, /\.ooc-badge \{/);
});

test("off-table lines never enter the story box", () => {
  // The story paragraph is filled from scene.messages only; the OOC stream is a
  // separate array rendered into its own list.
  assert.match(js, /const latestNarration = \(scene\.messages \|\| \[\]\)\.findLast\(message => message\.author === "dm"\)/);
  assert.match(js, /renderOoc\(scene\)/);
  assert.doesNotMatch(js, /scene-narration"\)\.textContent = .*ooc/);
  // The composer no longer hides the channel in a text prefix.
  assert.doesNotMatch(js, /outside && !spoken \?/);
  assert.match(js, /channel: outside \? "table" : "character"/);
});

test("the main stage has a transient note element", () => {
  assert.match(html, /<p id="stage-note" role="status" hidden><\/p>/);
  assert.match(js, /function stageNote\(text\)/);
  assert.match(js, /note\.hidden = true/);
  assert.match(css, /#stage-note \{/);
});

test("the top bar cannot wrap into a second row at 1366x768", () => {
  // Measured before the fix: a long DM line plus the "Masa dışı" chip pushed the
  // party strip to a second row (hud height 46 -> 96). The bar is a single row and
  // only the left cluster gives up width.
  assert.match(css, /\.hud-top \{[^}]*flex-wrap: nowrap/);
  assert.match(css, /\.hud-left, \.hud-right \{[^}]*flex-wrap: nowrap/);
  assert.match(css, /\.hud-left \{[^}]*flex: 1 1 auto; min-width: 0/);
  assert.match(css, /\.sigil-nav \{[^}]*flex-wrap: nowrap; min-width: 0; overflow: hidden/);
  assert.match(css, /\.sigil-group \{ display: flex; flex-wrap: nowrap; min-width: 0/);
  // Below the 1366 target the bar may wrap rather than overflow the viewport.
  const narrow = css.slice(css.indexOf("@media (max-width: 75rem)"));
  assert.match(narrow.slice(0, narrow.indexOf("@media (max-width: 60rem)")),
    /\.hud-top \{ flex-wrap: wrap; \}/);
});

test("the status chips are never hidden inside their own scroller", () => {
  // Measured before the fix: 80px of chips inside a 64px box, so the last line sat
  // half cut off behind an inner scrollbar.
  assert.match(css, /\.control-status \{[^}]*max-height: none; overflow: visible/);
  assert.doesNotMatch(css, /\.control-status \{[^}]*max-height: 4\.6rem/);
  assert.match(css, /\.ooc-badge \{[^}]*font: 700 10px\/12px/);
});

test("the microphone measures inside a worker, not a page timer", () => {
  assert.match(mic, /function ticker\(handler, every = 100\)/);
  assert.match(mic, /new Worker\(url\)/);
  assert.match(mic, /current\.levelTicker = ticker\(/);
  assert.match(mic, /getFloatTimeDomainData\(buffer\)[\s\S]{0,900}current\.levelTicker/);
});

test("a provider 503 shows a Turkish wait notice and retries once without locking the room", () => {
  assert.match(js, /response\.headers\?\.get\?\.\("Retry-After"\)/, "request() exposes Retry-After");
  assert.match(js, /error\.status === 503 && error\.retryAfter && !autoRetry/, "only one automatic retry");
  assert.match(js, /Anlatım sağlayıcısı yoğun\. Hamlen kayıtlı; /);
  assert.match(js, /otomatik yeniden denenecek\./);
  // The retry is a timer, not an await inside sendTableTurn, so `busy` is released
  // in finally and the room stays usable while it waits.
  assert.match(js, /providerRetryTimer = setTimeout\(/);
  assert.match(js, /if \(busy \|\| failedTableMessage\?\.signature !== signature \|\| currentScene\(\)\?\.id !== sceneKey\) return;/);
  assert.match(js, /msg\.type === "dm_retry"/, "server-side backoff is announced while busy");
  assert.match(js, /DM turu yeniden deneniyor \("/);
});

test("the composer and the table log survive opening another panel", () => {
  // Measured before the fix: opening "Karakter" closed #writing too, and its summary is
  // hidden on wide screens, so the player had nowhere left to type.
  assert.match(js, /\.controls details:has\(> \.panel-content\):not\(#session-log\):not\(#writing\)/);
  assert.match(html, /<details class="history" id="session-log" open>/);
  assert.ok(html.indexOf('id="session-log"') < html.indexOf('id="more-panels"'), "the log is not buried under Daha fazla");
});

test("the channel picker sits outside the form but still belongs to it", () => {
  assert.match(html, /<select id="channel" form="utterance-form"/);
  assert.match(js, /Masa dışı söz: hikâyeye girmez/, "off-table mode is visible in the input itself");
});
