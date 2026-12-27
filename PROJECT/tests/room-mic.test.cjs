const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const { runInNewContext } = require("node:vm");

const source = readFileSync(join(__dirname, "../room-mic.js"), "utf8");
const HEARD = "Mağaranın ağzından soğuk bir hava geliyor.";

function element(id, value = "") {
  const listeners = new Map();
  return {
    id, value, textContent: "", hidden: false, disabled: false, checked: false,
    dataset: {}, listeners,
    children: [],
    replaceChildren(...children) { this.children = children; },
    addEventListener(type, handler) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(handler);
    },
    dispatch(type, event = {}) {
      return Promise.all((listeners.get(type) || []).map(handler => handler(event)));
    },
  };
}

function harness({ sttAvailable = true, text = HEARD, level = 0 } = {}) {
  const elements = new Map();
  const byId = id => {
    if (!elements.has(id)) elements.set(id, element(id, id === "mic-mode" ? "live" : ""));
    return elements.get(id);
  };
  const windowListeners = new Map();
  const documentListeners = new Map();
  const requests = [];
  const finals = [];
  const workers = [];
  const timers = new Set();
  let seed = 7;
  const noise = () => (seed = seed * 16807 % 2147483647) / 1073741823.5 - 1;
  const state = { breath: false, level, offset: 0, opened: 0, deny: null };

  const track = { stopped: false, addEventListener() {}, stop() { this.stopped = true; } };
  const stream = { getAudioTracks: () => [track], getTracks: () => [track] };

  class MediaRecorderStub {
    static isTypeSupported() { return true; }
    constructor(_stream, options = {}) {
      this.mimeType = options.mimeType || "audio/webm";
      this.state = "inactive";
      this.ondataavailable = null;
      this.onstop = null;
    }
    start() { this.state = "recording"; }
    stop() {
      this.state = "inactive";
      this.ondataavailable?.({ data: new Blob(["ses"]) });
      this.onstop?.();
    }
  }

  class AudioContextStub {
    constructor() { this.state = "running"; }
    resume() { this.state = "running"; }
    createAnalyser() {
      return {
        fftSize: 1024,
        // Konuşma: 150 Hz'lik ses teli titreşimi. Nefes: aynı yükseklikte, perdesiz gürültü.
        getFloatTimeDomainData(buffer) {
          const scale = state.level * (state.breath ? Math.sqrt(3) : Math.SQRT2);
          for (let i = 0; i < buffer.length; i++) {
            buffer[i] = scale * (state.breath ? noise() : Math.sin(2 * Math.PI * 150 * i / 48000));
          }
        },
      };
    }
    createMediaStreamSource() { return { connect() {} }; }
    close() { this.state = "closed"; }
  }

  const engines = [];
  class SpeechStub {
    constructor() { engines.push(this); }
    start() { this.onstart?.(); }
    stop() { this.onend?.(); }
    abort() {}
  }

  // A dedicated worker is what keeps the VAD alive in a hidden tab; the stub records
  // the interval it was asked for and lets the test deliver ticks by hand.
  class WorkerStub {
    constructor(url) {
      this.url = url;
      this.posted = [];
      this.terminated = false;
      this.onmessage = null;
      workers.push(this);
    }
    postMessage(value) { this.posted.push(value); }
    terminate() { this.terminated = true; }
    tick(times = 1) {
      for (let index = 0; index < times; index += 1) this.onmessage?.({ data: 1 });
    }
  }

  const clock = {
    setTimeout(fn, ms) { const id = setTimeout(fn, ms); timers.add(id); return id; },
    clearTimeout(id) { timers.delete(id); clearTimeout(id); },
    setInterval(fn, ms) { const id = setInterval(fn, ms); timers.add(id); return id; },
    clearInterval(id) { timers.delete(id); clearInterval(id); },
  };

  const fetchStub = async (path, options = {}) => {
    requests.push({ path, options });
    if (!options.method || options.method === "GET") {
      return { ok: true, status: 200, json: async () => ({ available: sttAvailable, model: "whisper-large-v3-turbo" }) };
    }
    return { ok: true, status: 200, json: async () => ({ text, provider: "groq", seconds: 0.42 }) };
  };

  const window = {
    addEventListener(type, handler) {
      if (!windowListeners.has(type)) windowListeners.set(type, []);
      windowListeners.get(type).push(handler);
    },
    dispatchEvent(event) {
      if (event.type === "room-mic-final") finals.push(event.detail);
      for (const handler of windowListeners.get(event.type) || []) handler(event);
      return true;
    },
    roomVoice: { unlock() {} },
    SpeechRecognition: SpeechStub,
    AudioContext: AudioContextStub,
    Worker: WorkerStub,
  };

  const document = {
    hidden: false,
    getElementById: byId,
    createElement: tag => element(tag),
    addEventListener(type, handler) {
      if (!documentListeners.has(type)) documentListeners.set(type, []);
      documentListeners.get(type).push(handler);
    },
    fire(type, event = {}) {
      for (const handler of documentListeners.get(type) || []) handler(event);
    },
  };

  const sandbox = {
    window, document, console,
    navigator: { mediaDevices: { getUserMedia: async () => { state.opened += 1; if (state.deny) throw state.deny; return stream; } } },
    MediaRecorder: MediaRecorderStub,
    AbortController, Blob, Event, CustomEvent, Promise, Math, JSON, Object, Array, String, Number, Boolean,
    Error, Set, Map, isNaN, parseFloat, parseInt,
    Date: { now: () => 1_700_000_000_000 + state.offset },
    URL: { createObjectURL: () => "blob:vaelthar-tick", revokeObjectURL() {} },
    Worker: WorkerStub,
    fetch: fetchStub,
    performance,
    ...clock,
  };

  runInNewContext(source, sandbox);
  return {
    window, sandbox, state, track, engines, byId, requests, finals, workers, elements,
    documentListeners, windowListeners, timers,
    setLevel(value) { state.level = value; state.breath = false; },
    breathe(value) { state.level = value; state.breath = true; },
    advance(ms) { state.offset += ms; },
    stop: () => { for (const id of timers) { clearTimeout(id); clearInterval(id); } timers.clear(); },
  };
}

