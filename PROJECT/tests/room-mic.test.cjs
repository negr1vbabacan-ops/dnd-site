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
  const state = { level, offset: 0, opened: 0, deny: null };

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
        getFloatTimeDomainData(buffer) { buffer.fill(state.level); },
      };
    }
    createMediaStreamSource() { return { connect() {} }; }
    close() { this.state = "closed"; }
  }

  class SpeechStub {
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
    window, sandbox, state, track, byId, requests, finals, workers, elements,
    documentListeners, windowListeners, timers,
    setLevel(value) { state.level = value; },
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

test("DM konuşurken sesli konuşma 1-2 dilimde sesi keser ve süreyi raporlar", async () => {
  const room = harness();
  try {
    let cuts = 0;
    room.window.roomVoice = { playing: true, interrupt() { cuts += 1; } };
    room.window.roomMic.setRoom("A/onur/alley", true, "A/onur");
    await room.byId("mic-start").dispatch("click");
    room.setLevel(0.002);
    room.workers[0].tick();              // hoparlör sızıntısı tabanı
    room.setLevel(0.015);
    room.workers[0].tick();              // sınırda: tek dilim yetmez
    assert.equal(cuts, 0);
    room.workers[0].tick();              // ikinci dilim
    assert.equal(cuts, 1);
    const report = room.window.__bargeIn.at(-1);
    assert.ok(report.cutMs >= 0 && report.totalMs >= 0);
    assert.match(room.byId("mic-status").textContent, /Araya girdin/);
  } finally {
    room.stop();
  }
});

test("DM konuşurken belirgin yüksek ses tek dilimde keser", async () => {
  const room = harness();
  try {
    let cuts = 0;
    room.window.roomVoice = { playing: true, interrupt() { cuts += 1; } };
    room.window.roomMic.setRoom("A/onur/alley", true, "A/onur");
    await room.byId("mic-start").dispatch("click");
    room.setLevel(0.002);
    room.workers[0].tick();
    room.setLevel(0.2);
    room.workers[0].tick();
    assert.equal(cuts, 1);
  } finally {
    room.stop();
  }
});

test("DM konuşurken normal (kısık) konuşma da keser ve teşhis seviyeyi gösterir", async () => {
  const room = harness();
  try {
    let cuts = 0;
    room.window.roomVoice = { playing: true, interrupt() { cuts += 1; } };
    room.window.roomMic.setRoom("A/onur/alley", true, "A/onur");
    await room.byId("mic-start").dispatch("click");
    room.setLevel(0.004);
    room.workers[0].tick();
    room.setLevel(0.02);
    room.workers[0].tick();
    assert.equal(cuts, 1, "0.02 seviyesi 0.004 sızıntı tabanının üstünde tek dilimde keser");
    const diag = room.window.roomMic.diag;
    assert.equal(diag.capturing, true);
    assert.equal(diag.heard, true);
    assert.equal(diag.rms, 0.02);
    assert.ok(diag.threshold <= 0.025 && diag.threshold >= 0.009);
  } finally {
    room.stop();
  }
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
    assert.notEqual(room.window.roomMic.diag.keepListening, false);
  } finally {
    room.stop();
  }
});

test("a cough shorter than 160 ms voiced is never uploaded", async () => {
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
    assert.match(room.byId("mic-status").textContent, /Çok kısa/);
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

test("DM sesi ilk yüksek dilimde kısılır, onaylanmayan ses geri açılır", async () => {
  const room = harness();
  try {
    const ducks = [];
    room.window.roomVoice = { playing: true, interrupt() {}, duck(on) { ducks.push(on); } };
    room.window.roomMic.setRoom("A/onur/alley", true, "A/onur");
    await room.byId("mic-start").dispatch("click");
    room.setLevel(0.002);
    room.workers[0].tick();
    room.setLevel(0.015);                // sınırda tek dilim: kısılır, kesilmez
    room.workers[0].tick();
    room.setLevel(0.002);
    room.workers[0].tick();              // ses gitti: geri açılır
    assert.deepEqual(ducks, [true, false]);
  } finally {
    room.stop();
  }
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
    room.workers.at(-1).tick(3);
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
