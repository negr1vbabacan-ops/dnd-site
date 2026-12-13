const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const { runInNewContext } = require("node:vm");

const source = readFileSync(join(__dirname, "../room-voice.js"), "utf8");
const path = "/api/scenes/alley";
const messages = [{ id: 1, author: "dm" }, { id: 2, author: "player" }, { id: 3, author: "dm" }];

function openSeat(priorFloor) {
  const elements = new Map();
  const listeners = [];
  const revoked = [];
  let played;
  let blobCount = 0;
  const player = {
    play() { played = this.src; return Promise.resolve(); },
    pause() { played = undefined; },
    removeAttribute() {},
    load() {},
  };
  elements.set("narration-player", player);
  const window = { addEventListener() {} };
  runInNewContext(source, {
    window,
    document: {
      hidden: false,
      addEventListener() {},
      getElementById(id) {
        if (!elements.has(id)) elements.set(id, {
          checked: id === "narration-enabled",
          addEventListener() {},
          replaceChildren() {},
        });
        return elements.get(id);
      },
    },
    roomMic: { recording: false },
    AbortController,
    setTimeout,
    URL: {
      createObjectURL() { return "blob:cached-" + (++blobCount); },
      revokeObjectURL(url) { revoked.push(url); },
    },
    fetch: url => new Promise(resolve => listeners.push({ url, resolve })),
  });
  const voice = window.roomVoice;
  voice.setRoom("alley", true);
  voice.readMessages(path, messages.slice(0, 1), priorFloor);
  return {
    voice,
    listeners,
    revoked,
    get played() { return played; },
    async deliverFloor(floor) {
      const { resolve } = listeners.shift();
      resolve({ ok: true, json: async () => ({ floor }) });
      await new Promise(setImmediate);
    },
    resolvePrefetch(url) {
      const entry = listeners.find(item => item.url === url);
      entry?.resolve({ ok: true, blob: async () => ({ size: 4 }) });
    },
    async finishClip() {
      player.onended?.();
      await new Promise(setImmediate);
    },
  };
}

test("an earlier microphone floor signal does not cut off the reply to that turn on either seat", async () => {
  const before = { token: "before-mic", after: 0 };
  const taken = { token: "mic-opened", after: 1 };
  const speaker = openSeat(before);
  const listener = openSeat(before);
  speaker.voice.readMessages(path, messages, taken);
  listener.voice.readMessages(path, messages, before);
  await listener.deliverFloor(taken);
  assert.equal(speaker.played, path + "/narration/3.wav");
  assert.equal(listener.played, path + "/narration/3.wav");
  assert.match(listener.listeners[0].url, /after=mic-opened$/);
  listener.voice.readMessages(path, messages, taken);
  assert.equal(listener.played, path + "/narration/3.wav");
});

test("a new microphone floor signal interrupts the reply already being played", async () => {
  const taken = { token: "mic-opened", after: 1 };
  const seat = openSeat(taken);
  seat.voice.readMessages(path, messages, taken);
  assert.equal(seat.played, path + "/narration/3.wav");
  await seat.deliverFloor({ token: "interrupted", after: 3 });
  assert.equal(seat.played, undefined);
});

test("a state update that delivers an earlier floor signal does not cut off the new reply", () => {
  const before = { token: "before-mic", after: 0 };
  const seat = openSeat(before);
  seat.voice.readMessages(path, messages, before);
  seat.voice.readMessages(path, messages, { token: "mic-opened", after: 1 });
  assert.equal(seat.played, path + "/narration/3.wav");
  seat.voice.readMessages(path, messages, { token: "interrupted", after: 3 });
  assert.equal(seat.played, undefined);
});

test("sentence-level narration plays parts sequentially and WebSocket onFloor interrupts immediately", async () => {
  const before = { token: "before-mic", after: 0 };
  const seat = openSeat(before);
  seat.voice.setWsConnected(true);
  seat.voice.readMessages(path, messages, before, 2);
  assert.equal(seat.played, path + "/narration/3.wav?part=0");
  const prefetchUrl = path + "/narration/3.wav?part=1";
  assert.equal(seat.listeners.filter(item => item.url === prefetchUrl).length, 1);
  seat.resolvePrefetch(prefetchUrl);
  await seat.finishClip();
  assert.equal(seat.played, "blob:cached-1");
  assert.equal(seat.listeners.filter(item => item.url === prefetchUrl).length, 1);
  seat.voice.onFloor({ token: "ws-interrupt", after: 3 });
  assert.equal(seat.played, undefined);
  await new Promise(setImmediate);
  assert.deepEqual(seat.revoked, ["blob:cached-1"]);
});

test("WS floor before message refresh blocks interrupted narration and WS drop restores HTTP floor listener", async () => {
  const before = { token: "before-mic", after: 0 };
  const seat = openSeat(before);
  seat.voice.setWsConnected(true);
  seat.voice.onFloor({ token: "early-interrupt", after: 3 });
  seat.voice.readMessages(path, messages, { token: "early-interrupt", after: 3 });
  assert.equal(seat.played, undefined);

  const seat2 = openSeat(before);
  seat2.voice.setWsConnected(true);
  seat2.voice.readMessages(path, messages, before);
  assert.equal(seat2.played, path + "/narration/3.wav");
  assert.equal(seat2.listeners.length, 0);
  seat2.voice.setWsConnected(false);
  assert.equal(seat2.listeners.length, 1);
  assert.match(seat2.listeners[0].url, /\/voice-floor\?after=before-mic$/);
  await seat2.deliverFloor({ token: "http-fallback", after: 3 });
  assert.equal(seat2.played, undefined);
});