const settle = () => new Promise(resolve => setTimeout(resolve, 30));

test("a worker ticker keeps the VAD running and the clip is uploaded on silence", async () => {
  const room = harness();
  try {
    room.window.roomMic.setRoom("A/onur/alley", true, "A/onur");
    await room.byId("mic-start").dispatch("click");
    // The VAD timer runs inside a worker, not in the throttled page timer.
    assert.equal(room.workers.length, 1);
    assert.equal(room.workers[0].posted[0], 20);
    assert.ok(room.byId("mic-status").textContent.includes("sunucu tanıması"));

    room.setLevel(0.05);
    room.workers[0].tick(10);            // ≈200 ms gerçek ses
    assert.match(room.byId("mic-status").textContent, /Seni duyuyorum/);

    room.advance(900);
    room.setLevel(0);
    room.workers[0].tick();
    await settle();

    const upload = room.requests.find(item => item.options.method === "POST");
    assert.ok(upload, "the clip reaches /api/stt");
    assert.equal(upload.options.headers["X-Vaelthar-Seat"], "A/onur");
    assert.equal(upload.options.headers["Content-Type"], "audio/webm");
    assert.equal(room.byId("utterance-text").value, HEARD);
    assert.deepEqual(room.finals, [HEARD], "live mode hands the sentence straight to the table");
    assert.match(room.byId("mic-status").textContent, /sunucu tanıması \d+ ms/);
  } finally {
    room.stop();
  }
});

test("nefes ne kadar yüksek olursa olsun söz sayılmaz, kısık konuşma sayılır", async () => {
  const room = await openMic();
  try {
    room.setLevel(0.001);
    room.workers.at(-1).tick(50);
    room.breathe(0.08);
    room.workers.at(-1).tick(100);
    assert.equal(room.window.roomMic.speaking, false);
    assert.equal(room.window.roomMic.diag.heard, false);
    room.setLevel(0.014);
    room.workers.at(-1).tick(12);
    assert.equal(room.window.roomMic.speaking, true, "nefesin hemen ardından gelen kısık söz duyulur");
    assert.equal(room.requests.some(item => item.options.method === "POST"), false);
  } finally { room.stop(); }
});

