(() => {
  const find = id => document.getElementById(id);
  const mode = find("mic-mode");
  const startButton = find("mic-start");
  const stopButton = find("mic-stop");
  const cancelButton = find("mic-cancel");
  const installButton = find("mic-install");
  const status = find("mic-status");
  const preview = find("mic-preview");
  const editor = find("utterance-text");
  const language = { langs: ["tr-TR"], processLocally: true };
  const speechAPI = () => window.SpeechRecognition || window.webkitSpeechRecognition;
  let context = null;
  let available = false;
  let installing = false;
  let canInstall = false;
  let capture = null;
  let staged = null;

  function render() {
    mode.disabled = !available || Boolean(capture) || installing;
    startButton.disabled = !available || Boolean(capture) || installing;
    stopButton.hidden = capture?.phase !== "listening";
    cancelButton.hidden = !capture;
    installButton.hidden = mode.value === "sample" || !canInstall;
    installButton.disabled = !available || Boolean(capture) || installing;
  }

  function changed() {
    render();
    window.dispatchEvent(new Event("room-mic-change"));
  }

  function stopTracks(stream) {
    for (const track of stream?.getTracks() || []) track.stop();
  }

  function end(current, message, draft = null, abort = false) {
    if (!current || capture !== current) return;
    capture = null;
    clearTimeout(current.timer);
    clearTimeout(current.pauseTimer);
    clearTimeout(current.limitTimer);
    clearTimeout(current.startTimer);
    try { if (abort) current.recognizer?.abort(); }
    catch { /* The browser may already have stopped recognition. */ }
    finally { stopTracks(current.stream); }
    preview.textContent = "";
    const partial = !abort && !draft?.text && current.interim
      ? { text: current.interim, alternatives: [] } : null;
    if (partial) draft = partial;
    if (draft?.text && draft.text.length <= 400) {
      staged = { ...draft, mode: partial ? "local" : current.mode };
      editor.value = draft.text;
      status.textContent = !partial && current.mode === "live"
        ? "Cümle alındı." : "Taslağı kontrol edip Gönder’e bas.";
    } else {
      status.textContent = draft?.text ? "Metin 400 karakteri aşıyor. Daha kısa bir cümle kullan." : message;
    }
    changed();
    if (current.mode === "live" && staged?.mode === "live" && draft?.text === staged.text && draft.text.length <= 400) {
      window.dispatchEvent(new CustomEvent("room-mic-final", { detail: draft.text }));
    }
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
    clearTimeout(current.pauseTimer);
    if (current.mode === "live" && text && !interim.length && current.phase === "listening") {
      current.pauseTimer = setTimeout(finish, 450);
    }
  }

  async function start() {
    if (!available || capture || !navigator.mediaDevices?.getUserMedia) {
      status.textContent = "Bu sayfada mikrofon kullanılamıyor. Yazıyla devam edebilirsin.";
      return;
    }
    const current = { mode: mode.value, phase: "starting", started: false };
    capture = current;
    canInstall = false;
    status.textContent = "Mikrofon hazırlanıyor…";
    window.roomVoice?.unlock?.();
    changed();
    try {
      const Speech = speechAPI();
      if (current.mode !== "sample") {
        if (typeof Speech?.available !== "function") {
          end(current, "Tarayıcıda cihaz içi konuşma tanıma yok. Mikrofon denemesini veya yazıyı kullan.");
          return;
        }
        const result = await Speech.available(language);
        if (capture !== current) return;
        if (result !== "available") {
          canInstall = result === "downloadable" && typeof Speech.install === "function";
          const message = result === "downloading" ? "Türkçe dil paketi indiriliyor. Sonra yeniden dene."
            : canInstall ? "Yerel Türkçe dil paketi henüz kurulu değil." : "Yerel Türkçe tanıma kullanılamıyor.";
          end(current, message);
          return;
        }
        const recognizer = new Speech();
        if (!("processLocally" in recognizer)) {
          end(current, "Tarayıcı yerel işlemeyi doğrulayamadı. Yazıyla devam edebilirsin.");
          return;
        }
        recognizer.lang = "tr-TR";
        recognizer.processLocally = true;
        recognizer.continuous = true;
        recognizer.interimResults = true;
        recognizer.maxAlternatives = 3;
        recognizer.onstart = () => {
          if (capture === current && current.phase === "listening" && !current.started) {
            current.started = true;
            if (current.mode === "live") window.dispatchEvent(new Event("room-mic-floor"));
            clearTimeout(current.startTimer);
            status.textContent = "Mikrofon açık. Türkçe dinliyorum.";
          }
        };
        recognizer.onresult = event => { if (capture === current) readResults(event, current); };
        recognizer.onspeechstart = () => {
          if (capture !== current) return;
          clearTimeout(current.pauseTimer);
          status.textContent = "Seni duyuyorum…";
        };
        recognizer.onend = () => end(current, "Tamamlanmış bir cümle alınmadı.", current.draft);
        recognizer.onerror = event => end(current, event.error === "not-allowed"
          ? "Mikrofon izni verilmedi." : event.error === "no-speech"
            ? "Konuşma algılanmadı. Mikrofonu kontrol et veya aynı kutuya yaz."
            : "Yerel tanıma tamamlanmadı. Aynı kutuya yazabilirsin.", null, true);
        current.recognizer = recognizer;
      }

      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true },
      });
      if (capture !== current) {
        stopTracks(stream);
        return;
      }
      current.stream = stream;
      const track = stream.getAudioTracks()[0];
      if (!track) {
        end(current, "Ses girişi bulunamadı.");
        return;
      }
      track.addEventListener("ended", () => end(current, "Mikrofon bağlantısı kesildi.", null, true));
      current.phase = "listening";
      status.textContent = current.mode === "sample" ? "Mikrofon açık · Deneme metni kullanılacak."
        : "Mikrofon bağlandı. Türkçe tanıma başlıyor…";
      current.recognizer?.start(track);
      if (current.mode !== "sample" && !current.started) {
        current.startTimer = setTimeout(() => {
          if (capture === current && !current.started) {
            end(current, "Mikrofon başlatma zaman aşımına uğradı. Yeniden dene.", null, true);
          }
        }, 8000);
      }
      if (current.mode === "live") current.limitTimer = setTimeout(finish, 20000);
      changed();
    } catch (error) {
      end(current, error.name === "NotAllowedError" ? "Mikrofon izni verilmedi."
        : "Mikrofon veya yerel tanıma başlatılamadı.", null, true);
    }
  }

  function finish() {
    const current = capture;
    if (current?.phase !== "listening") return;
    if (current.mode === "sample") {
      end(current, "", { text: "Hedefe saldırıyorum.", alternatives: [] });
      return;
    }
    current.phase = "finishing";
    current.timer = setTimeout(() => end(current, "Tamamlanmış bir cümle alınmadı.", current.draft, true), 1200);
    status.textContent = "Mikrofon kapatılıyor…";
    try { current.recognizer.stop(); }
    catch { end(current, "Tanıma durdu.", current.draft, true); }
    render();
  }

  startButton.addEventListener("click", start);
  stopButton.addEventListener("click", finish);
  cancelButton.addEventListener("click", () => end(capture, "Dinleme iptal edildi.", null, true));
  mode.addEventListener("change", render);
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
  window.addEventListener("pagehide", stopOpenCapture);
  document.addEventListener("visibilitychange", () => { if (document.hidden) stopOpenCapture(); });

  window.roomMic = {
    get recording() { return Boolean(capture); },
    alternativesFor(text) { return text === staged?.text ? staged.alternatives : []; },
    speechDraft() { return staged?.mode === "local" || staged?.mode === "live"; },
    sampleDraft() { return staged?.mode === "sample" && staged.text === editor.value.trim(); },
    clearDraft() { staged = null; },
    setRoom(nextContext, connected) {
      if (context !== nextContext) {
        if (context !== null) editor.value = "";
        staged = null;
        context = nextContext;
        canInstall = false;
        if (capture) end(capture, "Sahne değişti. Mikrofon kapatıldı.", null, true);
      }
      available = Boolean(context && connected);
      if (!available && capture) end(capture, "Bağlantı kesildi. Mikrofon kapatıldı.", null, true);
      render();
    },
  };
})();