function micSeat(denied = false) {
  const micSource = readFileSync(join(__dirname, "../room-mic.js"), "utf8");
  const elements = new Map();
  const events = {};
  const timeouts = [];
  let nextId = 1;
  let speech;
  let stops = 0;
  const FakeSpeech = class {
    static available() { return Promise.resolve("available"); }
    constructor() { this.processLocally = true; speech = this; }
    start() {}
    abort() {}
  };
  const win = {
    SpeechRecognition: FakeSpeech,
    addEventListener() {},
    dispatchEvent(ev) { (events[ev.type] ??= []).push(ev); },
  };
  runInNewContext(micSource, {
    window: win,
    document: {
      hidden: false,
      addEventListener() {},
      getElementById(id) {
        if (!elements.has(id)) elements.set(id, {
          value: id === "mic-mode" ? "live" : "",
          addEventListener(type, fn) { (this._l ??= {})[type] = fn; },
        });
        return elements.get(id);
      },
    },
    navigator: {
      mediaDevices: {
        getUserMedia: () => denied ? Promise.reject({ name: "NotAllowedError" }) : Promise.resolve({
          getTracks: () => [{ addEventListener() {}, stop() { stops++; } }],
          getAudioTracks: () => [{ addEventListener() {}, stop() {} }],
        }),
      },
    },
    Event: class { constructor(t) { this.type = t; } },
    CustomEvent: class { constructor(t, o) { this.type = t; this.detail = o?.detail; } },
    setTimeout(fn, ms) { const id = nextId++; timeouts.push({ id, fn, ms }); return id; },
    clearTimeout(id) { const idx = timeouts.findIndex(t => t.id === id); if (idx >= 0) timeouts.splice(idx, 1); },
  });
  win.roomMic.setRoom("onur/alley", true);
  const mic = elements.get("mic-start")._l.click;
  return { win, elements, events, timeouts, mic, get speech() { return speech; }, get stops() { return stops; } };
}

test("permission denial releases controls without remote interruption", async () => {
  const seat = micSeat(true);
  await seat.mic();
  assert.equal(seat.events["room-mic-floor"], undefined);
  assert.equal(seat.win.roomMic.recording, false);
  assert.equal(seat.elements.get("mic-start").disabled, false);
  assert.match(seat.elements.get("mic-status").textContent, /izni verilmedi/i);
});

test("unavailable language cannot interrupt another seat", async () => {
  const seat = micSeat();
  seat.win.SpeechRecognition.available = async () => "unavailable";
  await seat.mic();
  assert.equal(seat.events["room-mic-floor"], undefined);
  assert.equal(seat.win.roomMic.recording, false);
  assert.equal(seat.elements.get("mic-start").disabled, false);
});

test("only a started recognizer takes the floor, disconnect closes tracks and discards late results", async () => {
  const seat = micSeat();
  await seat.mic();
  assert.equal(seat.events["room-mic-floor"], undefined);
  seat.speech.onstart();
  seat.speech.onstart();
  assert.equal(seat.events["room-mic-floor"].length, 1);
  seat.win.roomMic.setRoom("onur/alley", false);
  seat.speech.onend();
  assert.equal(seat.stops, 1);
  assert.equal(seat.events["room-mic-final"], undefined);
  assert.equal(seat.timeouts.length, 0);
});

test("one final speech result commits once after silence, even with repeated end", async () => {
  const seat = micSeat();
  await seat.mic();
  seat.speech.onstart();
  seat.speech.stop = () => seat.speech.onend();
  const result = Object.assign([{ transcript: "Kapıyı dinliyorum." }], { isFinal: true });
  seat.speech.onresult({ results: [result] });
  seat.speech.onspeechstart();
  assert.ok(!seat.timeouts.some(t => t.ms === 450));
  seat.speech.onresult({ results: [result] });
  seat.timeouts.find(t => t.ms === 450).fn();
  seat.speech.onend();
  assert.equal(seat.events["room-mic-final"].length, 1);
  assert.equal(seat.stops, 1);
});

test("room-mic startup timeout fires even after phase becomes listening if onstart never runs", async () => {
  const { mic, timeouts, elements } = micSeat();
  await mic();
  const startTimeout = timeouts.find(t => t.ms === 8000);
  assert.ok(startTimeout);
  startTimeout.fn();
  assert.match(elements.get("mic-status").textContent, /zaman aşımı/i);
});

test("waitForFloor retries transient HTTP failures and still interrupts on subsequent floor", async () => {
  const before = { token: "before-mic", after: 0 };
  const seat = openSeat(before);
  seat.voice.readMessages(path, messages, before);
  assert.equal(seat.played, path + "/narration/3.wav");
  const firstReq = seat.listeners.shift();
  firstReq.resolve({ ok: false, status: 503 });
  await new Promise(resolve => setTimeout(resolve, 300));
  assert.equal(seat.listeners.length, 1);
  await seat.deliverFloor({ token: "after-retry", after: 3 });
  assert.equal(seat.played, undefined);
});