test("gerçek konuşma kaydı perdeyi geçer, nefes ve üfleme geçmez", () => {
  const room = harness();
  room.stop();
  const { voicing } = room.window.roomMicMath;
  const share = samples => {
    let loud = 0, voiced = 0;
    for (let at = 0; at + 1024 <= samples.length; at += 441) {
      const part = samples.subarray(at, at + 1024);
      if (Math.sqrt(part.reduce((sum, v) => sum + v * v, 0) / 1024) < 0.01) continue;
      loud++;
      if (voicing(part, 22050) > 0.6) voiced++;
    }
    return voiced / loud;
  };
  for (const name of ["dm", "darius"]) {
    const wav = readFileSync(join(__dirname, "../audio/" + name + ".wav"));
    const samples = Float32Array.from({ length: (wav.length - 44) >> 1 }, (_, i) => wav.readInt16LE(44 + i * 2) / 32768);
    assert.ok(share(samples) > 0.8, name + " " + share(samples));
  }
  let seed = 3;
  const noise = () => (seed = seed * 16807 % 2147483647) / 1073741823.5 - 1;
  let soft = 0;
  assert.equal(share(Float32Array.from({ length: 44100 }, () => noise() * 0.2)), 0);
  assert.ok(share(Float32Array.from({ length: 44100 }, () => (soft += (noise() - soft) * 0.25))) < 0.02);
});

test("fanlı odada eşik yükselir, sessiz odada düşük kalır; oyuncu hassasiyeti seçer", async () => {
  const room = await openMic();
  try {
    room.breathe(0.001);
    room.workers.at(-1).tick(50);
    assert.equal(room.window.roomMic.diag.threshold, 0.01);
    room.breathe(0.009);
    room.workers.at(-1).tick(1500);
    assert.ok(room.window.roomMic.diag.threshold > 0.02);
    room.breathe(0.0005);
    room.workers.at(-1).tick(100);
    room.byId("mic-sensitivity").value = "high";
    room.workers.at(-1).tick();
    assert.equal(room.window.roomMic.diag.threshold, 0.005);
  } finally { room.stop(); }
});

test("konuşmak DM'i susturmaz: kesme yok, masaya susturma haberi gitmez", async () => {
  const room = await openMic();
  try {
    let cuts = 0;
    room.window.roomVoice = { playing: true, interrupt() { cuts += 1; }, unlock() {} };
    const floors = [];
    room.window.addEventListener("room-mic-floor", event => floors.push(event));
    room.setLevel(0.05);
    room.workers.at(-1).tick(3);
    assert.equal(room.window.roomMic.speaking, false, "60 ms ses söz değildir");
    room.workers.at(-1).tick(7);
    assert.equal(room.window.roomMic.speaking, true);
    assert.equal(cuts, 0);
    assert.equal(floors.length, 0);
    assert.match(room.byId("mic-status").textContent, /DM kısıldı/);
    assert.ok(room.window.__bargeIn.at(-1).detectMs >= 0);
  } finally { room.stop(); }
});

test("DM dur deyince DM susar, söz masaya hamle olarak gitmez", async () => {
  const spare = harness();
  spare.stop();
  const { hushes } = spare.window.roomMicMath;
  for (const said of ["DM dur.", "D.M., sus!", "Dur DM", "Di em dur lütfen", "Tamam DM yeter", "DM kes", "DM sussana"]) assert.equal(hushes(said), true, said);
  for (const said of ["Dur!", "DM durumu anlat", "DM, durduğum yerden ne görüyorum?", "Nesvar dur", "DM"]) assert.equal(hushes(said), false, said);
  const room = await openMic({ text: "DM, dur." });
  try {
    let cuts = 0, floors = 0;
    room.window.roomVoice = { playing: true, interrupt() { cuts += 1; }, unlock() {} };
    room.window.addEventListener("room-mic-floor", () => { floors += 1; });
    speak(room);
    await settle();
    assert.deepEqual([cuts, floors, room.finals.length], [1, 1, 0]);
  } finally { room.stop(); }
});

