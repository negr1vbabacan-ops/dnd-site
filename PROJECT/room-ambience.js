/* Ortam sesi: yağmur, rüzgâr, ateş, deniz ve taş altında damla. Ses dosyası yoktur, hepsi tarayıcıda üretilir;
   bu yüzden lisans kaydı gerektirmez. Müzik yoktur. Tarayıcı izin vermediği için ilk tıklamada ya da tuşta başlar.
   Oyuncu ya da DM konuşurken kısılır, susmaz; sekme ya da pencere değişince de sürer. Yer bilgisi sahneden okunur, oyuna karışmaz. */
(function () {
  // Her yerin ses karışımı: katman -> ağırlık (0-1).
  const PLACES = {
    lobby: { fire: .8 },
    rain: { rain: .8, wind: .15 },
    storm: { rain: .5, wind: .7 },
    hearth: { fire: .75 },
    snow: { wind: .8 },
    harbour: { sea: .7, wind: .2 },
    blaze: { fire: 1, sea: .3 },
    forest: { wind: .28, drip: .35 },
    cavern: { drip: .8, wind: .1 },
    ash: { wind: .6 },
    open: { wind: .35 },
    still: { wind: .1 },
  };
  const AIR = { rain: "rain", wind: "storm", ember: "hearth", dust: "still" };
  const ART = [
    [/bulusma-buz-(?:avlu|kalabalik)/, "hearth"], [/bulusma-buz/, "snow"], [/bulusma-gecit/, "rain"],
    [/bulusma-rihtim/, "harbour"], [/bulusma-kok/, "forest"],
    [/yangin-liman|marhaal$/, "blaze"], [/kiyi|liman/, "harbour"], [/kis-orman|dis-kar\b|hrafnvik$/, "snow"],
    [/magara|dehliz|mahzen/, "cavern"], [/dis-han/, "hearth"], [/lethariel/, "forest"], [/hollowspire/, "ash"],
    [/alley$|korvath/, "rain"], [/dis-/, "open"],
  ];
  const DUCK = { floor: .3, voice: .4, thinking: .6, free: 1 };

  /* Ortam sesinin seviyesi. DM düşünürken mikrofon odadaki sesi söz sanabilir; bekleyiş yine de sessiz kalmaz. */
  function levelOf({ floor, voice, thinking }) {
    if (voice) return DUCK.voice;
    if (thinking) return DUCK.thinking;
    return floor ? DUCK.floor : DUCK.free;
  }

  /* Sahnenin ses yeri. Yolun dışındaysan içerinin havası değil, gittiğin yerin sesi gelir. */
  function placeOf(scene, art, lobby) {
    if (lobby) return "lobby";
    if (!scene) return "";
    const vision = scene.vision;
    if (vision && !vision.off) return AIR[vision.air] || "still";
    if (vision && !vision.framed) return "open";
    const name = String(vision ? vision.art : art || "").replace(/\.(jpg|webp)$/, "");
    return ART.find(([pattern]) => pattern.test(name))?.[1] || "still";
  }

  window.roomAmbienceMath = { placeOf, PLACES, DUCK, levelOf };
  if (typeof document === "undefined") return;

  const Sound = window.AudioContext;
  const sliders = [...document.querySelectorAll("[data-ambience]")];
  let volume = 35;
  try { volume = Math.min(100, Math.max(0, Number(localStorage.getItem("vaelthar:ambience") ?? 35))) || 0; } catch { /* Private mode. */ }
  let audio = null, master = null, room = null, noise = null, layers = {}, place = "", timer = 0;

  /* Altı saniyelik gürültü; sonu başına karıştırıldığı için dönerken tıkırtı duyulmaz. */
  function grain(context, brown) {
    const rate = context.sampleRate, size = rate * 6, seam = rate / 2;
    const raw = new Float32Array(size + seam);
    let drift = 0;
    for (let i = 0; i < raw.length; i++) {
      const white = Math.random() * 2 - 1;
      drift = (drift + .02 * white) / 1.02;
      raw[i] = brown ? drift * 3.5 : white;
    }
    const buffer = context.createBuffer(1, size, rate), data = buffer.getChannelData(0);
    for (let i = 0; i < size; i++) {
      const mix = i < seam ? i / seam : 1;
      data[i] = raw[i] * Math.sqrt(mix) + (mix < 1 ? raw[size + i] * Math.sqrt(1 - mix) : 0);
    }
    return buffer;
  }

  function hiss(kind, filters, out, gain = 1) {
    const source = audio.createBufferSource();
    source.buffer = noise[kind];
    source.loop = true;
    let node = source;
    const made = filters.map(([type, frequency, q]) => {
      const filter = audio.createBiquadFilter();
      filter.type = type;
      filter.frequency.value = frequency;
      if (q) filter.Q.value = q;
      node.connect(filter);
      node = filter;
      return filter;
    });
    const level = audio.createGain();
    level.gain.value = gain;
    node.connect(level).connect(out);
    source.start(0, Math.random() * 5);
    return { made, level };
  }

  function swing(target, seconds, depth) {
    const wave = audio.createOscillator(), amount = audio.createGain();
    wave.frequency.value = 1 / seconds;
    amount.gain.value = depth;
    wave.connect(amount).connect(target);
    wave.start();
  }

  const BUILD = {
    rain(out) {
      hiss("white", [["highpass", 700], ["lowpass", 6200]], out, .16);
      hiss("brown", [["lowpass", 420]], out, .5);
    },
    wind(out) {
      const low = hiss("brown", [["bandpass", 260, .7]], out, 1.5), high = hiss("white", [["bandpass", 620, 5]], out, .1);
      swing(low.made[0].frequency, 13, 110);
      swing(low.level.gain, 9, .6);
      swing(high.made[0].frequency, 17, 210);
      swing(high.level.gain, 7, .07);
    },
    fire(out) {
      const low = hiss("brown", [["lowpass", 190]], out, .9);
      swing(low.level.gain, 3.7, .22);
      hiss("white", [["bandpass", 1900, .6]], out, .012);
    },
    sea(out) {
      const wave = hiss("brown", [["lowpass", 640]], out, .9), foam = hiss("white", [["bandpass", 2400, .5]], out, .035);
      swing(wave.level.gain, 9.5, .55);
      swing(foam.level.gain, 9.5, .03);
    },
    drip(out) { hiss("brown", [["lowpass", 130]], out, .2); },
  };

  /* Ateşin çıtırtısı: kısacık, süzülmüş gürültü. */
  function crackle(out, later = 0) {
    const at = audio.currentTime + later + Math.random() * .1, source = audio.createBufferSource(), filter = audio.createBiquadFilter(), level = audio.createGain();
    const loud = .05 + Math.random() ** 3 * .32;
    source.buffer = noise.white;
    filter.type = "bandpass";
    filter.frequency.value = 900 + Math.random() * 3600;
    filter.Q.value = 1.4;
    level.gain.setValueAtTime(0, at);
    level.gain.linearRampToValueAtTime(loud, at + .002);
    level.gain.exponentialRampToValueAtTime(.0005, at + .02 + Math.random() * .05);
    source.connect(filter).connect(level).connect(out);
    source.start(at, Math.random() * 5, .1);
  }

  /* Taş altında damla: tiz başlayıp düşen kısa ses ve yankısı. */
  function drop(out, later = 0) {
    const pitch = 900 + Math.random() * 900;
    for (const [delay, loud] of [[0, .11], [.19, .035], [.37, .014]]) {
      const at = audio.currentTime + later + delay, tone = audio.createOscillator(), level = audio.createGain();
      tone.frequency.setValueAtTime(pitch * 1.5, at);
      tone.frequency.exponentialRampToValueAtTime(pitch, at + .03);
      level.gain.setValueAtTime(0, at);
      level.gain.linearRampToValueAtTime(loud, at + .004);
      level.gain.exponentialRampToValueAtTime(.0004, at + .13);
      tone.connect(level).connect(out);
      tone.start(at);
      tone.stop(at + .15);
    }
  }

  const weight = name => PLACES[place]?.[name] || 0;
  function spark() {
    timer = setTimeout(spark, 90 + Math.random() * 260);
    if (audio.state !== "running") return;
    // Arka sekmede zamanlayıcı saniyede bire iner; çıtırtı ve damla o saniyeye yayılır.
    for (let i = document.hidden ? 5 : 1; i > 0; i--) {
      const later = document.hidden ? Math.random() : 0;
      if (layers.fire && weight("fire") && Math.random() < .55) crackle(layers.fire, later);
      if (layers.drip && weight("drip") && Math.random() < .09) drop(layers.drip, later);
    }
  }

  function mix(seconds = 2.5) {
    if (!audio) return;
    const now = audio.currentTime;
    for (const [name, build] of Object.entries(BUILD)) {
      if (!layers[name] && weight(name)) {
        layers[name] = audio.createGain();
        layers[name].gain.value = 0;
        layers[name].connect(room);
        build(layers[name]);
      }
      layers[name]?.gain.setTargetAtTime(weight(name), now, seconds / 3);
    }
  }
  let thinking = false;
  function duck() {
    if (!audio) return;
    const floor = window.roomMic?.speaking, voice = !floor && window.roomVoice?.playing;
    const level = levelOf({ floor, voice, thinking });
    room.gain.setTargetAtTime(level, audio.currentTime, level < 1 ? .06 : .6);
  }
  function loudness() {
    master?.gain.setTargetAtTime((volume / 100) ** 2 * .9, audio.currentTime, .1);
    for (const slider of sliders) slider.value = volume;
  }

  function start() {
    if (!Sound || !volume || !place) return;
    if (!audio) {
      audio = new Sound();
      master = audio.createGain();
      master.gain.value = 0;
      room = audio.createGain();
      const guard = audio.createDynamicsCompressor();
      room.connect(guard).connect(master).connect(audio.destination);
      noise = { white: grain(audio, false), brown: grain(audio, true) };
      spark();
    }
    if (audio.state === "suspended") audio.resume().catch(() => { /* Sonraki tıklamada yeniden denenir. */ });
    loudness();
    mix();
    duck();
  }

  for (const slider of sliders) slider.addEventListener("input", () => {
    volume = Number(slider.value);
    try { localStorage.setItem("vaelthar:ambience", String(volume)); } catch { /* Private mode. */ }
    if (volume) start();
    else audio?.suspend();
    if (audio) loudness();
  });
  for (const name of ["pointerdown", "keydown"]) addEventListener(name, start, { passive: true });
  addEventListener("room-mic-change", duck);
  for (const name of ["playing", "pause", "ended", "emptied"]) document.getElementById("narration-player")?.addEventListener(name, duck);
  document.addEventListener("visibilitychange", () => {
    // Sekme değişince susmaz. Tarayıcı kendisi durdurduysa dönünce yeniden başlar.
    if (audio && !document.hidden && volume && place) audio.resume();
  });
  addEventListener("pagehide", () => clearTimeout(timer));
  loudness();

  window.roomAmbience = {
    thinking(on) {
      thinking = on;
      duck();
    },
    render(scene, art, lobby) {
      const next = placeOf(scene, art, lobby);
      if (next === place) return;
      place = next;
      mix(4);
      if (!place) audio?.suspend();
    },
    /* Karakterin kısa ezgisi: yumuşak dört nota. Mikrofon söz almışken çalmaz, ortam sesi kapalıysa susar. */
    motif(notes) {
      if (!audio || audio.state !== "running" || !volume || window.roomMic?.speaking) return;
      notes.forEach((pitch, index) => {
        const at = audio.currentTime + .05 + index * .26, long = index === notes.length - 1 ? 2.2 : .9;
        for (const [ratio, loud] of [[1, .11], [2, .03], [3, .009]]) {
          const tone = audio.createOscillator(), level = audio.createGain();
          tone.frequency.value = pitch * ratio;
          level.gain.setValueAtTime(0, at);
          level.gain.linearRampToValueAtTime(loud, at + .012);
          level.gain.exponentialRampToValueAtTime(.0003, at + long / ratio);
          tone.connect(level).connect(room);
          tone.start(at);
          tone.stop(at + long);
        }
      });
    },
    state: () => ({ place, volume, running: audio?.state === "running", layers: Object.keys(layers) }),
  };
})();
