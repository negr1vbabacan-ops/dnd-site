const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const { runInNewContext } = require("node:vm");

const source = readFileSync(join(__dirname, "../room-voice.js"), "utf8");
const path = "/api/scenes/alley";
const messages = [{ id: 1, author: "dm" }, { id: 2, author: "player" }, { id: 3, author: "dm" }];

function openSeat(priorFloor, userAgent) {
  const elements = new Map();
  const listeners = [];
  const revoked = [];
  const timers = new Map();
  let played;
  let blobCount = 0;
  const mic = { recording: false, speaking: false };
  const player = {
    play() { played = this.src; return Promise.resolve(); },
    pause() { played = undefined; },
    removeAttribute() {},
    load() {},
    canPlayType: () => "probably",
  };
  elements.set("narration-player", player);
  const events = {};
  const window = { addEventListener(name, fn) { events[name] = fn; } };
  const doc = {
      hidden: false,
      addEventListener(name, fn) { events[name] = fn; },
      getElementById(id) {
        if (!elements.has(id)) elements.set(id, {
          checked: id === "narration-enabled",
          addEventListener(name, fn) { events[id+name] = fn; },
          replaceChildren() {},
        });
        return elements.get(id);
      },
  };
  runInNewContext(source, {
    window, document: doc,
    navigator: { userAgent },
    roomMic: mic,
    Date,
    AbortController,
    setTimeout(fn, ms) {
      if (ms < 10000) return setTimeout(fn, ms);
      const id = Symbol();
      timers.set(id,fn);
      return id;
    },
    clearTimeout(id) { if (!timers.delete(id)) clearTimeout(id); },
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
    mic, revoked, player, elements, events, timers,
    hide(value) { doc.hidden = value; events.visibilitychange?.(); },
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
  seat.voice.readMessages(path, messages, before, {3: 2});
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
  const intervals = [];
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
          setAttribute(name, value) { (this.attrs ??= {})[name] = value; },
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
    setInterval(fn, ms) { const id = nextId++; intervals.push({ id, fn, ms }); return id; },
    clearInterval(id) { const idx = intervals.findIndex(t => t.id === id); if (idx >= 0) intervals.splice(idx, 1); },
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

test("a downloadable local language pack falls back to browser recognition", async () => {
  const seat = micSeat();
  seat.win.SpeechRecognition.available = async () => "downloadable";
  await seat.mic();
  assert.equal(seat.win.roomMic.recording, true);
  assert.equal(seat.speech.processLocally, false);
  assert.equal(seat.win.roomMic.engine, "browser");
  assert.equal(seat.events["room-mic-floor"], undefined);
});

test("an unavailable local engine still opens the microphone", async () => {
  const seat = micSeat();
  seat.win.SpeechRecognition.available = async () => "unavailable";
  await seat.mic();
  assert.equal(seat.win.roomMic.recording, true);
  assert.equal(seat.speech.processLocally, false);
  assert.equal(seat.win.roomMic.engine, "browser");
});

test("a browser without the on-device availability probe still records", async () => {
  const seat = micSeat();
  delete seat.win.SpeechRecognition.available;
  await seat.mic();
  assert.equal(seat.win.roomMic.recording, true);
  assert.equal(seat.speech.processLocally, false);
});

test("a browser without any speech recognition says so instead of hanging", async () => {
  const seat = micSeat();
  seat.win.SpeechRecognition = undefined;
  await seat.mic();
  assert.equal(seat.win.roomMic.recording, false);
  assert.match(seat.elements.get("mic-status").textContent, /yazıya çeviremiyor/i);
  assert.equal(seat.elements.get("mic-start").disabled, false);
});

test("opening the microphone leaves the DM talking, disconnect closes tracks and discards late results", async () => {
  const seat = micSeat();
  await seat.mic();
  assert.equal(seat.events["room-mic-floor"], undefined);
  seat.speech.onstart();
  seat.speech.onstart();
  assert.equal(seat.events["room-mic-floor"], undefined, "mikrofon açmak DM'i susturmaz");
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
  assert.match(elements.get("mic-status").textContent, /Mikrofon açılamadı/i);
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

test("a hidden tab keeps narration playing instead of cutting it", () => {
  const before = { token: "before-mic", after: 0 };
  const seat = openSeat(before);
  seat.voice.readMessages(path, messages, before);
  assert.equal(seat.played, path + "/narration/3.wav");
  seat.hide(true);
  assert.equal(seat.played, path + "/narration/3.wav");
  seat.voice.readMessages(path, [...messages, {id: 4, author: "player"}, {id: 5, author: "dm"}], before);
  assert.equal(seat.played, path + "/narration/5.wav");
});

test("the DM reply is spoken even when another seat message shares the poll", () => {
  const floor = { token: "shared-table", after: 0 };
  const seat = openSeat(floor);
  const opening = [{ id: 1, author: "dm" }, { id: 2, author: "player" }];
  seat.voice.readMessages(path, opening, floor);
  assert.equal(seat.played, undefined);
  seat.voice.readMessages(path, [...opening, { id: 3, author: "dm" }, { id: 4, author: "guest" }], floor);
  assert.equal(seat.played, path + "/narration/3.wav");
});

test("three consecutive turns keep narrating in order", async () => {
  const floor = { token: "steady-table", after: 0 };
  const seat = openSeat(floor);
  seat.voice.readMessages(path, messages, floor);
  assert.equal(seat.played, path + "/narration/3.wav");
  await seat.finishClip();
  seat.voice.readMessages(path, [...messages, {id: 4, author: "player"}, {id: 5, author: "dm"}], floor);
  assert.equal(seat.played, path + "/narration/5.wav");
  await seat.finishClip();
  seat.voice.readMessages(path, [...messages, { id: 5, author: "dm" }, { id: 7, author: "dm" }], floor);
  assert.equal(seat.played, path + "/narration/7.wav");
});

test("a speech error says what happened in plain words, without the browser code", async () => {
  const seat = micSeat();
  await seat.mic();
  seat.speech.onstart();
  seat.speech.onerror({ error: "network" });
  assert.match(seat.elements.get("mic-status").textContent, /İnternete ulaşılamadığı/);
  assert.doesNotMatch(seat.elements.get("mic-status").textContent, /network/);
  assert.equal(seat.win.roomMic.recording, false);
});

test("a stale microphone draft no longer marks typed chat as spoken", async () => {
  const seat = micSeat();
  await seat.mic();
  seat.speech.onstart();
  const result = Object.assign([{ transcript: "Kapiyi dinliyorum." }], { isFinal: true });
  seat.speech.onresult({ results: [result] });
  seat.timeouts.find(t => t.ms === 450).fn();
  assert.equal(seat.win.roomMic.speechDraft("Kapiyi dinliyorum."), true);
  assert.equal(seat.win.roomMic.speechDraft("Bambaska bir cumle."), false);
});

test("a public sentence survives hiding, but background private audio and page exit stop", async () => {
  const seat = openSeat(null);
  seat.voice.setWsConnected(true);
  seat.voice.readMessages(path, messages, null, {3: 2});
  seat.hide(true);
  seat.resolvePrefetch(path + "/narration/3.wav?part=1");
  await seat.finishClip();
  assert.equal(seat.played, "blob:cached-1");
  seat.events.pagehide();
  assert.equal(seat.played, undefined);
  seat.hide(false);
  seat.voice.setRoom("secret", true);
  seat.voice.readMessages("/api/scenes/secret", [], null);
  seat.voice.readMessages("/api/scenes/secret", messages, null);
  assert.ok(seat.played);
  seat.hide(true);
  assert.equal(seat.played, undefined);
});

test("late snapshots and toggling sound cannot replay an old turn", async () => {
  const seat = openSeat(null);
  seat.voice.setWsConnected(true);
  seat.voice.readMessages(path, messages, null);
  seat.voice.interrupt();
  seat.voice.readMessages(path, messages.slice(0, 1), null);
  seat.voice.readMessages(path, messages, null);
  assert.equal(seat.played, undefined);
  seat.voice.onFloor({token:"take", after:3});
  seat.events["narration-enabledchange"]();
  await new Promise(setImmediate);
  assert.equal(seat.played, undefined);
  seat.events["narration-replayclick"]();
  assert.equal(seat.played, path + "/narration/3.wav");
});

test("obsolete floor HTTP response after WS takeover cannot stop replay", async () => {
  const seat = openSeat(null);
  seat.voice.readMessages(path, messages, null);
  seat.voice.setWsConnected(true);
  await seat.deliverFloor({token:"late", after:3});
  assert.equal(seat.played, path + "/narration/3.wav");
});

test("20 interrupted prefetched replies cannot replace the next turn", async () => {
  const seat = openSeat(null);
  seat.voice.setWsConnected(true);
  for (let id = 2; id <= 21; id++) {
    seat.voice.readMessages(path, [{id, author:"dm"}], null, {[id]: 2});
    const end = seat.player.onended;
    end();
    seat.voice.onFloor({token:String(id), after:id});
    seat.resolvePrefetch(path + "/narration/" + id + ".wav?part=1");
    end();
  }
  seat.voice.readMessages(path, [{id:22,author:"dm"}], null);
  await new Promise(setImmediate);
  assert.equal(seat.played, path + "/narration/22.wav");
  assert.equal(seat.revoked.length, 20);
});

test("final prefix with unfinished correction stays an editable draft", async () => {
  const seat = micSeat();
  await seat.mic();
  seat.speech.onstart();
  seat.speech.onresult({results:[
    Object.assign([{transcript:"A"}], {isFinal:true}),
    Object.assign([{transcript:"hayır B"}], {isFinal:false}),
  ]});
  seat.speech.onend();
  assert.equal(seat.events["room-mic-final"], undefined);
  assert.equal(seat.elements.get("utterance-text").value, "A hayır B");
  assert.equal(seat.stops, 1);
});

test("recognizer stop timeout never commits on behalf of the player", async () => {
  const seat = micSeat();
  await seat.mic();
  seat.speech.onstart();
  seat.speech.stop = () => {};
  seat.speech.onresult({results:[Object.assign([{transcript:"A"}], {isFinal:true})]});
  seat.elements.get("mic-stop")._l.click();
  seat.timeouts.find(t => t.ms === 1200).fn();
  seat.speech.onend();
  assert.equal(seat.events["room-mic-final"], undefined);
  assert.equal(seat.elements.get("utterance-text").value,"A");
});

test("hung local availability check releases controls and ignores late success", async () => {
  const seat = micSeat();
  let release;
  seat.win.SpeechRecognition.available = () => new Promise(resolve => {release = resolve;});
  const pending = seat.mic();
  seat.timeouts.find(t => t.ms >= 8000).fn();
  release("available");
  await pending;
  assert.equal(seat.win.roomMic.recording,false);
  assert.equal(seat.elements.get("mic-start").disabled,false);
  assert.equal(seat.speech,undefined);
});

test("the Turkish pack downloads by itself, once, while browser recognition goes on", async () => {
  const seat = micSeat();
  let asked = 0;
  seat.win.SpeechRecognition.available = async () => "downloadable";
  seat.win.SpeechRecognition.install = async () => { asked++; throw new Error("no network"); };
  await seat.mic();
  assert.equal(asked, 1);
  assert.equal(seat.speech.processLocally, false);
  assert.equal(seat.win.roomMic.engine, "browser");
  seat.elements.get("mic-cancel")._l.click();
  await seat.mic();
  assert.equal(asked, 1);
});

test("a blocked prefetch releases the player and cannot resume after recovery", async () => {
  const seat = openSeat(null);
  seat.voice.setWsConnected(true);
  seat.voice.readMessages(path, messages, null, {3: 2});
  await seat.finishClip();
  assert.equal(seat.timers.size,1);
  [...seat.timers.values()][0]();
  assert.equal(seat.voice.playing,false);
  assert.match(seat.elements.get("narration-status").textContent,/yeniden/i);
  seat.voice.readMessages(path,[{id:4,author:"dm"}],null);
  seat.resolvePrefetch(path + "/narration/3.wav?part=1");
  await new Promise(setImmediate);
  assert.equal(seat.played,path + "/narration/4.wav");
  seat.player.onplaying();
  assert.equal(seat.timers.size,0);
});

test("a late recognizer cannot send a draft from a previous scene", async () => {
  const seat = micSeat();
  await seat.mic();
  seat.speech.onstart();
  seat.speech.onresult({results:[Object.assign([{transcript:"A"}],{isFinal:true})]});
  seat.win.roomMic.setRoom("onur/secret",true);
  seat.speech.onend();
  assert.equal(seat.events["room-mic-final"],undefined);
  assert.equal(seat.elements.get("utterance-text").value,"");
  assert.equal(seat.stops,1);
});

test("a new live capture does not expose the previous microphone draft on cancellation", async () => {
  const seat = micSeat();
  await seat.mic();
  seat.speech.onstart();
  seat.speech.onresult({results:[Object.assign([{transcript:"A"}],{isFinal:true})]});
  seat.speech.onend();
  assert.equal(seat.events["room-mic-final"].length,1);
  seat.win.roomMic.clearDraft();
  await seat.mic();
  seat.speech.onstart();
  seat.elements.get("mic-cancel")._l.click();
  seat.speech.onend();
  assert.equal(seat.events["room-mic-final"].length,1);
});

test("a superseded silence callback cannot finish a new capture",async()=>{
  const seat=micSeat();
  await seat.mic();
  seat.speech.onstart();
  seat.speech.onresult({results:[Object.assign([{transcript:"A"}],{isFinal:true})]});
  const stale=seat.timeouts.find(t=>t.ms===450).fn;
  seat.elements.get("mic-cancel")._l.click();
  await seat.mic();
  seat.speech.onstart();
  stale();
  assert.equal(seat.win.roomMic.recording,true);
  assert.equal(seat.elements.get("mic-stop").hidden,false);
});

test("no cloud recognition if the browser silently ignores local-only mode",async()=>{
  const seat=micSeat();
  seat.win.SpeechRecognition=class {
    static async available(){return "available";}
    get processLocally(){return false;}
    set processLocally(value){}
    start(){this.onstart();}
  };
  await seat.mic();
  assert.equal(seat.events["room-mic-floor"],undefined);
  assert.equal(seat.win.roomMic.recording,false);
  assert.match(seat.elements.get("mic-status").textContent,/kendi başına/i);
});

test("local stop survives re-enabling narration until explicit replay or a new turn", async () => {
  const seat = openSeat(null);
  seat.voice.setWsConnected(true);
  seat.voice.readMessages(path,messages,null);
  seat.events["narration-stopclick"]();
  seat.elements.get("narration-enabled").checked = false;
  seat.events["narration-enabledchange"]();
  seat.elements.get("narration-enabled").checked = true;
  seat.events["narration-enabledchange"]();
  await new Promise(setImmediate);
  assert.equal(seat.played,undefined);
  seat.voice.readMessages(path,[...messages,{id:4,author:"dm"}],null);
  assert.equal(seat.played,path+"/narration/4.wav");
});

test("DM'in yeni cevabı arka sekmede de okunur, özel sahneninki okunmaz", () => {
  const seat = openSeat(null);
  seat.hide(true);
  seat.voice.readMessages(path, messages, null);
  assert.equal(seat.played, path + "/narration/3.wav");
  seat.voice.setRoom("secret", true);
  seat.voice.readMessages("/api/scenes/secret", [], null);
  seat.voice.readMessages("/api/scenes/secret", messages, null);
  assert.equal(seat.played, undefined);
});

test("device-only mode refuses remote recognition when no pack is installed", async () => {
  const seat = micSeat();
  seat.elements.get("mic-mode").value = "device";
  seat.win.SpeechRecognition.available = async () => "unavailable";
  await seat.mic();
  assert.equal(seat.win.roomMic.recording, false);
  assert.equal(seat.speech, undefined);
  assert.match(seat.elements.get("mic-status").textContent, /ya da yaz/i);
});

test("hands-free mode counts words, not sounds, as speech and toggles mute", async () => {
  const seat = micSeat();
  seat.elements.get("mic-always-on").checked = true;
  await seat.mic();
  seat.speech.onstart();
  assert.equal(seat.events["room-mic-floor"], undefined);
  seat.speech.onspeechstart();
  assert.equal(seat.win.roomMic.speaking, false, "ses tek başına söz değildir");
  seat.speech.onresult({ results: [Object.assign([{ transcript: "Kapıyı" }], { isFinal: false })] });
  assert.equal(seat.win.roomMic.speaking, true);
  assert.equal(seat.events["room-mic-floor"], undefined);
  seat.elements.get("mic-mute")._l.click();
  assert.equal(seat.win.roomMic.recording, false);
  assert.equal(seat.elements.get("mic-mute").attrs["aria-label"], "Mikrofonu aç");
});

test("oyuncu konuşurken DM kısılır, susmaz; söz bitince sesi geri gelir", async () => {
  const seat = openSeat(null);
  seat.voice.setWsConnected(true);
  seat.voice.readMessages(path, messages, null, {3: 2});
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  seat.mic.speaking = true;
  seat.events["room-mic-change"]();
  await wait(200);
  assert.equal(seat.player.volume, 0.25);
  await seat.finishClip();
  assert.equal(seat.voice.playing, true, "parça arasında da konuşmaya takılmaz");
  seat.voice.readMessages(path, [...messages, {id: 4, author: "player"}], null, {3: 2});
  assert.equal(seat.voice.playing, true, "sözün masaya düşmesi DM'i kesmez");
  seat.mic.speaking = false;
  seat.events["room-mic-change"]();
  await wait(500);
  assert.equal(seat.player.volume, 1);
});

test("yeni cevap, çalan cümlenin sonu yakınsa onu bekler", async () => {
  const seat = openSeat(null);
  seat.voice.setWsConnected(true);
  seat.voice.readMessages(path, messages, null, {3: 2});
  Object.assign(seat.player, { duration: 8, currentTime: 5 });
  seat.voice.readMessages(path, [...messages, {id: 4, author: "player"}, {id: 5, author: "dm"}], null);
  assert.equal(seat.played, path + "/narration/3.wav?part=0");
  await seat.finishClip();
  assert.equal(seat.played, path + "/narration/5.wav");
});

test("yeni cevap uzun cümlenin ortasında gelirse ses kısılarak geçer", async () => {
  const seat = openSeat(null);
  seat.voice.setWsConnected(true);
  seat.voice.readMessages(path, messages, null);
  Object.assign(seat.player, { duration: 20, currentTime: 2 });
  seat.voice.readMessages(path, [...messages, {id: 4, author: "player"}, {id: 5, author: "dm"}], null);
  assert.equal(seat.played, path + "/narration/3.wav");
  await new Promise(resolve => setTimeout(resolve, 600));
  assert.equal(seat.played, path + "/narration/5.wav");
  assert.equal(seat.player.volume, 1);
});

test("yeni cevaba geçerken duraklatmak ikisini de durdurur, sürdürünce yenisi çalar", async () => {
  const seat = openSeat(null);
  seat.voice.setWsConnected(true);
  seat.voice.readMessages(path, messages, null);
  Object.assign(seat.player, { duration: 20, currentTime: 2 });
  seat.voice.readMessages(path, [...messages, {id: 4, author: "player"}, {id: 5, author: "dm"}], null);
  seat.events["narration-stopclick"]();
  await new Promise(resolve => setTimeout(resolve, 600));
  assert.equal(seat.played, undefined);
  assert.equal(seat.voice.paused, true);
  seat.events["narration-stopclick"]();
  assert.equal(seat.played, path + "/narration/5.wav");
  assert.equal(seat.voice.paused, false);
});

test("DM kendi sesini tanır, oyuncunun sözünü kendisininki sanmaz", () => {
  const seat = openSeat(null);
  seat.voice.setWsConnected(true);
  seat.voice.readMessages(path, [...messages.slice(0, 2), {id: 3, author: "dm",
    text: "Nesvar baltasını tahtadan çekip bir adım öne çıkar. “Burada bekleyecek vaktimiz yok,” der."}], null);
  assert.equal(seat.voice.echoes("nesvar baltasını tahtadan çekip bir adım"), true);
  assert.equal(seat.voice.echoes("Burada bekleyecek vaktimiz var der"), true);
  for (const said of ["Nesvar'a yaklaşıyorum ve baltasını soruyorum.", "Bir adım", "Burada bekleyecek misin?"]) {
    assert.equal(seat.voice.echoes(said), false, said);
  }
});

test("tek düğme: çalarken duraklatır, aynı düğme kaldığı yerden sürdürür", async () => {
  const seat = openSeat(null);
  seat.voice.setWsConnected(true);
  seat.voice.readMessages(path, messages, null);
  const button = seat.elements.get("narration-stop");
  const attrs = {};
  button.setAttribute = (name, value) => { attrs[name] = value; };
  assert.equal(seat.played, path + "/narration/3.wav");
  const src = seat.player.src;
  seat.events["narration-stopclick"]();
  assert.equal(seat.played, undefined, "duraklatınca ses durur");
  assert.equal(seat.voice.paused, true);
  assert.equal(attrs["data-state"], "paused");
  assert.equal(attrs["aria-label"], "DM sesini sürdür");
  assert.notEqual(button.hidden, true, "düğme duraklatılmışken de görünür kalır");
  assert.equal(seat.player.src, src, "parça kaynağı korunur, konum baştan başlamaz");
  seat.events["narration-stopclick"]();
  await new Promise(setImmediate);
  assert.equal(seat.voice.paused, false);
  assert.equal(seat.played, path + "/narration/3.wav", "kaldığı yerden sürer");
  assert.equal(attrs["data-state"], "playing");
  assert.equal(attrs["aria-label"], "DM’i duraklat");
});

test("duraklatılmışken parça bitişi/zaman aşımı sesi öldürmez; yeni DM yanıtı temiz başlar", async () => {
  const seat = openSeat(null);
  seat.voice.setWsConnected(true);
  seat.voice.readMessages(path, messages, null);
  seat.events["narration-stopclick"]();
  assert.equal(seat.timers.size, 0, "duraklatınca 30 sn bekçisi kurulu kalmaz");
  seat.voice.readMessages(path, [...messages, {id: 4, author: "player"}, {id: 5, author: "dm"}], null);
  assert.equal(seat.voice.paused, false, "yeni yanıt duraklatmayı sıfırlar");
  assert.equal(seat.played, path + "/narration/5.wav");
});

test("oyuncu söz alınca duraklatılmış ses de tamamen kesilir", async () => {
  const seat = openSeat(null);
  seat.voice.setWsConnected(true);
  seat.voice.readMessages(path, messages, null);
  seat.events["narration-stopclick"]();
  seat.voice.onFloor({token: "mic", after: 3});
  assert.equal(seat.voice.paused, false);
  assert.equal(seat.voice.playing, false);
});

test("parça yüklenirken duraklatmak (play AbortError) sesi öldürmez; sürdürünce çalar", async () => {
  const seat = openSeat(null);
  seat.voice.setWsConnected(true);
  let abort;
  seat.player.play = function () { return new Promise((_, reject) => { abort = reject; }); };
  seat.voice.readMessages(path, messages, null);
  const button = seat.elements.get("narration-stop");
  button.setAttribute = () => {};
  seat.events["narration-stopclick"]();
  abort({ name: "AbortError" });
  await new Promise(setImmediate);
  assert.equal(seat.voice.paused, true, "duraklatma korunur");
  assert.notEqual(button.hidden, true, "düğme kaybolmaz");
  let played = false;
  seat.player.play = function () { played = true; return Promise.resolve(); };
  seat.events["narration-stopclick"]();
  await new Promise(setImmediate);
  assert.equal(played, true, "sürdürünce yüklenen parça çalar");
  assert.equal(seat.voice.paused, false);
});

test("a told text reports whether it was heard to the end", async () => {
  const seat = openSeat({ token: "t", after: 0 });
  const heard = seat.voice.tell({ id: 9, url: path + "/narration/9.wav", parts: 1 });
  assert.equal(seat.voice.playing, true);
  await seat.finishClip();
  assert.equal(await heard, true);
  const cut = seat.voice.tell({ id: 9, url: path + "/narration/9.wav", parts: 1 });
  seat.voice.interrupt();
  assert.equal(await cut, false);
  seat.elements.get("narration-enabled").checked = false;
  assert.equal(await seat.voice.tell({ id: 9, url: "x", parts: 1 }), false);
});

const CHROME = "Mozilla/5.0 Chrome/143.0 Safari/537.36";
const tick = () => new Promise(setImmediate);

test("a tested browser hears the voice while it is still being made", async () => {
  const seat = openSeat(null, CHROME);
  seat.voice.readMessages(path, messages, null);
  await tick();
  assert.equal(seat.played, path + "/narration/3.wav?live=1");
  const phone = openSeat(null, "Mozilla/5.0 (iPhone) CriOS/143.0 Safari/604.1");
  phone.voice.readMessages(path, messages, null);
  await tick();
  assert.equal(phone.played, path + "/narration/3.wav");
});

test("the next part never waits for its download", async () => {
  const seat = openSeat(null, CHROME);
  seat.voice.readMessages(path, messages, null, {3: 3});
  await tick();
  assert.equal(seat.played, path + "/narration/3.wav?part=0&live=1");
  await seat.finishClip();
  assert.equal(seat.played, path + "/narration/3.wav?part=1&live=1");
  seat.resolvePrefetch(path + "/narration/3.wav?part=2");
  await tick();
  await tick();
  await seat.finishClip();
  await tick();
  assert.match(seat.played, /^blob:/);
});

test("a live voice that does not open is asked once more as a whole", async () => {
  const seat = openSeat(null, CHROME);
  const asked = [];
  let broken = true;
  seat.player.play = function () {
    asked.push(this.src);
    return this.src.includes("live=1") || broken ? Promise.reject(new Error("NotSupportedError")) : Promise.resolve();
  };
  broken = false;
  seat.voice.readMessages(path, messages, null);
  await tick();
  seat.player.error = null;
  seat.player.onerror?.({});  // bırakılan adresin geciken hatası
  assert.deepEqual(asked, [path + "/narration/3.wav?live=1", path + "/narration/3.wav"]);
  assert.equal(seat.voice.playing, true);
  broken = true;
  seat.voice.replay();
  await tick();
  assert.equal(asked.length, 4);
  assert.equal(seat.voice.playing, false);
});

test("cevabın ardından gelen gelişme cevabı ezmez: ikisi sırayla okunur", async () => {
  const seat = openSeat(null);
  seat.voice.setWsConnected(true);
  const lines = [...messages, {id: 4, author: "dm"}];
  assert.equal(seat.voice.block(lines).map(line => line.id).join(), "3,4");
  seat.voice.readMessages(path, lines, null);
  assert.equal(seat.played, path + "/narration/3.wav");
  await seat.finishClip();
  assert.equal(seat.played, path + "/narration/4.wav");
  await seat.finishClip();
  assert.equal(seat.voice.playing, false);
});

test("gelişme sonradan ulaşırsa okunan cevabı kesmez; oyuncunun yeni sözüne gelen cevap keser", async () => {
  const seat = openSeat(null);
  seat.voice.setWsConnected(true);
  seat.voice.readMessages(path, messages, null);
  Object.assign(seat.player, { duration: 20, currentTime: 2 });
  const late = [...messages, {id: 4, author: "dm"}];
  seat.voice.readMessages(path, late, null);
  await new Promise(resolve => setTimeout(resolve, 600));
  assert.equal(seat.played, path + "/narration/3.wav");
  seat.voice.readMessages(path, [...late, {id: 5, author: "player"}, {id: 6, author: "dm"}], null);
  await new Promise(resolve => setTimeout(resolve, 600));
  assert.equal(seat.played, path + "/narration/6.wav");
});

test("DM dur cevabı da sıradaki gelişmeyi de susturur", async () => {
  const seat = openSeat(null);
  seat.voice.setWsConnected(true);
  const lines = [...messages, {id: 4, author: "dm"}];
  seat.voice.readMessages(path, lines, null);
  seat.voice.onFloor({ token: "dur", after: 4 });
  assert.equal(seat.played, undefined);
  seat.voice.readMessages(path, lines, { token: "dur", after: 4 });
  assert.equal(seat.played, undefined);
});

function deferredTableAudio() {
  const seat = openSeat(null);
  seat.voice.setWsConnected(true);
  seat.hide(true);
  seat.player.play = () => new Promise(() => {});
  seat.voice.readMessages(path, messages, null);
  seat.player.readyState = 4;
  [...seat.timers.values()][0]();
  return seat;
}

test("ready public audio deferred by a hidden tab keeps its pending play and queue", async () => {
  const seat = deferredTableAudio();
  assert.ok(seat.voice.playing);
  seat.voice.readMessages(path, [...messages, { id: 4, author: "dm" }], null);
  seat.hide(false);
  assert.equal(seat.timers.size, 1);
  assert.match(seat.player.src, /3\.wav$/);
  seat.player.onplaying();
  assert.equal(seat.timers.size, 0);
  await seat.finishClip();
  assert.match(seat.player.src, /4\.wav$/);
});

test("deferred audio still expires if the foreground cannot start it", () => {
  const seat = deferredTableAudio();
  assert.ok(seat.voice.playing);
  seat.hide(false);
  [...seat.timers.values()][0]();
  assert.equal(seat.voice.playing, false);
});

test("background recovery respects pause, interruption, page exit and actual playback", () => {
  for (const act of [s => s.voice.toggle(), s => s.voice.interrupt(), s => s.events.pagehide(),
                     s => s.player.onplaying(), s => s.voice.onFloor({token:"take", after:3})]) {
    const seat = deferredTableAudio();
    assert.ok(seat.voice.playing);
    act(seat);
    seat.hide(false);
    assert.equal(seat.timers.size, 0);
  }
});

test("a hidden stalled prefetch cannot borrow readyState from the finished part", async () => {
  const seat = openSeat(null);
  seat.voice.setWsConnected(true);
  seat.voice.readMessages(path, messages, null, {3: 2});
  seat.player.onplaying();
  seat.hide(true);
  seat.player.readyState = 4;
  seat.player.ended = true;
  await seat.finishClip();
  [...seat.timers.values()][0]();
  assert.equal(seat.voice.playing, false);
});