test("hoparlörden dönen DM sesi oyuncunun sözü sayılmaz", async () => {
  const room = await openMic();
  try {
    room.window.roomVoice = { playing: true, echoes: text => text === HEARD, unlock() {} };
    speak(room);
    await settle();
    assert.deepEqual(room.finals, []);
    assert.match(room.byId("mic-status").textContent, /kendi sesi/);
  } finally { room.stop(); }
});

test("söylenen cümle sunucu tanımasında da konuşurken altta görünür", async () => {
  const room = await openMic();
  try {
    await settle();
    const engine = room.engines[0];
    const say = text => engine.onresult({ results: [Object.assign([{ transcript: text }], { isFinal: false })] });
    say("uğultu");
    assert.equal(room.byId("mic-preview").textContent, "", "konuşma başlamadan yazı çıkmaz");
    room.setLevel(0.05);
    room.workers.at(-1).tick(10);
    say("uğultu gemiye doğru");
    assert.equal(room.byId("mic-preview").textContent, "gemiye doğru");
    room.setLevel(0);
    room.advance(900);
    room.workers.at(-1).tick();
    await settle();
    assert.equal(room.byId("mic-preview").textContent, HEARD, "bitince sunucunun yazdığı cümle kalır");
    assert.deepEqual(room.finals, [HEARD]);
    assert.equal(room.engines.length, 1, "cümleler arasında dinleyici yeniden kurulmaz");
  } finally { room.stop(); }
});

test("uzun sözdeki duraksamada DM bir kez onaylar, kısa sözde susar", async () => {
  const room = await openMic();
  try {
    let nods = 0;
    room.window.roomVoice = { playing: false, nod() { nods += 1; }, unlock() {} };
    const phrase = ticks => {
      room.setLevel(0.05);
      room.workers.at(-1).tick(ticks);
      room.setLevel(0);
      room.advance(300);
      room.workers.at(-1).tick(2);
    };
    phrase(20);
    assert.equal(nods, 0);
    phrase(160);
    assert.equal(nods, 1);
    phrase(160);
    assert.equal(nods, 1, "dakikada en çok bir");
  } finally { room.stop(); }
});

test("sürekli dinlemede sessizlik mikrofonu kapatmaz, kayıt yenilenir", async () => {
  const room = harness();
  try {
    room.byId("mic-always-on").checked = true;
    room.window.roomMic.setRoom("A/onur/alley", true, "A/onur");
    await room.byId("mic-start").dispatch("click");
    room.setLevel(0.001);
    room.workers[0].tick();
    room.advance(61000);
    room.workers[0].tick();
    await new Promise(resolve => setTimeout(resolve, 200));
    assert.equal(room.window.roomMic.recording, true, "dinleme yeniden başlamış olmalı");
    assert.equal(room.workers.length, 1, "kayıt aynı anda yenilenir, mikrofon arada sağır kalmaz");
    assert.notEqual(room.window.roomMic.diag.keepListening, false);
  } finally {
    room.stop();
  }
});

test("a sound shorter than 120 ms voiced is never uploaded", async () => {
  const room = harness();
  try {
    room.window.roomMic.setRoom("A/onur/alley", true, "A/onur");
    await room.byId("mic-start").dispatch("click");
    room.setLevel(0.05);
    room.workers[0].tick(3);             // 60 ms
    room.advance(900);
    room.setLevel(0);
    room.workers[0].tick();
    await settle();
    assert.equal(room.requests.filter(item => item.options.method === "POST").length, 0);
    assert.equal(room.window.roomMic.speaking, false);
  } finally {
    room.stop();
  }
});

