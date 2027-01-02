(() => {
  const find = id => document.getElementById(id);
  const dialogue = find("scene-dialogue");
  const linesElement = find("dialogue-lines");
  const playButton = find("dialogue-play");
  const stopButton = find("dialogue-stop");
  const status = find("dialogue-status");
  let scope = null;
  let lines = [];
  let audio = null;
  let generation = 0;
  let online = false;
  let effectsContext = null;
  let effect = null;
  const narrationEnabled = find("narration-enabled");
  const narrationStop = find("narration-stop");
  const narrationReplay = find("narration-replay");
  const narrationPlayer = find("narration-player");
  const narrationStatus = find("narration-status");
  let latestNarration = null;
  let cursor = null;
  let narrating = null;
  let playingPart = 0;
  let floor = null;
  let floorRequest = null;
  let interruptedThrough = 0;
  let activeFloorPath = null;
  let partTimer = null;
  let deferredWatch = false;
  let nextUp = null;         // çalan cümle bitince söylenecek yeni cevap
  let queued = [];           // çalan satır bitince sırayla okunacak devamı (cevabın ardından gelen gelişme)
  let paused = false;        // DM sesi duraklatıldı: parça bellekte, konum korunur
  let pendingPlay = null;    // duraklatma, parça henüz başlamadan geldiyse sürdürünce başlar
  let unlocked = false;
  let wsActive = false;
  const prefetched = new Map();
  const arrived = new Set();  // önden istenip inmiş parçalar
  let prefetchController = null;
  let settle = null;         // tell() bekleyenine haber: true = sonuna kadar söylendi
  const SILENT_WAV = "data:audio/wav;base64,UklGRigAAABXQVZFZm10IBIAAAABAAEARKwAAIhYAQACABAAAABkYXRhAgAAAAEA";

  function clearPrefetched() {
    prefetchController?.abort();
    prefetchController = null;
    for (const pending of prefetched.values()) {
      Promise.resolve(pending).then(url => {
        if (url && typeof URL?.revokeObjectURL === "function") URL.revokeObjectURL(url);
      }).catch(() => {});
    }
    prefetched.clear();
    arrived.clear();
  }

  /* Ses daha üretilirken çalmaya başlar (sunucu FLAC akıtır). Yalnız denenen tarayıcılarda; ötekiler sesin
     bütününü bekler. */
  const PLAYS_LIVE = /(?:Chrome|Firefox)\//.test(globalThis.navigator?.userAgent || "") && Boolean(narrationPlayer?.canPlayType?.("audio/flac"));
  const live = url => PLAYS_LIVE ? url + (url.includes("?") ? "&" : "?") + "live=1" : url;

  function prefetchUrl(url) {
    if (prefetched.has(url) || typeof fetch !== "function") return;
    prefetchController ??= new AbortController();
    const task = fetch(url, { signal: prefetchController.signal }).then(async response => {
      if (!response?.ok || typeof response.blob !== "function" || typeof URL?.createObjectURL !== "function") return null;
      return URL.createObjectURL(await response.blob());
    }).catch(() => null);
    task.then(() => { if (prefetched.get(url) === task) arrived.add(url); });
    prefetched.set(url, task);
  }

  function unlock() {
    if (unlocked || audio || !narrationEnabled.checked || typeof narrationPlayer?.play !== "function") return;
    try {
      narrationPlayer.src = SILENT_WAV;
      const attempt = narrationPlayer.play();
      if (attempt && typeof attempt.then === "function") {
        attempt.then(() => {
          if (!audio) {
            narrationPlayer.pause();
            narrationPlayer.removeAttribute("src");
          }
          unlocked = true;
        }).catch(() => {});
      }
    } catch { /* Browser autoplay unlock will retry on next gesture. */ }
  }

  function silenceEffect() {
    if (effect) {
      effect.stop();
      effect = null;
    }
  }

  find("effects-enabled").addEventListener("change", async event => {
    if (!event.target.checked) {
      silenceEffect();
      return;
    }
    if (!window.AudioContext) {
      event.target.checked = false;
      return;
    }
    effectsContext ??= new AudioContext();
    await effectsContext.resume().catch(() => { event.target.checked = false; });
  });

  function playEffect(cue) {
    if (!online || !find("effects-enabled").checked || effectsContext?.state !== "running"
        || speaking() || audio || document.hidden || !["impact", "miss"].includes(cue)) return;
    silenceEffect();
    const tone = effectsContext.createOscillator();
    const gain = effectsContext.createGain();
    const now = effectsContext.currentTime;
    tone.type = "sine";
    tone.frequency.setValueAtTime(cue === "impact" ? 142 : 220, now);
    tone.frequency.exponentialRampToValueAtTime(cue === "impact" ? 58 : 120, now + 0.11);
    gain.gain.setValueAtTime(0.001, now);
    gain.gain.linearRampToValueAtTime(0.045, now + 0.015);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.14);
    tone.connect(gain);
    gain.connect(effectsContext.destination);
    tone.onended = () => {
      tone.disconnect();
      gain.disconnect();
      if (effect === tone) effect = null;
    };
    effect = tone;
    tone.start(now);
    tone.stop(now + 0.15);
  }

  function render() {
    dialogue.hidden = lines.length === 0;
    playButton.disabled = !online || Boolean(audio);
    stopButton.disabled = !audio;
    narrationReplay.hidden = !latestNarration;
    narrationReplay.disabled = !online;
  }

  /* Oyuncu konuşurken DM susmaz, yalnız kısılır; sözü bitince ses yumuşakça geri gelir. Susturan
     yalnız düğmeler ve "DM dur" sözüdür. */
  const DUCKED = 0.25;
  const speaking = () => Boolean(roomMic.speaking);
  let volume = 1;
  let volumeTimer = null;
  function setVolume(next) {
    volume = next;
    if (audio) { try { audio.volume = volume; } catch { /* Salt okunur ses öğesi. */ } }
  }
  function slide(target, step, then) {
    clearTimeout(volumeTimer);
    const next = target > volume ? Math.min(target, volume + step) : Math.max(target, volume - step);
    setVolume(next);
    if (next !== target) volumeTimer = setTimeout(() => slide(target, step, then), 40);
    else then?.();
  }

  /* DM'in yeni cevabı sen konuşurken hazır olursa sözünün bitmesini kısa süre bekler. */
  const PATIENCE_MS = 4000;
  async function yieldToSpeaker(run) {
    const until = Date.now() + PATIENCE_MS;
    while (generation === run && speaking() && Date.now() < until) await new Promise(resolve => setTimeout(resolve, 80));
  }

  /* Hoparlörden mikrofona dönen DM sesini tanımak için son söylenen metin. */
  let spokenText = "";
  let quietSince = 0;
  const wordsOf = text => String(text || "").toLocaleLowerCase("tr").replace(/[^\p{L}\p{N}\s]/gu, " ").split(/\s+/).filter(Boolean);
  function echoes(text) {
    const said = wordsOf(text), told = wordsOf(spokenText);
    if (said.length < 3 || !told.length) return false;
    // Aynı sırada geçen sözcük sayısı (en uzun ortak dizi).
    let row = new Array(told.length + 1).fill(0);
    for (const word of said) {
      const next = [0];
      for (let i = 0; i < told.length; i++) next.push(word === told[i] ? row[i] + 1 : Math.max(row[i + 1], next[i]));
      row = next;
    }
    return row[told.length] / said.length >= (said.length < 5 ? 1 : 0.75);
  }

  /* "Hı hı", "dinliyorum": uzun sözün içindeki duraksamada, alçak sesle. Sesler sunucuda bir kez üretilip
     saklanır; o an hazır değilse hiç çalmaz, geç kalmış onay söz keser. */
  const nods = [];
  let nodTurn = 0;
  let nodPlayer = null;
  const NODS = 3;
  async function nod() {
    if (!online || !narrationEnabled.checked || audio || nodPlayer) return;
    const index = nodTurn++ % NODS;
    if (nods[index]) {
      const clip = nodPlayer = new Audio(nods[index]);
      const done = () => { if (nodPlayer === clip) nodPlayer = null; };
      clip.volume = 0.4;
      clip.onended = clip.onerror = done;
      clip.play().catch(done);
      return;
    }
    try {
      const response = await fetch("/api/voice/nod/" + index);
      if (response.status === 200) nods[index] = URL.createObjectURL(await response.blob());
    } catch { /* Bir sonraki sefere. */ }
  }

  function stop(message = "", finished = false) {
    generation += 1;
    clearWatch();
    floorRequest?.abort();
    floorRequest = null;
    activeFloorPath = null;
    clearPrefetched();
    nextUp = null;
    queued = [];
    clearTimeout(volumeTimer);
    if (narrating !== null) quietSince = Date.now();
    if (audio) {
      // Önce ses seviyesi sıfır: pause() donanım tamponu yüzünden bir iki dilim geç
      // susabilir, volume=0 ise anında etkilidir. Sonraki parça seviyeyi geri alır.
      try { audio.volume = 0; } catch { /* Salt okunur ses öğesi. */ }
      audio.pause();
      if (narrating) {
        audio.onwaiting = audio.onplaying = audio.onended = audio.onerror = null;
        audio.removeAttribute("src");
        audio.load();
      }
      audio = null;
    }
    const told = settle;
    settle = null;
    if (narrating) narrationStatus.textContent = message;
    narrationStop.hidden = true;
    narrating = null;
    paused = false;
    pendingPlay = null;
    syncToggle();
    status.textContent = message;
    render();
    told?.(finished);
  }

  // Tek düğme: çalarken duraklatır, duraklatılmışken kaldığı yerden sürdürür (parça konumu korunur).
  function syncToggle() {
    const label = paused ? "DM sesini sürdür" : "DM’i duraklat";
    narrationStop.setAttribute?.("aria-label", label);
    narrationStop.setAttribute?.("data-tip", label);
    narrationStop.setAttribute?.("data-state", paused ? "paused" : "playing");
    narrationStop.setAttribute?.("aria-pressed", String(paused));
    const hidden = narrationStop.querySelector?.(".sr-only");
    if (hidden) hidden.textContent = label;
  }

  function clearWatch() {
    clearTimeout(partTimer);
    deferredWatch = false;
  }

  function armWatch(run) {
    if (generation !== run) return;
    clearWatch();
    partTimer = setTimeout(() => {
      if (generation !== run || paused) return;
      // Tarayıcı hazır sesi sekme görünene kadar bekletebilir. Bekleyen play()
      // çağrısını koru; ağda takılan veya henüz yüklenmemiş ses yine zaman aşımına uğrar.
      if (document.hidden && activeFloorPath === TABLE && audio?.readyState >= 3 && !audio.ended && !audio.error) {
        deferredWatch = true;
        return;
      }
      stop("Ses zaman aşımına uğradı. Son DM yanıtını yeniden dinle.");
    }, 30000);
  }

  function pauseNarration() {
    if (narrating === null || !audio || paused) return;
    paused = true;
    clearWatch();
    clearTimeout(volumeTimer);  // yeni cevaba geçiş de durur; sürdürünce doğrudan o çalar
    try { audio.pause(); } catch { /* Duraklatılamadı. */ }
    narrationStatus.textContent = "DM duraklatıldı. Sürdürmek için oynat düğmesine bas.";
    syncToggle();
    render();
  }

  function resumeNarration() {
    if (!paused || narrating === null || !audio) return;
    if (nextUp) return playNarration(nextUp);
    const run = generation;
    paused = false;
    narrationStatus.textContent = "DM konuşuyor.";
    syncToggle();
    armWatch(run);
    const start = pendingPlay ?? (() => audio.play());
    pendingPlay = null;
    Promise.resolve().then(start).catch(error => {
      if (generation !== run) return;
      stop(error?.name === "NotAllowedError"
        ? "Tarayıcı sesi bekletti. Son DM yanıtını dinle düğmesine bas."
        : "Ses açılamadı. Son DM yanıtını yeniden dinlemeyi dene.");
    });
    render();
  }

  function toggleNarration() { if (paused) resumeNarration(); else pauseNarration(); }

  async function waitForFloor(path, run, after) {
    const listener = new AbortController();
    floorRequest = listener;
    let failures = 0;
    while (run === generation && !listener.signal.aborted) {
      try {
        const response = await fetch(path + "/voice-floor?after=" + encodeURIComponent(after || ""), {
          signal: listener.signal,
        });
        if (listener.signal.aborted || run !== generation) return;
        if (!response.ok) throw new Error("floor_http_" + response.status);
        failures = 0;
        const { floor: current } = await response.json();
        if (listener.signal.aborted || run !== generation) return;
        if ((current?.token ?? null) !== after) {
          after = floor = current?.token ?? null;
          interruptedThrough = Math.max(interruptedThrough, current?.after ?? 0);
          if (current?.after >= narrating) {
            stop("DM sustu.");
            return;
          }
        }
      } catch {
        if (run !== generation || listener.signal.aborted || ++failures >= 5) return;
        await new Promise(resolve => setTimeout(resolve, Math.min(250 * (2 ** (failures - 1)), 2000)));
      }
    }
  }

  const partUrl = (message, index) => message.parts > 1 ? message.url + "?part=" + index : message.url;

  async function playPart(message, partIndex, run) {
    if (generation !== run || !message || !online) return;
    const parts = message.parts > 1 ? message.parts : 1;
    const clip = narrationPlayer;
    playingPart = partIndex;
    audio = clip;
    setVolume(speaking() ? DUCKED : 1);
    narrationStatus.textContent = partIndex === 0 ? "DM sesi hazırlanıyor…" : "DM konuşuyor.";
    // A prefetch or a media load can hang without firing error or ended.
    const watch = () => { if (!paused) armWatch(run); };
    watch();
    clip.onwaiting = watch;
    clip.onplaying = () => {
      if (generation !== run) return;
      started = true;
      clearWatch();
      narrationStatus.textContent = "DM konuşuyor.";
    };
    clip.onended = () => {
      if (generation !== run) return;
      if (nextUp) {
        playNarration(nextUp);
      } else if (partIndex + 1 < parts) {
        playPart(message, partIndex + 1, run);
      } else if (queued.length) {
        playNarration({ ...queued[0], rest: queued.slice(1) });
      } else {
        stop("", true);
      }
    };
    let started = false, whole = false;
    const unavailable = error => {
      if (generation !== run) return;
      if (PLAYS_LIVE && !started && !whole && clip.src?.includes("live=1") && error?.name !== "NotAllowedError") {
        // Canlı ses açılmadı: aynı parça bir kez de bütün hâlde istenir.
        whole = true;
        clip.src = clipUrl;
        if (paused) pendingPlay = () => clip.play();
        else clip.play().catch(unavailable);
        return;
      }
      stop(error?.name === "NotAllowedError"
        ? "Tarayıcı otomatik sesi bekletti. Son DM yanıtını dinle düğmesine bas."
        : "Ses açılamadı. Son DM yanıtını yeniden dinlemeyi dene.");
    };
    // Adres değişince eski adresin geciken hatası (clip.error boş) sayılmaz.
    clip.onerror = error => { if (clip.error !== null) unavailable(error); };
    const clipUrl = partUrl(message, partIndex);
    // İki parça ileriyi birden hazırla: TTS gecikmesi (1-3 sn) bir parçanın süresini aşarsa
    // cümleler arasında sessizlik kalır. Toplam istek sayısı değişmez, yalnız daha erken gider.
    for (const ahead of [1, 2]) if (partIndex + ahead < parts) prefetchUrl(partUrl(message, partIndex + ahead));
    let resolvedUrl = live(clipUrl);
    // Önden istenen parça daha inmediyse beklenmez: aynı ses, üretildiği yerden canlı dinlenir.
    if (prefetched.has(clipUrl) && (!PLAYS_LIVE || arrived.has(clipUrl))) {
      const cached = await prefetched.get(clipUrl);
      if (generation !== run || !online) return;
      if (cached) resolvedUrl = cached;
    }
    if (partIndex === 0 && speaking()) {
      await yieldToSpeaker(run);
      if (generation !== run || !online) return;
    }
    try {
      clip.src = resolvedUrl;
      if (paused) {
        // Parça yüklenirken duraklatıldı: sürdürülünce baştan başlar.
        pendingPlay = () => clip.play();
        return;
      }
      await clip.play();
    } catch (error) {
      if (whole) return;  // canlı ses bırakıldı, bütün hâli açılıyor
      // Yüklenirken duraklatmak play() vaadini AbortError ile bozar: bu hata değil, sürdürülünce başlar.
      if (generation === run && paused && error?.name === "AbortError") {
        pendingPlay = () => clip.play();
        return;
      }
      unavailable(error);
    }
  }

  // Masa sahnesinin sesi sekme ya da pencere değişince de sürer; özel sahneninki arkada çalmaz.
  const TABLE = "/api/scenes/alley";
  const unseen = path => document.hidden && path !== TABLE;
  const FINISH_SECONDS = 5;

  /* DM konuşurken yeni cevap geldi: sözün ortasında kopmaz. Cümlenin sonu yakınsa önce o biter,
     uzaksa ses kısılarak yeni cevaba geçer. */
  function handOver(message) {
    const left = audio && !paused ? audio.duration - audio.currentTime : NaN;
    if (narrating === null || !(left > 0) || typeof audio.currentTime !== "number" || !audio.currentTime) return playNarration(message);
    nextUp = message;
    if (left > FINISH_SECONDS) {
      const run = generation;
      slide(0, 0.12, () => { if (generation === run && nextUp) playNarration(nextUp); });
    }
  }

  function playNarration(message) {
    if (!message || !online || unseen(message.url.slice(0, message.url.lastIndexOf("/narration/")))) return;
    const { id, url } = message;
    stop();
    queued = message.rest || [];
    silenceEffect();
    const run = generation;
    narrating = id;
    spokenText = message.text || "";
    // A selected turn is consumed for autoplay. Explicit replay is still allowed.
    interruptedThrough = Math.max(interruptedThrough, id);
    activeFloorPath = url.slice(0, url.lastIndexOf("/narration/"));
    narrationStop.hidden = false;
    syncToggle();
    playPart(message, 0, run);
    if (!wsActive) waitForFloor(activeFloorPath, run, floor);
    render();
  }

  function present(nextLines) {
    stop();
    lines = nextLines;
    linesElement.replaceChildren(...lines.map(line => {
      const item = document.createElement("li");
      const speaker = document.createElement("strong");
      speaker.textContent = line.speaker;
      item.append(speaker, " · " + line.text);
      return item;
    }));
    render();
  }

  function playLine(index, run) {
    if (run !== generation) return;
    silenceEffect();
    if (index >= lines.length) {
      stop("Diyalog bitti.");
      return;
    }
    const line = lines[index];
    const clip = new Audio(line.audio_url);
    audio = clip;
    status.textContent = "Konuşuyor · " + line.speaker;
    render();
    clip.onended = () => playLine(index + 1, run);
    const onError = () => {
      if (run === generation) stop("Ses açılamadı. Diyaloğu yazıdan okuyabilirsin.");
    };
    clip.onerror = onError;
    clip.play().catch(onError);
  }

  playButton.addEventListener("click", () => {
    if (!playButton.disabled) playLine(0, ++generation);
  });
  stopButton.addEventListener("click", () => stop("Ses kesildi."));
  narrationStop.addEventListener("click", toggleNarration);
  // Hoparlör ikonu: DM sesini kapatır/açar (Ses seçenekleri'ndeki kutuyla aynı ayar).
  const narrationMute = find("narration-mute");
  function syncNarrationMute() {
    if (!narrationMute) return;
    const on = narrationEnabled.checked;
    const label = on ? "DM sesini sessize al" : "DM sesini aç";
    narrationMute.setAttribute?.("aria-label", label);
    narrationMute.setAttribute?.("data-tip", label);
    narrationMute.setAttribute?.("data-state", on ? "on" : "off");
    narrationMute.setAttribute?.("aria-pressed", String(!on));
    const hidden = narrationMute.querySelector?.(".sr-only");
    if (hidden) hidden.textContent = label;
  }
  narrationMute?.addEventListener("click", () => {
    narrationEnabled.checked = !narrationEnabled.checked;
    narrationEnabled.dispatchEvent(new Event("change", { bubbles: true }));
  });
  narrationEnabled.addEventListener("change", syncNarrationMute);
  narrationReplay.addEventListener("click", () => { unlock(); playNarration(latestNarration); });
  narrationEnabled.addEventListener("change", () => {
    if (typeof window.CustomEvent === "function") {
      window.dispatchEvent(new window.CustomEvent("room-narration-change", { detail: narrationEnabled.checked }));
    }
    if (!narrationEnabled.checked) {
      if (narrating) stop();
      narrationStatus.textContent = "";
    } else {
      unlock();
      if (latestNarration && latestNarration.id > interruptedThrough && online) {
        playNarration(latestNarration);
      } else {
        narrationStatus.textContent = "DM’in yeni cevapları sesli okunacak.";
      }
    }
  });
  window.addEventListener("pagehide", () => stop());
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && audio && activeFloorPath !== TABLE) stop("Ses kesildi.");
    if (!document.hidden && deferredWatch) armWatch(generation);
  });
  window.addEventListener("room-mic-change", () => {
    const talking = speaking();
    if (talking) silenceEffect();
    if (audio && !nextUp) slide(talking ? DUCKED : 1, talking ? 0.25 : 0.1);
    render();
  });

  /* Son DM satırı ve hemen öncesindekiler: araya oyuncu sözü girmediyse hepsi tek cevabın parçasıdır. */
  function block(messages = []) {
    const end = messages.findLastIndex(message => message.author === "dm") + 1;
    let start = end;
    while (start > 0 && end - start < 3 && messages[start - 1].author === "dm") start -= 1;
    return messages.slice(start, end);
  }

  window.roomVoice = {
    present,
    block,
    playEffect,
    unlock,
    setWsConnected(connected) {
      wsActive = Boolean(connected);
      if (wsActive) {
        floorRequest?.abort();
        floorRequest = null;
      } else if (narrating !== null && !floorRequest && activeFloorPath) {
        waitForFloor(activeFloorPath, generation, floor);
      }
    },
    onFloor(nextFloor) {
      const token = nextFloor?.token ?? null;
      const floorChanged = floor !== token;
      floor = token;
      if (floorChanged) interruptedThrough = Math.max(interruptedThrough, nextFloor?.after ?? 0);
      if (floorChanged && narrating !== null && nextFloor?.after >= narrating) {
        stop("DM sustu.");
      }
    },
    get enabled() { return narrationEnabled.checked; },
    get playing() { return narrating !== null; },
    get part() { return playingPart; },
    readMessages(path, messages, nextFloor, narrationParts = {}) {
      const last = messages.at(-1);
      if (cursor !== null && (last?.id ?? 0) < cursor) return;
      const token = nextFloor?.token ?? null;
      const floorChanged = floor !== token;
      if (floorChanged) interruptedThrough = Math.max(interruptedThrough, nextFloor?.after ?? 0);
      if (floorChanged && narrating !== null && nextFloor?.after >= narrating) stop("DM sustu.");
      floor = token;
      const told = block(messages).map(({ id, text }) => ({ id, text, url: path + "/narration/" + id + ".wav", parts: narrationParts[id] || 1 }));
      latestNarration = told.length ? { ...told[0], rest: told.slice(1) } : null;
      render();
      if (!last) {
        cursor ??= 0;
        return;
      }
      const previous = cursor;
      const isNew = previous !== null && last.id > previous;
      cursor = last.id;
      if (!isNew || !narrationEnabled.checked || !online || unseen(path)) return;
      // Every DM line after the cursor is spoken, in order: the answer first, then what
      // happens next. The player's own line may land in the same poll.
      const [first, ...rest] = told.filter(({ id }) => id > previous && id > interruptedThrough);
      if (!first) return;
      const telling = nextUp?.id ?? narrating;
      if (telling !== null && told.some(({ id }) => id === telling && id < first.id)) {
        // Cevap daha okunuyor: devamı onu kesmez, arkasından gelir.
        if (nextUp) nextUp.rest = [...(nextUp.rest || []), first, ...rest];
        else queued.push(first, ...rest);
        return;
      }
      handOver({ ...first, rest });
    },
    // Sıradan akışın dışında tek bir metni okur (açılış konuşması); söz bitince ya da kesilince haber verir.
    tell(message) {
      if (!narrationEnabled.checked) return Promise.resolve(false);
      playNarration(message);
      if (narrating !== message.id) return Promise.resolve(false);
      return new Promise(resolve => { settle = resolve; });
    },
    replay() { if (narrationEnabled.checked) playNarration(latestNarration); },
    interrupt() { if (audio) stop("Ses kesildi."); },
    echoes,
    nod,
    get changing() { return Boolean(nextUp); },
    get nodding() { return Boolean(nodPlayer); },
    get justSpoke() { return Date.now() - quietSince < 1200; },
    toggle: toggleNarration,
    get paused() { return paused; },
    // Mikrofon testi için: sunucuya gitmeden, DM sesi gibi `playing` sayılan bir test sesi çalar.
    async playTest(ms = 7000) {
      stop();
      const rate = 22050;
      const samples = Math.round(rate * ms / 1000);
      const bytes = new DataView(new ArrayBuffer(44 + samples * 2));
      const text = (offset, value) => [...value].forEach((char, i) => bytes.setUint8(offset + i, char.charCodeAt(0)));
      text(0, "RIFF"); bytes.setUint32(4, 36 + samples * 2, true); text(8, "WAVEfmt ");
      bytes.setUint32(16, 16, true); bytes.setUint16(20, 1, true); bytes.setUint16(22, 1, true);
      bytes.setUint32(24, rate, true); bytes.setUint32(28, rate * 2, true); bytes.setUint16(32, 2, true);
      bytes.setUint16(34, 16, true); text(36, "data"); bytes.setUint32(40, samples * 2, true);
      for (let i = 0; i < samples; i++) {
        const t = i / rate;
        const wobble = 0.55 + 0.45 * Math.sin(2 * Math.PI * 3.1 * t);
        const tone = Math.sin(2 * Math.PI * 180 * t) + 0.5 * Math.sin(2 * Math.PI * 360 * t) + 0.3 * Math.sin(2 * Math.PI * 720 * t);
        bytes.setInt16(44 + i * 2, Math.round(tone * wobble * 0.28 * 32767 / 1.8), true);
      }
      const url = URL.createObjectURL(new Blob([bytes], { type: "audio/wav" }));
      const run = ++generation;
      narrating = Number.MAX_SAFE_INTEGER;
      audio = narrationPlayer;
      setVolume(1);
      narrationPlayer.onended = () => { if (generation === run) stop(); };
      narrationPlayer.onerror = () => { if (generation === run) stop("Test sesi açılamadı."); };
      narrationStatus.textContent = "Mikrofon testi: test sesi çalıyor.";
      narrationStop.hidden = false;
      syncToggle();
      narrationPlayer.src = url;
      try { await narrationPlayer.play(); } catch { if (generation === run) stop("Test sesi açılamadı."); }
      setTimeout(() => URL.revokeObjectURL(url), ms + 5000);
      render();
    },
    setRoom(nextScope, connected) {
      online = connected;
      if (scope !== nextScope) {
        silenceEffect();
        scope = nextScope;
        cursor = null;
        floor = null;
        interruptedThrough = 0;
        latestNarration = null;
        narrationStatus.textContent = "";
        present([]);
      } else if (!connected && audio) {
        stop("Bağlantı kesildi.");
      }
      render();
    },
  };
})();
