(() => {
  const find = id => document.getElementById(id);
  const mode = find("mic-mode");
  const startButton = find("mic-start");
  const muteButton = find("mic-mute");
  const alwaysOnToggle = find("mic-always-on");
  const stopButton = find("mic-stop");
  const cancelButton = find("mic-cancel");
  const installButton = find("mic-install");
  const status = find("mic-status");
  const preview = find("mic-preview");
  const editor = find("utterance-text");
  const language = { langs: ["tr-TR"], processLocally: true };
  const speechAPI = () => window.SpeechRecognition || window.webkitSpeechRecognition;
  let context = null;
  let seat = null;
  let available = false;
  let installing = false;
  let canInstall = false;
  let capture = null;
  let staged = null;
  let muted = false;
  let keepListening = false;
  const isHandsFree = () => Boolean(alwaysOnToggle?.checked);
  // Sürekli dinleme: oyuncu mikrofonu bir kez açar, kendisi kapatana kadar açık kalır. Kayıt
  // cümle cümle bölünür ama aygıt (stream) cümleler arasında bırakılmaz. Bağlantı, sahne ya da
  // aygıt kesintisinden sonra dinleme kendiliğinden sürer.
  const LIVE_MODES = ["live", "device"];
  const MAX_FAILURES = 6;
  let stream = null;
  let failures = 0;
  let resumeTimer = null;
  let deliveries = Promise.resolve();
  const hiddenPrivately = () => document.hidden && context?.split("/").at(-1) !== "alley";
  const wantsOpen = () => isHandsFree() && keepListening && !muted && available && !installing
    && LIVE_MODES.includes(mode.value) && !hiddenPrivately();

  function release() {
    stopTracks(stream);
    stream = null;
  }

  async function acquire() {
    if (stream && stream.getAudioTracks()[0]?.readyState !== "ended") return stream;
    const fresh = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
    });
    if (!capture) { stopTracks(fresh); return fresh; }
    stream = fresh;
    fresh.getAudioTracks()[0]?.addEventListener("ended", () => {
      if (stream !== fresh) return;
      stream = null;
      if (capture?.stream === fresh) end(capture, "Mikrofon bağlantısı kesildi.", null, true);
    });
    return fresh;
  }

  function resume(delay = 0) {
    clearTimeout(resumeTimer);
    if (!wantsOpen() || capture) return;
    resumeTimer = setTimeout(() => { if (wantsOpen() && !capture) start(); }, delay);
  }
  // Server-side STT (Groq Whisper over /api/stt) replaces the browser engine when the
  // table has a key: it is faster, it keeps working while the tab is in the
  // background and it hears Turkish correctly. `stt` caches the answer per page load.
  const stt = { checked: false, available: false };
  // Susma süresi cümlenin uzunluğuna uyar (OpenAI server_vad varsayılanı 500 ms, ChatGPT
  // sesi benzer): kısa komut ("zar atıyorum") çabuk kapanır, uzun anlatıda duraksama payı
  // kalır. Çok kısa tutmak bir cümleyi ikiye böler ve ücretsiz kotadan (günde 100 istek)
  // fazla istek harcar; bu yüzden alt sınır 520 ms.
  const TICK_MS = 20;          // VAD dilimi; söz kesme gecikmesinin ana kaynağı
  const MIN_SPEECH_MS = 250;   // a cough or a door slam is not a sentence
  const MIN_VOICED_MS = 160;   // gerçekten sesli kalan süre; altındaki kayıt yüklenmez
  const silenceMs = current => {
    const voiced = (current.voicedTicks || 0) * TICK_MS;
    return voiced < 1200 ? 520 : voiced < 8000 ? 650 : 800;
  };
  const CAPTURE_CAP_MS = 60000;
  const CAP_NOTE = "Bir dakikadır aralıksız ses var, bu kayıt gönderilmedi. Kısa cümlelerle konuş.";
  const MIN_PEAK_RMS = 0.004;  // below this the device sent silence, not a sentence

  // Söz kesme: konuşma algılandığı anda DM sesi bu tarayıcıda hemen susar. Eskiden ses
  // yalnız sunucuya gidip WebSocket'ten dönen "söz alındı" olayıyla kesiliyordu; bu yol
  // gecikmeli ya da hiç gelmeyebiliyordu. Sunucu bildirimi diğer cihazlar için sürer.
  // Ölçüm: "algılama" ilk yüksek ses diliminden tetiklemeye, "kesme" interrupt çağrısına
  // kadar geçen süredir. Konsola ve mikrofon durum satırına yazılır.
  const clock = () => (typeof performance !== "undefined" ? performance.now() : Date.now());
  function takeFloor(current) {
    const wasPlaying = Boolean(window.roomVoice?.playing);
    const started = clock();
    try { window.roomVoice?.interrupt?.(); } catch { /* Ses katmanı yoksa yalnız bildirim gider. */ }
    const stopped = clock();
    window.dispatchEvent(new Event("room-mic-floor"));
    if (wasPlaying) {
      const detect = current?.firstLoudAt ? Math.round(started - current.firstLoudAt) : null;
      const cut = Math.round(stopped - started);
      const report = { detectMs: detect, cutMs: cut, totalMs: detect === null ? null : detect + cut };
      (window.__bargeIn ??= []).push(report);
      try { console.info("[barge-in] konuşma algılandı → ses durdu", report); } catch { /* Konsol yok. */ }
      if (current) current.bargeNote = true;
      status.textContent = "Araya girdin · DM sesi " + (report.totalMs ?? cut) + " ms'de kesildi.";
    }
    changed();
  }

  function render() {
    const handsFree = isHandsFree();
    mode.disabled = !available || Boolean(capture) || installing;
    startButton.disabled = !available || Boolean(capture) || installing;
    startButton.hidden = handsFree && keepListening;
    if (muteButton) {
      muteButton.hidden = !(handsFree && keepListening);
      muteButton.disabled = !available || installing;
      // Tek mikrofon ikonu: açıkken "kapat", kapatılınca (sessiz) üstü çizili "aç".
      const label = muted ? "Mikrofonu aç" : "Mikrofonu kapat";
      muteButton.setAttribute?.("aria-label", label);
      muteButton.setAttribute?.("data-tip", label);
      muteButton.setAttribute?.("data-state", muted ? "off" : "on");
      muteButton.setAttribute?.("aria-pressed", String(!muted));
      const hidden = muteButton.querySelector?.(".sr-only");
      if (hidden) hidden.textContent = label;
    }
    // Sürekli dinlemede bu iki düğme yalnız bir cümle sürerken anlamlıdır.
    const midSentence = !(handsFree && keepListening) || Boolean(capture?.heard || capture?.floorTaken);
    stopButton.hidden = capture?.phase !== "listening" || !midSentence;
    cancelButton.hidden = !capture || !midSentence;
    installButton.hidden = mode.value === "sample" || !canInstall;
    installButton.disabled = !available || Boolean(capture) || installing;
  }

  function changed() {
    if (!capture && !wantsOpen()) release();
    render();
    window.dispatchEvent(new Event("room-mic-change"));
  }

  function stopTracks(source) {
    for (const track of source?.getTracks() || []) track.stop();
  }

  // `fatal`: yeniden denemenin işe yaramayacağı durum (izin yok, tanıma yok). `quiet`: arıza
  // sayılmayan iptal (sessizlik gibi); dinleme beklemeden sürer.
  function end(current, message, draft = null, abort = false, { fatal = false, quiet = false } = {}) {
    if (!current || capture !== current) return;
    capture = null;
    if (fatal) keepListening = false;
    // available false iken kapanış arıza değil bağlantı kesintisidir.
    if (!abort || quiet || !available || Date.now() - (current.startedAt || Date.now()) > 5000) failures = 0;
    else failures += 1;
    if (failures >= MAX_FAILURES) {
      failures = 0;
      keepListening = false;
      message += " Mikrofon üst üste açılamadı; yeniden denemek için ikona bas.";
    }
    current.upload?.abort();
    clearTimeout(current.timer);
    clearTimeout(current.pauseTimer);
    clearTimeout(current.limitTimer);
    clearTimeout(current.startTimer);
    stopLevel(current);
    try { if (abort) current.recognizer?.abort(); }
    catch { /* The browser may already have stopped recognition. */ }
    // A cancelled server clip must not upload: drop the recorder handlers first.
    try {
      if (current.recorder && current.recorder.state !== "inactive") {
        current.recorder.ondataavailable = null;
        current.recorder.onstop = null;
        current.recorder.stop();
      }
    } catch { /* The recorder may already have stopped. */ }
    preview.textContent = "";
    // Never submit a prefix while a correction is still provisional.
    const review = Boolean(draft && (abort || current.interim || !current.started && current.mode !== "sample"));
    if (review) draft = { text: [draft.text, current.interim].filter(Boolean).join(" "), alternatives: [] };
    if (draft?.text && draft.text.length <= 400) {
      stage(draft, review ? "local" : current.mode);
      status.textContent = !review && current.mode === "live"
        ? "Cümle alındı." : "Yazarak katıl bölümünde taslağı kontrol edip Gönder’e bas.";
    } else {
      status.textContent = draft?.text ? "Metin 400 karakteri aşıyor. Daha kısa bir cümle kullan." : message;
    }
    changed();
    if (!review && current.mode === "live" && staged?.mode === "live" && draft?.text === staged.text && draft.text.length <= 400) {
      window.dispatchEvent(new CustomEvent("room-mic-final", { detail: draft.text }));
    }
    resume(failures ? Math.min(500 * 2 ** (failures - 1), 8000) : 120);
  }

  function stage(draft, stagedMode) {
    // Sürekli dinlerken oyuncu aynı anda yazıyor olabilir: yazdığının üstüne yazılmaz.
    if (!editor.value || editor.value === staged?.text || !keepListening) editor.value = draft.text;
    staged = { ...draft, mode: stagedMode };
  }

  function readResults(event, current) {
    const completed = [];
    const interim = [];
    for (const item of event.results) {
      const destination = item.isFinal ? completed : interim;
      destination.push(Array.from(item, option => option.transcript.trim()));
    }
    const text = completed.map(item => item[0]).join(" ").trim();
    const alternatives = completed.flatMap((item, index) =>
      item.slice(1).map(option => completed.map((part, i) => i === index ? option : part[0]).join(" ").trim()));
    current.draft = { text, alternatives: alternatives.filter(option => option && option.length <= 400).slice(0, 3) };
    current.interim = interim.map(item => item[0]).join(" ");
    preview.textContent = [text, current.interim].filter(Boolean).join(" ");
    if (isHandsFree() && current.mode === "live" && !current.floorTaken && preview.textContent) {
      current.floorTaken = true;
      takeFloor(current);
    }
    clearTimeout(current.pauseTimer);
    if (current.mode === "live" && text && !interim.length && current.phase === "listening") {
      current.pauseTimer = setTimeout(() => { if (capture === current) finish(); }, 450);
    }
  }

  // Chrome reports the real reason in `error`; the old generic text hid it, so a
  // silent device, a blocked service and an unreachable Google endpoint all looked
  // the same. Keep the code in the status line.
  function describeError(code) {
    switch (code) {
      case "not-allowed": case "service-not-allowed":
        return "Mikrofon izni verilmedi veya tarayıcı konuşma servisi kapalı (service-not-allowed).";
      case "audio-capture":
        return "Mikrofon aygıtı bulunamadı (audio-capture). Windows ses aygıtlarını kontrol et.";
      case "network":
        return "Tarayıcı konuşma servisine ulaşamadı (network). Yerel Türkçe paket yoksa Chrome çevrimiçi tanıma gerekir.";
      case "no-speech":
        return "Konuşma algılanmadı (no-speech). Mikrofon seviyesini artır veya kutuya yaklaş.";
      case "language-not-supported":
        return "Türkçe tanıma bu tarayıcıda desteklenmiyor (language-not-supported).";
      case "audio-busy":
        return "Mikrofon başka bir uygulama tarafından kullanılıyor (audio-busy).";
      case "aborted":
        return "Tanıma iptal edildi (aborted).";
      default:
        return "Konuşma tanıma tamamlanmadı" + (code ? " (" + code + ")" : "") + ".";
    }
  }

  // A recognizer that starts and ends without any result is usually a device that
  // sends silence. Measure the captured stream so the status line can say which of
  // the two it is instead of a generic "cümle alınmadı".
  function watchLevel(stream, current) {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return;
    try {
      const context = new Ctx();
      const analyser = context.createAnalyser();
      analyser.fftSize = 1024;
      context.createMediaStreamSource(stream).connect(analyser);
      const buffer = new Float32Array(analyser.fftSize);
      current.level = { context, peak: 0, silentTicks: 0, ticks: 0 };
      current.levelTimer = setInterval(() => {
        if (capture !== current) return;
        analyser.getFloatTimeDomainData(buffer);
        let sum = 0;
        for (const value of buffer) sum += value * value;
        const rms = Math.sqrt(sum / buffer.length);
        current.level.peak = Math.max(current.level.peak, rms);
        current.level.ticks += 1;
        if (rms < 0.002) current.level.silentTicks += 1;
        if (current.level.peak < 0.002 && current.level.ticks >= 4 && current.phase === "listening") {
          status.textContent = "Mikrofon sessiz: aygıt ses vermiyor. Windows giriş aygıtını kontrol et.";
        }
      }, 700);
    } catch { /* Level metering is a diagnostic, never a requirement. */ }
  }

  function stopLevel(current) {
    clearInterval(current.levelTimer);
    current.levelTicker?.stop();
    current.levelTicker = null;
    try { current.level?.context.close(); } catch { /* Already closed. */ }
    current.level = null;
  }

  function levelNote(current) {
    const peak = current.level?.peak;
    if (typeof peak !== "number") return "";
    return peak < 0.002 ? " Mikrofon sessiz kaldı (tepe RMS " + peak.toFixed(4) + ")." : "";
  }

  // Keep the existing browser fallback for live/draft. Device-only never leaves the browser.
  async function attachRecognizer(Speech, current) {
    let note = "";
    let local = false;
    if (typeof Speech !== "function") {
      end(current, "Bu tarayıcıda konuşma tanıma yok. Aynı kutuya yazabilirsin.", null, false, { fatal: true });
      return false;
    }
    if (typeof Speech.available === "function") {
      let result = null;
      try { result = await Speech.available(language); }
      catch { result = null; }
      if (capture !== current) return false;
      canInstall = result === "downloadable" && typeof Speech.install === "function";
      local = result === "available";
      if (!local) {
        note = result === "downloading"
          ? "Türkçe paketi indiriliyor; şimdilik tarayıcı tanıması kullanılıyor."
          : "Cihaz içi tanıma yok; tarayıcı tanıması kullanılıyor.";
      }
    }
    if (!local && current.deviceOnly) {
      end(current, canInstall ? "Türkçe paketi kur veya yazarak katıl."
        : "Yerel Türkçe tanıma kullanılamıyor. Yazarak katıl seçeneğini kullan.", null, false, { fatal: true });
      return false;
    }
    let recognizer;
    try { recognizer = new Speech(); }
    catch {
      end(current, "Konuşma tanıma başlatılamadı. Aynı kutuya yazabilirsin.", null, false, { fatal: true });
      return false;
    }
    recognizer.lang = "tr-TR";
    if ("processLocally" in recognizer) recognizer.processLocally = local;
    if (local && recognizer.processLocally !== true) {
      end(current, "Tarayıcı yerel tanımayı etkinleştiremedi. Yazarak katıl seçeneğini kullan.", null, false, { fatal: true });
      return false;
    }
    recognizer.continuous = true;
    recognizer.interimResults = true;
    recognizer.maxAlternatives = 3;
    recognizer.onstart = () => {
      if (capture === current && current.phase === "listening" && !current.started) {
        current.started = true;
        changed();
        if (current.mode === "live" && !isHandsFree()) {
          current.floorTaken = true;
          takeFloor(current);
        }
        clearTimeout(current.startTimer);
        status.textContent = local ? "Mikrofon açık · cihaz içi tanıma."
          : "Mikrofon açık · tarayıcı tanıması.";
      }
    };
    recognizer.onresult = event => { if (capture === current) readResults(event, current); };
    recognizer.onaudiostart = () => { if (capture === current) current.audioStarted = true; };
    recognizer.onsoundstart = () => { if (capture === current) current.soundStarted = true; };
    recognizer.onspeechstart = () => {
      if (capture !== current) return;
      clearTimeout(current.pauseTimer);
      if (isHandsFree() && current.mode === "live" && !current.floorTaken) {
        current.floorTaken = true;
        takeFloor(current);
      }
      if (!current.bargeNote) status.textContent = "Seni duyuyorum…";
    };
    recognizer.onspeechend = () => { if (capture === current) current.speechEnded = true; };
    recognizer.onnomatch = () => {
      if (capture === current) current.note = "Ses geldi ama Türkçe cümle çözülemedi (nomatch).";
    };
    recognizer.onend = () => {
      // Chrome fires onend after onerror too; the error path already reported it.
      if (capture !== current) return;
      end(current, "Tanıma sona erdi, cümle alınmadı."
        + (current.soundStarted ? "" : " (ses algılanmadı)") + levelNote(current), current.draft);
    };
    recognizer.onerror = event => {
      // `event.error` is the only place Chrome names the real failure.
      console.warn("vaelthar: speech error", event.error, event.message);
      end(current, describeError(event.error) + levelNote(current), null, true, {
        fatal: ["not-allowed", "service-not-allowed", "language-not-supported"].includes(event.error),
        quiet: ["no-speech", "aborted"].includes(event.error),
      });
    };
    current.recognizer = recognizer;
    current.local = local;
    current.note = note;
    return true;
  }

  function recorderMime() {
    if (typeof MediaRecorder !== "function") return null;
    const types = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"];
    return types.find(type => {
      try { return MediaRecorder.isTypeSupported(type); } catch { return false; }
    }) || null;
  }

  async function serverSttAvailable() {
    if (stt.checked) return stt.available;
    try {
      const response = await fetch("/api/stt", { credentials: "same-origin", headers: { Accept: "application/json" } });
      stt.available = Boolean(response.ok && (await response.json()).available);
      stt.checked = response.ok;
    } catch { stt.available = false; }
    return stt.available;
  }

  // Chrome throttles setTimeout/setInterval down to about one call per second in a
  // hidden tab, which stalled the speech/silence loop: the microphone "stopped
  // hearing" the moment the player switched tab or site. A dedicated worker keeps its
  // own timer at full resolution, and the tick only reads an analyser buffer, so the
  // payload stays trivial. setInterval remains the fallback when a worker cannot start.
  function ticker(handler, every = 100) {
    let worker = null;
    let timer = null;
    try {
      const source = "let id=null;onmessage=function(e){clearInterval(id);" +
        "if(e.data>0)id=setInterval(function(){postMessage(1)},e.data)};";
      const url = URL.createObjectURL(new Blob([source], { type: "text/javascript" }));
      worker = new Worker(url);
      URL.revokeObjectURL(url);
      worker.onmessage = handler;
      worker.postMessage(every);
    } catch { worker = null; }
    if (!worker) timer = setInterval(handler, every);
    return {
      get worker() { return worker; },
      stop() {
        try { if (worker) { worker.postMessage(0); worker.terminate(); } } catch { /* Already gone. */ }
        if (timer) clearInterval(timer);
        worker = null;
        timer = null;
      },
    };
  }

  // End of utterance is measured on the wall clock, not on tick counts, so even the
  // throttled fallback closes a clip at the right moment.
  function watchServerLevel(stream, current) {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return;
    try {
      const audio = new Ctx();
      const analyser = audio.createAnalyser();
      analyser.fftSize = 1024;
      audio.createMediaStreamSource(stream).connect(analyser);
      const buffer = new Float32Array(analyser.fftSize);
      current.level = { context: audio, peak: 0, silentTicks: 0, stalled: 0 };
      // A hidden tab may leave the context suspended; keep it running instead of
      // dropping the measurement that decides when the sentence ended.
      const wake = () => {
        if (capture !== current) return;
        try { if (audio.state === "suspended") audio.resume?.(); } catch { /* Not resumable. */ }
      };
      wake();
      audio.onstatechange = wake;
      current.wake = wake;
      current.levelTicker = ticker(() => {
        if (capture !== current || current.phase !== "listening") return;
        analyser.getFloatTimeDomainData(buffer);
        let sum = 0;
        for (const value of buffer) sum += value * value;
        const rms = Math.sqrt(sum / buffer.length);
        current.level.peak = Math.max(current.level.peak, rms);
        const now = Date.now();
        // DM konuşurken hoparlör sesi mikrofona sızabilir. O sırada eşik, ölçülen sızıntı
        // tabanının 3 katıdır (en az 0.012, en çok 0.03); belirgin yüksek ses tek dilimde
        // (≈40 ms), sınırdaki ses iki dilimde tetikler. Sessizken eşik 0.008.
        const dmSpeaking = Boolean(window.roomVoice?.playing);
        current.floor = current.floor === undefined ? rms : current.floor;
        const threshold = dmSpeaking ? Math.min(0.025, Math.max(0.009, current.floor * 2.2)) : 0.008;
        const loud = rms > threshold;
        if (!loud) current.floor = current.floor * 0.95 + rms * 0.05;
        current.loudTicks = loud ? (current.loudTicks || 0) + 1 : 0;
        if (loud && !current.firstLoudAt) current.firstLoudAt = clock();
        if (loud) current.voicedTicks = (current.voicedTicks || 0) + 1;
        // Ön kısma: ilk yüksek dilimde DM sesi hemen kısılır, onay (2 dilim) gelince kesilir;
        // gelmezse (klavye tıkı, öksürük) ses geri açılır. Kulağa gecikme yerine anında tepki.
        if (dmSpeaking && !current.heard) {
          if (loud && !current.ducked) { current.ducked = true; try { window.roomVoice?.duck?.(true); } catch { /* Ses katmanı yok. */ } }
          else if (!loud && current.ducked) { current.ducked = false; try { window.roomVoice?.duck?.(false); } catch { /* Ses katmanı yok. */ } }
        }
        if (!loud) current.firstLoudAt = current.heard ? current.firstLoudAt : 0;
        const confident = rms > threshold * 2;
        current.lastRms = rms;
        current.maxRms = Math.max(current.maxRms || 0, rms);
        current.lastThreshold = threshold;
        current.lastTickAt = now;
        if (loud && (!dmSpeaking || current.heard || confident || current.loudTicks >= 2)) {
          if (!current.heard) {
            current.heard = true;
            failures = 0;
            if (current.mode === "live") takeFloor(current);
            else changed();
          }
          current.heardAt = now;
          if (!current.bargeNote) status.textContent = "Seni duyuyorum…";
        } else if (current.heard && now - current.heardAt >= silenceMs(current) && now - current.startedAt >= MIN_SPEECH_MS) {
          finishServer(current);
          return;
        } else if (!current.heard && now - current.startedAt >= CAPTURE_CAP_MS) {
          // Sürekli dinlemede sessizlik mikrofonu kapatmaz: kayıt yenilenir, dinleme sürer.
          if (isHandsFree() && keepListening && !muted) end(current, "Mikrofon açık · dinliyorum.", null, false);
          else end(current, "Konuşma algılanmadı; mikrofon kapatıldı. Yeniden dene.", null, true);
          return;
        }
        if (current.heard && now - current.startedAt >= CAPTURE_CAP_MS) end(current, CAP_NOTE, null, true, { quiet: true });
      }, TICK_MS);
    } catch { /* Level metering is a diagnostic, never a requirement. */ }
  }

  async function startServerCapture(current) {
    const stream = await acquire();
    if (capture !== current) return;
    current.stream = stream;
    if (!stream.getAudioTracks()[0]) { end(current, "Ses girişi bulunamadı.", null, true); return; }
    const type = recorderMime();
    try {
      current.recorder = type
        ? new MediaRecorder(stream, { mimeType: type, audioBitsPerSecond: 32000 })
        : new MediaRecorder(stream);
    } catch { end(current, "Bu tarayıcı ses kaydını başlatamadı.", null, true); return; }
    current.clips = [];
    current.recorder.ondataavailable = event => {
      if ((capture === current || current.detached) && event.data?.size) current.clips.push(event.data);
    };
    current.recorder.onstop = () => {
      if (current.detached) { deliver(current); return; }
      if (capture !== current) return;
      if (current.phase === "finishing") transcribeClip(current);
      else end(current, "Kayıt kesildi. Yeniden dene.", null, true);
    };
    current.recorder.start(250);
    clearTimeout(current.startTimer);
    current.started = true;
    current.limitTimer = setTimeout(() => {
      if (!current.heard && isHandsFree() && keepListening && !muted) end(current, "Mikrofon açık · dinliyorum.", null, false);
      else end(current, CAP_NOTE, null, true, { quiet: true });
    }, CAPTURE_CAP_MS);
    current.phase = "listening";
    current.startedAt = Date.now();
    current.heardAt = 0;
    current.heard = false;
    current.peak = 0;
    status.textContent = current.mode === "live"
      ? "Mikrofon açık · sunucu tanıması. Konuş, susunca gönderilir."
      : "Mikrofon açık · sunucu tanıması. Konuş, susunca taslak çıkar.";
    watchServerLevel(stream, current);
    changed();
  }

  function finishServer(current) {
    if (capture !== current || current.phase !== "listening") return;
    current.phase = "finishing";
    clearTimeout(current.limitTimer);
    clearTimeout(current.timer);
    // Keep the measured peak: it decides whether this clip is worth uploading at all.
    current.peak = Math.max(current.peak || 0, current.level?.peak || 0);
    stopLevel(current);
    status.textContent = "Cümle yazıya çevriliyor…";
    if (current.mode === "live" && wantsOpen()) {
      // Cümle arka planda çevrilir; mikrofon bir sonraki cümleyi hemen dinlemeye başlar.
      current.detached = true;
      current.context = context;
      capture = null;
      try { current.recorder.stop(); } catch { status.textContent = "Kayıt durdurulamadı."; }
      changed();
      start();
      return;
    }
    render();
    try { current.recorder?.stop(); }
    catch { end(current, "Kayıt durdurulamadı.", null, true); return; }
    current.timer = setTimeout(() => {
      if (capture === current) end(current, "Yazıya çevirme yanıt vermedi.", null, true);
    }, 15000);
  }

  // Kaydı yazıya çevirir: {text, ms}. Cümle çıkmazsa oyuncuya gösterilecek nedenle hata atar.
  async function readClip(current) {
    const started = clock();
    const waited = () => Math.round(clock() - started);
    const benign = message => Object.assign(new Error(message), { benign: true });
    const type = (current.recorder?.mimeType || "audio/webm").split(";")[0] || "audio/webm";
    const blob = new Blob(current.clips || [], { type });
    current.clips = [];
    if (!blob.size) throw benign("Ses kaydı boş; cümle alınmadı.");
    // A silent clip is not a turn: the device sent room noise, so nothing is uploaded
    // and no bogus sentence reaches the table.
    if (!current.heard || (current.peak || 0) < MIN_PEAK_RMS) {
      throw benign("Ses algılanmadı; bu kayıt masaya gönderilmedi.");
    }
    // Öksürük/kapı sesi: yeterince uzun sesli kısım yoksa kota harcanmaz.
    if ((current.voicedTicks || 0) * TICK_MS < MIN_VOICED_MS) {
      throw benign("Çok kısa bir ses duydum; cümle sayılmadı.");
    }
    try {
      const headers = { "Content-Type": type };
      if (current.seat) headers["X-Vaelthar-Seat"] = current.seat;
      const response = await fetch("/api/stt", {
        method: "POST", credentials: "same-origin", headers, body: blob, signal: current.upload.signal,
      });
      const data = await response.json().catch(() => ({}));
      // Server-side no-speech guard (silence artefacts): benign, not a failure.
      if (response.status === 422) throw benign(data.detail || "Konuşma algılanmadı.");
      if (response.status === 429) {
        // Ücretsiz kota doldu: bu sayfa açık kaldıkça tarayıcı tanımasına geçilir.
        stt.available = false;
        stt.checked = true;
        throw benign((data.detail || "Konuşma tanıma kotası doldu.") + " Tarayıcı tanımasına geçildi; tekrar söyle.");
      }
      if (!response.ok) throw new Error(data.detail || "Konuşma çözülemedi.");
      const text = String(data.text || "").trim();
      if (!text) throw new Error("Ses geldi ama cümle çözülemedi.");
      if (text.length > 400) throw benign("Metin 400 karakteri aşıyor. Daha kısa bir cümle kullan.");
      return { text, ms: waited() };
    } catch (error) {
      if (error.name === "AbortError") throw new Error("Yazıya çevirme yanıt vermedi.");
      if (!error.benign) error.message += " (" + waited() + " ms)";
      throw error;
    }
  }

  async function transcribeClip(current) {
    current.upload = new AbortController();
    try {
      const { text, ms } = await readClip(current);
      if (capture !== current) return;
      end(current, "", { text, alternatives: [] });
      status.textContent = current.mode === "live"
        ? "Cümle alındı · sunucu tanıması " + ms + " ms."
        : "Taslak hazır · sunucu tanıması " + ms + " ms. Gönder’e bas.";
    } catch (error) {
      end(current, error.message);
    }
  }

  // Sürekli dinlemede biten cümle: yeni kayıt sürerken çevrilir, masaya söylenme sırasıyla gider.
  function deliver(current) {
    current.upload = new AbortController();
    const timer = setTimeout(() => current.upload.abort(), 15000);
    const reading = readClip(current).then(result => ({ result }), error => ({ error }))
      .finally(() => clearTimeout(timer));
    deliveries = deliveries.then(async () => {
      const { result, error } = await reading;
      if (context !== current.context) return;  // sahne değişti: söz başka masaya gitmez
      if (error) {
        status.textContent = error.message;
        // Kota dolduysa açık kayıt da sunucuya gidemez; tarayıcı tanımasıyla yeniden başlar.
        if (stt.checked && !stt.available && capture?.recorder) end(capture, error.message, null, true, { quiet: true });
        return;
      }
      stage({ text: result.text, alternatives: [] }, "live");
      status.textContent = "Cümle alındı · sunucu tanıması " + result.ms + " ms.";
      window.dispatchEvent(new CustomEvent("room-mic-final", { detail: result.text }));
    }).catch(error => { console.warn("vaelthar: cümle iletilemedi", error); });
  }

  async function startBrowserCapture(current) {
    try {
      const Speech = speechAPI();
      if (current.mode !== "sample" && !await attachRecognizer(Speech, current)) return;
      if (capture !== current) return;

      const stream = await acquire();
      if (capture !== current) return;
      clearTimeout(current.startTimer);
      current.stream = stream;
      if (!stream.getAudioTracks()[0]) {
        end(current, "Ses girişi bulunamadı.", null, true);
        return;
      }
      current.startedAt = Date.now();
      current.phase = "listening";
      status.textContent = current.mode === "sample" ? "Mikrofon açık · Deneme metni kullanılacak."
        : current.note || "Mikrofon bağlandı. Türkçe tanıma başlıyor…";
      if (current.mode !== "sample") watchLevel(stream, current);
      // SpeechRecognition.start() takes no arguments; passing the track threw the
      // recognizer onto its own default device and looked like "no speech".
      current.recognizer?.start();
      if (current.mode !== "sample" && !current.started) {
        current.startTimer = setTimeout(() => {
          if (capture === current && !current.started) {
            end(current, "Mikrofon başlatma zaman aşımına uğradı. Yeniden dene.", null, true);
          }
        }, 8000);
      }
      if (current.mode === "live") current.limitTimer = setTimeout(() => { if (capture === current) finish(); }, 20000);
      changed();
    } catch (error) {
      end(current, error.name === "NotAllowedError" ? "Mikrofon izni verilmedi."
        : "Mikrofon veya yerel tanıma başlatılamadı.", null, true, { fatal: error.name === "NotAllowedError" });
    }
  }

  async function start() {
    if (!available || capture || !navigator.mediaDevices?.getUserMedia) {
      status.textContent = "Bu sayfada mikrofon kullanılamıyor. Yazıyla devam edebilirsin.";
      return;
    }
    const deviceOnly = mode.value === "device";
    const current = { mode: deviceOnly ? "live" : mode.value, deviceOnly, seat, phase: "starting", started: false };
    capture = current;
    canInstall = false;
    status.textContent = "Mikrofon hazırlanıyor…";
    current.startTimer = setTimeout(() => {
      end(current, "Mikrofon hazırlığı zaman aşımına uğradı. İzni kontrol et veya yazıyla devam et.", null, true);
    }, 20000);
    window.roomVoice?.unlock?.();
    changed();
    // Server recognition needs a recorder; without one (or without a key) the
    // browser engine stays in charge, exactly as before.
    if (!deviceOnly && current.mode !== "sample" && typeof MediaRecorder === "function" && await serverSttAvailable()) {
      if (capture !== current) return;
      try {
        await startServerCapture(current);
      } catch (error) {
        if (capture !== current) return;
        end(current, error.name === "NotAllowedError" ? "Mikrofon izni verilmedi."
          : "Mikrofon açılamadı. Yeniden dene veya yazarak katıl.", null, true, { fatal: error.name === "NotAllowedError" });
      }
      return;
    }
    if (capture !== current) return;
    await startBrowserCapture(current);
  }

  function finish() {
    const current = capture;
    if (current?.phase !== "listening") return;
    if (current.mode === "sample") {
      end(current, "", { text: "Hedefe saldırıyorum.", alternatives: [] });
      return;
    }
    if (current.recorder) {
      finishServer(current);
      return;
    }
    current.phase = "finishing";
    current.timer = setTimeout(() => end(current, "Tamamlanmış bir cümle alınmadı.", current.draft, true), 1200);
    status.textContent = "Mikrofon kapatılıyor…";
    try { current.recognizer.stop(); }
    catch { end(current, "Tanıma durdu.", current.draft, true); }
    render();
  }

  startButton.addEventListener("click", () => {
    muted = false;
    failures = 0;
    keepListening = isHandsFree() && LIVE_MODES.includes(mode.value);
    return start();
  });
  muteButton?.addEventListener("click", () => {
    if (!keepListening) { muted = false; keepListening = true; start(); return; }
    if (!muted) {
      muted = true;
      if (capture) end(capture, "Mikrofon sessize alındı.", null, true);
      else { status.textContent = "Mikrofon sessize alındı."; changed(); }
    } else {
      muted = false;
      start();
    }
  });
  // İkisi de yalnız o anki cümleyle ilgilidir; sürekli dinlemeyi mikrofon ikonu kapatır.
  stopButton.addEventListener("click", finish);
  cancelButton.addEventListener("click", () => {
    end(capture, "Bu cümle gönderilmedi.", null, true, { quiet: true });
  });
  mode.addEventListener("change", () => {
    if (!LIVE_MODES.includes(mode.value)) keepListening = false;
    changed();
  });
  alwaysOnToggle?.addEventListener("change", () => {
    if (!isHandsFree()) { keepListening = false; muted = false; }
    else if (capture && LIVE_MODES.includes(mode.value)) keepListening = true;
    changed();
  });
  installButton.addEventListener("click", async () => {
    const requestedContext = context;
    installing = true;
    status.textContent = "Tarayıcıdan Türkçe dil paketi isteniyor…";
    render();
    let installed = false;
    try { installed = await speechAPI().install(language); }
    catch { /* Keep the written and sample input available. */ }
    installing = false;
    if (context === requestedContext) {
      canInstall = !installed;
      status.textContent = installed ? "Türkçe dil paketi hazır. Mikrofonu açabilirsin."
        : "Türkçe dil paketi kurulamadı. Yazı veya mikrofon denemesi kullanılabilir.";
    }
    render();
  });
  const stopOpenCapture = () => { if (capture) end(capture, "Mikrofon kapatıldı.", null, true); };
  // Keep the shared table listening across tabs, but never continue private capture.
  window.addEventListener("pagehide", () => { clearTimeout(resumeTimer); stopOpenCapture(); release(); });
  window.addEventListener("pageshow", () => resume());
  document.addEventListener("visibilitychange", () => {
    if (hiddenPrivately()) stopOpenCapture();
    if (!document.hidden) {
      try { capture?.wake?.(); } catch { /* Nothing to wake. */ }
      resume();
    }
  });

  // Söz kesme teşhisi: canlı seviye, eşik ve durum. Konsolda `roomMic.diag` ya da
  // `vaelBargeInTest()` ile okunur; "Gelişmiş ayarlar" panelindeki ölçer aynı veriyi gösterir.
  function diagnostics() {
    const track = capture?.stream?.getAudioTracks?.()[0];
    const settings = track?.getSettings?.() || {};
    return {
      capturing: Boolean(capture),
      phase: capture?.phase ?? null,
      heard: Boolean(capture?.heard),
      rms: capture?.lastRms === undefined ? null : Number(capture.lastRms.toFixed(4)),
      threshold: capture?.lastThreshold === undefined ? null : Number(capture.lastThreshold.toFixed(4)),
      maxRms: capture?.maxRms === undefined ? null : Number(capture.maxRms.toFixed(4)),
      floor: capture?.floor === undefined ? null : Number(capture.floor.toFixed(4)),
      tickAgeMs: capture?.lastTickAt ? Date.now() - capture.lastTickAt : null,
      dmPlaying: Boolean(window.roomVoice?.playing),
      handsFree: isHandsFree(),
      keepListening,
      muted,
      echoCancellation: settings.echoCancellation ?? null,
      noiseSuppression: settings.noiseSuppression ?? null,
      lastBargeIn: (window.__bargeIn || []).at(-1) ?? null,
    };
  }

  async function bargeInTest() {
    const out = document.getElementById("bargein-result");
    const say = text => { if (out) out.textContent = text; };
    if (!window.roomVoice?.playTest) { say("Ses katmanı hazır değil."); return null; }
    if (!capture) {
      muted = false;
      keepListening = isHandsFree();
      await start();
      await new Promise(resolve => setTimeout(resolve, 600));
    }
    if (!capture) { say("Mikrofon açılamadı; önce mikrofon iznini ver ve mikrofonu aç."); return null; }
    const before = (window.__bargeIn || []).length;
    const trace = [];
    const timer = setInterval(() => trace.push(diagnostics()), 100);
    say("Test sesi çalıyor… 1-2 saniye sonra normal sesinle konuş (örn. “bekle, dur”).");
    await window.roomVoice.playTest(7000);
    const deadline = Date.now() + 8000;
    while (Date.now() < deadline && window.roomVoice.playing && (window.__bargeIn || []).length === before) {
      await new Promise(resolve => setTimeout(resolve, 50));
    }
    clearInterval(timer);
    const hit = (window.__bargeIn || []).length > before ? window.__bargeIn.at(-1) : null;
    const peak = trace.reduce((top, item) => Math.max(top, item.maxRms || 0), 0);
    const result = { cut: Boolean(hit), report: hit, peakRms: Number(peak.toFixed(4)),
      threshold: trace.at(-1)?.threshold ?? null, samples: trace.length };
    window.__bargeInTest = { result, trace };
    say(hit
      ? "Söz kesme çalıştı: ses " + (hit.totalMs ?? hit.cutMs) + " ms'de kesildi (en yüksek seviye " + result.peakRms + ")."
      : "Söz kesme tetiklenmedi. En yüksek mikrofon seviyesi " + result.peakRms + ", eşik " + result.threshold + ". Daha yüksek/yakın konuş ya da kulaklık tak.");
    try { console.info("[barge-in-test]", result); } catch { /* Konsol yok. */ }
    if (window.roomVoice.playing) window.roomVoice.interrupt?.();
    return result;
  }
  window.vaelBargeInTest = bargeInTest;
  document.getElementById("bargein-test")?.addEventListener("click", () => { bargeInTest(); });
  const meter = document.getElementById("bargein-meter");
  if (meter) {
    setInterval(() => {
      if (document.hidden) return;
      const d = diagnostics();
      meter.textContent = d.capturing && d.rms !== null
        ? "seviye " + d.rms + " · eşik " + d.threshold + (d.dmPlaying ? " · DM çalıyor" : "") + (d.heard ? " · duyuldu" : "")
        : "mikrofon dinlemiyor";
    }, 250);
  }

  window.roomMic = {
    get diag() { return diagnostics(); },
    get listening() { return Boolean(capture?.started || capture?.mode === "sample" && capture.stream); },
    get recording() { return Boolean(capture); },
    // Mikrofon DM sesini ancak gerçekten söz aldığında susturur: sürekli dinleme açıkken
    // henüz konuşma duyulmadıysa DM çalabilir (yoksa söz kesme hiç doğmazdı).
    get holdsFloor() {
      return Boolean(capture && (!isHandsFree() || capture.mode !== "live" || capture.heard || capture.floorTaken));
    },
    alternativesFor(text) { return text === staged?.text ? staged.alternatives : []; },
    // Only text that still matches the microphone draft counts as "spoken". The
    // old flag stayed true after a failed attempt, so typed chat was sent as if it
    // came from the microphone and the server dropped it.
    speechDraft(text) {
      if (staged?.mode !== "local" && staged?.mode !== "live") return false;
      return text === undefined || text === staged.text;
    },
    sampleDraft() { return staged?.mode === "sample" && staged.text === editor.value.trim(); },
    clearDraft() { staged = null; },
    setRoom(nextContext, connected, nextSeat) {
      seat = nextSeat;
      const moved = context !== nextContext;
      if (moved) {
        if (context !== null) editor.value = "";
        staged = null;
        context = nextContext;
        canInstall = false;
      }
      if (!context) keepListening = false;  // masadan ayrılmak mikrofonu kapatır
      available = Boolean(context && connected);
      if (capture && (moved || !available)) {
        end(capture, !available && context ? "Bağlantı kesildi. Dönünce mikrofon yeniden açılır."
          : "Sahne değişti.", null, true, { quiet: true });
      } else if (!capture) {
        if (!wantsOpen()) release();
        else if (!stream || moved) resume();
      }
      render();
    },
  };
})();