test("a short command closes after 520 ms of silence, a long story waits longer", async () => {
  async function clipClosesAfter(voicedTicks, pause) {
    const room = harness();
    try {
      room.window.roomMic.setRoom("A/onur/alley", true, "A/onur");
      await room.byId("mic-start").dispatch("click");
      room.setLevel(0.05);
      room.workers[0].tick(voicedTicks);
      room.setLevel(0);
      room.advance(pause);
      room.workers[0].tick();
      await settle();
      return room.requests.some(item => item.options.method === "POST");
    } finally {
      room.stop();
    }
  }
  assert.equal(await clipClosesAfter(20, 560), true, "0.4 s komut, 560 ms sonra kapanır");
  assert.equal(await clipClosesAfter(20, 400), false, "400 ms susma cümle sonu sayılmaz");
  assert.equal(await clipClosesAfter(500, 560), false, "10 s anlatıda 560 ms duraksama kapatmaz");
  assert.equal(await clipClosesAfter(500, 820), true);
});

test("a 429 from the server switches this page to the browser engine", async () => {
  const room = harness();
  try {
    const original = room.sandbox.fetch;
    room.sandbox.fetch = async (path, options = {}) => options.method === "POST"
      ? { ok: false, status: 429, json: async () => ({ detail: "Kota dolu." }) }
      : original(path, options);
    room.window.roomMic.setRoom("A/onur/alley", true, "A/onur");
    await room.byId("mic-start").dispatch("click");
    room.setLevel(0.05);
    room.workers[0].tick(10);
    room.advance(900);
    room.setLevel(0);
    room.workers[0].tick();
    await settle();
    assert.match(room.byId("mic-status").textContent, /Tarayıcı tanımasına geçildi/);
    await room.byId("mic-start").dispatch("click");
    assert.equal(room.workers.length, 1, "ikinci başlatma sunucu hattını (worker) kurmaz");
  } finally {
    room.stop();
  }
});

test("a clip with no speech is never uploaded", async () => {
  const room = harness();
  try {
    room.window.roomMic.setRoom("alley", true);
    await room.byId("mic-start").dispatch("click");
    room.workers[0].tick(3);              // room noise only, below the speech floor
    await room.byId("mic-stop").dispatch("click");
    await settle();
    assert.equal(room.requests.filter(item => item.options.method === "POST").length, 0);
    assert.match(room.byId("mic-status").textContent, /Ses algılanmadı/);
  } finally {
    room.stop();
  }
});

test("switching tabs no longer closes the microphone", async () => {
  const room = harness();
  try {
    room.window.roomMic.setRoom("alley", true);
    await room.byId("mic-start").dispatch("click");
    assert.equal(room.window.roomMic.recording, true);
    // A shared-scene capture stays open when the tab is hidden.
    room.sandbox.document.hidden = true;
    room.sandbox.document.fire("visibilitychange");
    assert.equal(room.window.roomMic.recording, true, "a hidden tab keeps listening until the user stops it");
    room.sandbox.document.hidden = false;
    room.sandbox.document.fire("visibilitychange");
    assert.equal(room.window.roomMic.recording, true);
    await room.byId("mic-cancel").dispatch("click");
    await settle();
    assert.equal(room.requests.filter(item => item.options.method === "POST").length, 0,
      "a cancelled clip is never uploaded");
    assert.equal(room.window.roomMic.recording, false);
  } finally {
    room.stop();
  }
});

test("a server no-speech answer is reported calmly, not as a failure", async () => {
  const room = harness();
  try {
    room.window.roomMic.setRoom("alley", true);
    await room.byId("mic-start").dispatch("click");
    room.setLevel(0.05);
    room.workers[0].tick(10);
    // The table answers 422 for a clip that carried no speech.
    room.sandbox.fetch = async (path, options = {}) => {
      if (!options.method) return { ok: true, status: 200, json: async () => ({ available: true }) };
      return { ok: false, status: 422, json: async () => ({ detail: "Ses geldi ama konuşma yok." }) };
    };
    room.advance(900);
    room.setLevel(0);
    room.workers[0].tick();
    await settle();
    assert.match(room.byId("mic-status").textContent, /konuşma yok/);
    assert.doesNotMatch(room.byId("mic-status").textContent, /\(\d+ ms\)/);
  } finally {
    room.stop();
  }
});

test("the browser engine stays the fallback when the table has no key", async () => {
  const room = harness({ sttAvailable: false });
  try {
    room.window.roomMic.setRoom("alley", true);
    await room.byId("mic-start").dispatch("click");
    assert.match(room.byId("mic-status").textContent, /tarayıcı tanıması/);
    assert.equal(room.requests.filter(item => item.options.method === "POST").length, 0);
  } finally {
    room.stop();
  }
});

test("device-only mode never probes the configured server or starts a remote recognizer", async () => {
  const room = harness();
  try {
    room.window.roomMic.setRoom("A/onur/alley", true, "A/onur");
    room.byId("mic-mode").value = "device";
    await room.byId("mic-start").dispatch("click");
    assert.equal(room.requests.length, 0);
    assert.equal(room.window.roomMic.recording, false);
    assert.match(room.byId("mic-status").textContent, /Yerel/);
  } finally { room.stop(); }
});

test("hiding a private scene cancels the recorder without uploading", async () => {
  const room = harness({level: 0.05});
  try {
    room.window.roomMic.setRoom("A/onur/secret", true, "A/onur");
    await room.byId("mic-start").dispatch("click");
    room.workers[0].tick();
    room.sandbox.document.hidden = true;
    room.sandbox.document.fire("visibilitychange");
    assert.equal(room.window.roomMic.recording, false);
    assert.equal(room.requests.some(r => r.options.method === "POST"), false);
    assert.deepEqual(room.finals, []);
  } finally { room.stop(); }
});

async function openMic(options) {
  const room = harness(options);
  room.byId("mic-always-on").checked = true;
  room.window.roomMic.setRoom("A/onur/alley", true, "A/onur");
  await room.byId("mic-start").dispatch("click");
  return room;
}
function speak(room) {
  room.setLevel(0.05);
  room.workers.at(-1).tick(10);
  room.setLevel(0);
  room.advance(900);
  room.workers.at(-1).tick();
}
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));

test("sürekli dinlemede cümle çevrilirken mikrofon açık kalır ve aygıt yeniden istenmez", async () => {
  const room = await openMic();
  try {
    const answers = [];
    const original = room.sandbox.fetch;
    room.sandbox.fetch = (path, options = {}) => options.method === "POST"
      ? new Promise(resolve => answers.push(text => resolve({ ok: true, status: 200, json: async () => ({ text }) })))
      : original(path, options);
    speak(room);
    await settle();
    assert.equal(room.window.roomMic.recording, true, "çeviri beklenirken yeni kayıt başlamış olmalı");
    speak(room);
    await settle();
    assert.equal(answers.length, 2);
    answers[1]("İkinci.");               // ters sırada gelen cevaplar söylenme sırasını bozmaz
    await settle();
    assert.deepEqual(room.finals, []);
    answers[0]("Birinci.");
    await settle();
    assert.deepEqual(room.finals, ["Birinci.", "İkinci."]);
    assert.equal(room.state.opened, 1, "tek mikrofon izni, tek aygıt");
    assert.equal(room.track.stopped, false);
  } finally { room.stop(); }
});

test("bağlantı kopup dönünce ve sahne değişince mikrofon tıklamadan geri açılır", async () => {
  const room = await openMic();
  try {
    room.window.roomMic.setRoom("A/onur/alley", false, "A/onur");
    assert.equal(room.window.roomMic.recording, false);
    assert.equal(room.track.stopped, true, "kopukken aygıt bırakılır");
    room.window.roomMic.setRoom("A/onur/alley", true, "A/onur");
    await wait(60);
    assert.equal(room.window.roomMic.recording, true);
    room.window.roomMic.setRoom("A/onur/tavern", true, "A/onur");
    await wait(200);
    assert.equal(room.window.roomMic.recording, true);
    room.window.roomMic.setRoom(null, false);
    room.window.roomMic.setRoom("A/onur/alley", true, "A/onur");
    await wait(200);
    assert.equal(room.window.roomMic.recording, false, "masadan ayrılmak mikrofonu kapatır");
  } finally { room.stop(); }
});

test("sessize alınca kapanır, cümleyi gönderme düğmesi mikrofonu kapatmaz", async () => {
  const room = await openMic();
  try {
    assert.equal(room.byId("mic-cancel").hidden, true, "konuşma yokken iptal düğmesi görünmez");
    room.setLevel(0.05);
    room.workers.at(-1).tick(8);
    assert.equal(room.byId("mic-cancel").hidden, false);
    await room.byId("mic-cancel").dispatch("click");
    await wait(200);
    assert.equal(room.window.roomMic.recording, true);
    await room.byId("mic-mute").dispatch("click");
    await wait(200);
    assert.equal(room.window.roomMic.recording, false);
    assert.equal(room.track.stopped, true);
    assert.equal(room.requests.some(item => item.options.method === "POST"), false);
  } finally { room.stop(); }
});

test("izin verilmezse ikon kapalıya döner ve yeniden denenmez", async () => {
  const room = harness();
  try {
    room.state.deny = Object.assign(new Error("no"), { name: "NotAllowedError" });
    room.byId("mic-always-on").checked = true;
    room.window.roomMic.setRoom("A/onur/alley", true, "A/onur");
    await room.byId("mic-start").dispatch("click");
    await wait(200);
    assert.equal(room.state.opened, 1);
    assert.equal(room.window.roomMic.diag.keepListening, false);
    assert.equal(room.byId("mic-start").hidden, false);
    assert.match(room.byId("mic-status").textContent, /izni verilmedi/);
  } finally { room.stop(); }
});

function answering(room, ...answers) {
  const original = room.sandbox.fetch;
  room.sandbox.fetch = (path, options = {}) => {
    if (options.method !== "POST") return original(path, options);
    room.requests.push({ path, options });
    return Promise.resolve({ ok: true, status: 200, json: async () => answers.shift() });
  };
}

test("emin olunmayan söz oyuna gitmez, sorulur; seçilen gider", async () => {
  const room = await openMic();
  try {
    answering(room, { text: "A Venom'u kesme.", sure: false, options: ["Efendim mi?"] });
    speak(room);
    await settle();
    assert.deepEqual(room.finals, []);
    assert.equal(room.byId("mic-ask").hidden, false);
    const buttons = room.byId("mic-ask-choices").children;
    assert.deepEqual(buttons.map(button => button.textContent),
      ["“A Venom'u kesme.”", "“Efendim mi?”", "Düzelt", "Boş ver"]);
    buttons[1].dispatch("click");
    assert.deepEqual(room.finals, ["Efendim mi?"]);
    assert.equal(room.byId("mic-ask").hidden, true);
    assert.equal(room.window.roomMic.recording, true, "mikrofon dinlemeyi sürdürür");
  } finally { room.stop(); }
});

test("soru açıkken evet onaylar, hayır siler, yeni cümle eskisinin yerine geçer", async () => {
  for (const [reply, finals] of [
    ["Evet.", ["Kapıya gidiyorum"]], ["Hayır.", []], ["Kapıyı açıyorum.", ["Kapıyı açıyorum."]],
  ]) {
    const room = await openMic();
    try {
      answering(room, { text: "Kapıya gidiyorum", sure: false }, { text: reply });
      speak(room);
      await settle();
      speak(room);
      await settle();
      assert.deepEqual(room.finals, finals, reply);
      assert.equal(room.byId("mic-ask").hidden, true);
    } finally { room.stop(); }
  }
});

test("sekme arkadayken soru görünmez; söz gider", async () => {
  const room = await openMic();
  try {
    answering(room, { text: "Kapıya gidiyorum", sure: false });
    room.sandbox.document.hidden = true;
    speak(room);
    await settle();
    assert.deepEqual(room.finals, ["Kapıya gidiyorum"]);
  } finally { room.stop(); }
});

test("tarayıcının canlı yazısı sunucuya ikinci kulak olarak gider", async () => {
  const room = await openMic();
  try {
    answering(room, { text: "Efendim mi?" });
    await settle();
    room.setLevel(0.05);
    room.workers.at(-1).tick(10);
    room.engines[0].onresult({ results: [Object.assign([{ transcript: "efendim mi" }], { isFinal: false })] });
    room.setLevel(0);
    room.advance(900);
    room.workers.at(-1).tick();
    await settle();
    assert.equal(room.requests.at(-1).options.headers["X-Vaelthar-Heard"], encodeURIComponent("efendim mi"));
  } finally { room.stop(); }
});
