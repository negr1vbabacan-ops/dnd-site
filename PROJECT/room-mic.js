(() => {
  /* Ses perdesi: 0 (nefes, üfleme, hışırtı) ile 1 (sesli harf) arası. Türkçede her hecede sesli harf vardır ve
     ses telleri saniyede 75-400 kez titreşir; nefes ne kadar yüksek olursa olsun böyle tekrar etmez. */
  function voicing(samples, rate) {
    const step = Math.max(1, Math.round(rate / 12000));
    const size = Math.floor(samples.length / step);
    const data = new Float32Array(size);
    for (let i = 0; i < size; i++) {
      let sum = 0;
      for (let j = 0; j < step; j++) sum += samples[i * step + j];
      data[i] = sum / step;
    }
    const low = Math.floor(rate / step / 400);
    const high = Math.min(Math.ceil(rate / step / 75), size >> 1);
    const span = size - high;
    let best = 0;
    for (let lag = low; lag <= high; lag++) {
      let cross = 0, one = 0, two = 0;
      for (let i = 0; i < span; i++) {
        cross += data[i] * data[i + lag];
        one += data[i] * data[i];
        two += data[i + lag] * data[i + lag];
      }
      best = Math.max(best, cross / Math.sqrt(one * two + 1e-12));
    }
    return best;
  }

  /* "DM dur": masaya giden bir hamle değil, sesi susturan söz. Yazılı eşi: joint_turn.py `_STOP`. */
  const plain = text => String(text || "").toLocaleLowerCase("tr").replace(/[^\p{L}\p{N}\s]/gu, " ").replace(/\s+/g, " ").trim();
  const DM_NAME = "(?:d ?m|dem|di ?em|deem)";
  const DM_HUSH = "(?:dur|sus|yeter|kes|bekle|sessiz ol|dursana|sussana)";
  const HUSH = new RegExp("^(?:(?:hey|tamam) )?(?:" + DM_NAME + " (?:bir |lütfen |artık )?" + DM_HUSH + "|" + DM_HUSH + " " + DM_NAME
    + ")(?: (?:lütfen|artık|tamam|bir dakika|bir saniye|dur|sus))*$");
  const hushes = text => HUSH.test(plain(text));

  window.roomMicMath = { voicing, hushes };
  const find = id => document.getElementById(id);
  const mode = find("mic-mode");
  const startButton = find("mic-start");
  const muteButton = find("mic-mute");
  const alwaysOnToggle = find("mic-always-on");
  const stopButton = find("mic-stop");
  const cancelButton = find("mic-cancel");
  const status = find("mic-status");
  const preview = find("mic-preview");
  const editor = find("utterance-text");
  const language = { langs: ["tr-TR"], processLocally: true };
  const speechAPI = () => window.SpeechRecognition || window.webkitSpeechRecognition;
  let context = null;
  let seat = null;
  let available = false;
  let packAsked = false;  // Türkçe tanıma paketi sayfa başına bir kez, kendiliğinden istenir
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
  const wantsOpen = () => isHandsFree() && keepListening && !muted && available
    && LIVE_MODES.includes(mode.value) && !hiddenPrivately();

  /* "Yalnız DM" düğmesi: açıkken yazılan ve söylenen yalnız DM'e gider. İşaret söz başlarken sabitlenir; düğme
     konuşurken değişirse kuşkuda söz özeldir. */
  const dmButton = find("dm-only");
  const DM_KEY = "vaelthar:dm-only:";
  const dmKept = new Map();   // özel gezintide sekme deposu yoksa düğme yine unutulmaz
  let dmOnly = false;
  let dmOffAt = 0;
  let draftDmOnly = false;    // yazı kutusundaki söz özel başladı (mikrofon ya da gönderilemeyen söz)
  let dmShared = false;

  function keepDmOnly(on) {
    if (dmOnly && !on) dmOffAt = Date.now();
    dmOnly = on;
    if (!context) return;
    dmKept.set(context, on);
    try { sessionStorage.setItem(DM_KEY + context, on ? "1" : "0"); } catch { /* Private mode. */ }
  }

  function readDmOnly() {
    let on = dmKept.get(context);
    try { on ??= sessionStorage.getItem(DM_KEY + context) === "1"; } catch { /* Private mode. */ }
    dmOnly = Boolean(on);
    dmOffAt = 0;
  }

  /* Düğme açık mı ya da o andan beri açıldı mı? Söz çevrilirken, teyitte ya da sırada beklerken açılan düğme de sayılır. */
  const dmSince = at => dmOnly || Boolean(at) && dmOffAt >= at;

  /* Ses başladı. `lag`: tarayıcının konuşmayı haber vermekte gecikebileceği süre. */
  function beginSpeech(current, lag) {
    if (current.spoke) return;
    current.spoke = true;
    current.spokeAt = Date.now();
    current.dmOnly = dmOnly || Date.now() - dmOffAt < lag;
    renderDmOnly();
  }

  /* Konuşma sanılan ses söz çıkmadı: işaret kalkar, özel başlayan ses sonraki sözün kaydında kalmaz. */
  function forgetSpeech(current) {
    if (!current.spoke) return;
    const stale = current.dmOnly && !dmOnly;
    current.spoke = current.dmOnly = false;
    if (stale && current.recorder) freshClip(current);
    renderDmOnly();
  }

  function renderDmOnly() {
    if (!dmButton) return;
    if (!editor.value) draftDmOnly = false;
    const held = !dmOnly && Boolean(draftDmOnly || capture?.dmOnly);
    dmButton.hidden = !dmShared && !dmOnly;  // arkadaşı az önce ayrılan oyuncunun açık düğmesi kaybolmaz
    dmButton.textContent = "Yalnız DM: " + (dmOnly ? "açık" : held ? "bu söz" : "kapalı");
    dmButton.setAttribute?.("aria-pressed", String(dmOnly));
    dmButton.classList?.toggle("is-held", held);
    find("utterance-form")?.classList?.toggle("is-dm-only", dmOnly || held);
  }

  dmButton?.addEventListener("click", () => {
    keepDmOnly(!dmOnly);
    if (!dmOnly && editor.value) draftDmOnly = true;  // açıkken yazılmaya başlanan söz kutu boşalana kadar özeldir
    if (capture?.spoke) capture.dmOnly ||= dmOnly;
    else if (!dmOnly && capture?.recorder && capture.phase === "listening") freshClip(capture);
    renderDmOnly();
  });
  editor?.addEventListener?.("input", renderDmOnly);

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
  const TICK_MS = 20;          // VAD dilimi
  // Konuşma sayılması için son 300 ms'nin en az 120 ms'sinde (DM konuşurken 180) insan sesi perdesi olmalı.
  // Nefes, üfleme, klavye ve fan ne kadar yüksek olursa olsun bu perdeyi taşımaz.
  const WINDOW_TICKS = 15;
  const NEED_TICKS = 6;
  const NEED_TICKS_OVER_DM = 9;
  const VOICED = 0.6;
  const STILL_VOICED = 0.45;   // cümle başladıktan sonra fısıltıya kaçan hece de cümledendir
  const FRESH_CLIP_MS = 10000; // konuşma yokken kayıt bu aralıkla yenilenir; cümlenin önünde uzun sessizlik gitmez
  // Oyuncunun seçtiği hassasiyet: en düşük ses eşiği. Üstüne odanın kendi gürültüsü ölçülür.
  const SENSITIVITY = { low: 0.02, normal: 0.01, high: 0.005 };
  const SENSITIVITY_KEY = "vaelthar:mic-sensitivity";
  const sensitivity = find("mic-sensitivity");
  try { if (sensitivity && SENSITIVITY[localStorage.getItem(SENSITIVITY_KEY)]) sensitivity.value = localStorage.getItem(SENSITIVITY_KEY); }
  catch { /* Private mode. */ }
  sensitivity?.addEventListener("change", () => {
    try { localStorage.setItem(SENSITIVITY_KEY, sensitivity.value); } catch { /* Private mode. */ }
  });
  let roomNoise = 0.002;       // odanın gürültüsü; cümleler arasında unutulmaz
  // Yalnız sesli harfler sayılır; konuşmanın yaklaşık yarısıdır.
  const silenceMs = current => {
    const voiced = (current.voicedTicks || 0) * TICK_MS;
    return voiced < 700 ? 520 : voiced < 4500 ? 650 : 800;
  };
  // DM'in "hı hı"sı: en az altı saniyelik sözün içindeki kısa duraksamada, dakikada en çok bir kez.
  const NOD_AFTER_MS = 3000;
  const NOD_PAUSE_MS = 260;
  const NOD_EVERY_MS = 60000;
  let lastNod = 0;
  const CAPTURE_CAP_MS = 60000;
  const CAP_NOTE = "Bir dakikadır aralıksız ses var, bu kayıt gönderilmedi. Kısa cümlelerle konuş.";
  const MIN_PEAK_RMS = 0.004;  // below this the device sent silence, not a sentence

  // Oyuncu konuşunca DM susmaz, kısılır (room-voice.js `speaking` değerine bakar). Susturan yalnız düğme
  // ve "DM dur" sözüdür. Ölçüm konsola yazılır: ilk sesli dilimden kısılmaya kadar geçen süre.
  const clock = () => (typeof performance !== "undefined" ? performance.now() : Date.now());
  function speakUp(current) {
    if (current.floorTaken) return;
    current.floorTaken = true;
    current.overDm = Boolean(window.roomVoice?.playing || window.roomVoice?.justSpoke);
    captions.mark();
    showSentence("");
    changed();
    if (current.overDm) {
      const report = { detectMs: current.firstLoudAt ? Math.round(clock() - current.firstLoudAt) : null };
      (window.__bargeIn ??= []).push(report);
      try { console.info("[barge-in] konuşma algılandı → DM sesi kısıldı", report); } catch { /* Konsol yok. */ }
    }
  }

  function hushDm() {
    window.roomVoice?.interrupt?.();
    window.dispatchEvent(new Event("room-mic-floor"));  // masadaki öbür cihazlar da susar
  }

  /* Biten söz masaya gitmeli mi? "DM dur" burada tükenir; hoparlörden dönen DM sesi söz sayılmaz. */
  function consumed(text, overDm) {
    if (hushes(text)) {
      hushDm();
      status.textContent = "DM sustu.";
      return true;
    }
    if (overDm && window.roomVoice?.echoes?.(text)) {
      status.textContent = "Mikrofona DM'in kendi sesi girdi, sözün sayılmadı. Kulaklık bunu önler.";
      showSentence("");
      return true;
    }
    return false;
  }

  /* Sunucu sözden emin değilse söz oyuna gitmez: oyuncuya bir kez, ekranda sorulur. Mikrofon dinlemeyi
     sürdürür; oyuncu düğmeye basar, "evet" der ya da cümleyi yeniden söyler. */
  const ask = find("mic-ask");
  const askChoices = find("mic-ask-choices");
  const YES = /^(?:evet|aynen|do[ğg]ru|tamam|h[ıi] h[ıi]|evet (?:öyle|aynen|do[ğg]ru|onu dedim))$/;
  const NO = /^(?:hayır|yok|değil|yanlış|hayır (?:değil|öyle değil|yanlış))$/;
  let asked = null;
  const askQueue = [];

  /* Kayıttaki söz özel mi? */
  const toldToDm = current => Boolean(current.dmOnly || dmSince(current.spokeAt));

  function send(text, alternatives = [], toDm = false) {
    toDm ||= dmOnly;
    if (!capture?.floorTaken) showSentence(text, 5000);
    stage({ text, alternatives, dmOnly: toDm }, "live");
    window.dispatchEvent(new CustomEvent("room-mic-final", { detail: text }));
  }

  function dropAsk(clearQueue = true) {
    if (clearQueue) askQueue.length = 0;
    asked = null;
    if (ask) ask.hidden = true;
  }

  function nextAsk() {
    dropAsk(false);
    const next = askQueue.shift();
    if (next) askBack(next.text, next.options, next.dmOnly || dmSince(next.at), next.at);
  }

  function showAsk() {
    if (asked) ask.hidden = document.hidden;
  }

  /* Sonuç sekmeye döndükten sonra da gelse bekleyen sorunun sırasını koru. */
  function askBack(text, options, toDm = false, at = Date.now()) {
    toDm ||= dmOnly;
    if (!ask || !askChoices) {
      stage({ text, alternatives: options, dmOnly: toDm }, "local");
      status.textContent = "Sözün yazı kutusunda. Kontrol edip Gönder’e bas.";
      return;
    }
    if (asked) {
      askQueue.push({ text, options, dmOnly: toDm, at });
      return;
    }
    dropAsk(false);
    asked = { text, context, dmOnly: toDm, at };
    const choice = (label, name, act) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = name;
      button.textContent = label;
      button.addEventListener("click", act);
      return button;
    };
    askChoices.replaceChildren(
      ...[text, ...options].map(option => choice("“" + option + "”", "mic-ask-option", () => {
        nextAsk();
        send(option, [text, ...options].filter(other => other !== option), toDm || dmSince(at));
        status.textContent = "Cümle gönderildi.";
      })),
      choice("Düzelt", "mic-ask-edit", () => {
        if (editor.value.trim()) {
          status.textContent = "Önce yazı kutusundaki sözü gönder veya sil. Sonra Düzelt’e bas.";
          editor.focus?.();
          return;
        }
        nextAsk();
        staged = null;
        editor.value = text;
        draftDmOnly = toDm || dmSince(at);
        renderDmOnly();
        editor.focus?.();
      }),
      choice("Boş ver", "mic-ask-drop", () => { nextAsk(); status.textContent = "Söz gönderilmedi."; }),
    );
    showAsk();
    if (!capture?.floorTaken) showSentence("");
    status.textContent = "Tam duyamadım. Seç, düzelt ya da yeniden söyle.";
  }

  /* Kesin söz yalnız konuşma başladığında görünen ve hâlâ açık olan soruyu yanıtlayabilir. */
  function answered(text, current) {
    const own = { text, dmOnly: toldToDm(current) };
    if (!asked || asked !== current.questionAtStart || current.heardHidden || document.hidden) return own;
    const first = { text: asked.text, dmOnly: asked.dmOnly || dmSince(asked.at) || own.dmOnly };
    const reply = text.toLocaleLowerCase("tr").replace(/[^\p{L}\s]/gu, "").trim();
    nextAsk();
    if (YES.test(reply)) return first;
    if (!NO.test(reply)) return own;
    showSentence("");
    status.textContent = "Tamam, o sözü sildim. Yeniden söyle.";
    return null;
  }

  let sentenceTimer = null;
  /* Söylediğin cümle, söylerken ve bittikten sonra kısa süre altta durur. */
  function showSentence(text, keepMs = 0) {
    clearTimeout(sentenceTimer);
    sentenceTimer = null;
    preview.textContent = text;
    if (text && keepMs) sentenceTimer = setTimeout(() => { preview.textContent = ""; }, keepMs);
  }

  function render() {
    const handsFree = isHandsFree();
    mode.disabled = !available || Boolean(capture);
    startButton.disabled = !available || Boolean(capture);
    startButton.hidden = handsFree && keepListening;
    if (muteButton) {
      muteButton.hidden = !(handsFree && keepListening);
      muteButton.disabled = !available;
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
    renderDmOnly();
  }

  function changed() {
    if (!capture && !wantsOpen()) release();
    if (capture ? capture.mode === "sample" : !wantsOpen()) captions.listen(false);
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
    const toDm = toldToDm(current);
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
    if (!current.recorder || abort) showSentence("");
    // Never submit a prefix while a correction is still provisional.
    const review = Boolean(draft && (abort || current.interim || !current.started && current.mode !== "sample"));
    if (draft) draft = { ...draft, dmOnly: toDm };
    if (review) {
      draft = { text: [draft.text, current.interim].filter(Boolean).join(" "), alternatives: [], dmOnly: toDm };
    }
    if (draft?.text && !review && current.mode === "live" && consumed(draft.text, current.overDm)) {
      draft = null;
    } else if (draft?.text && draft.text.length <= 400) {
      stage(draft, review ? "local" : current.mode);
      status.textContent = !review && current.mode === "live"
        ? "Cümle alındı." : "Sözün yazı kutusunda. Kontrol edip Gönder’e bas.";
    } else {
      status.textContent = draft?.text ? "Sözün çok uzun oldu. İkiye bölerek söyle." : message;
    }
    changed();
    if (draft?.text && !review && current.mode === "live") showSentence(draft.text, 5000);
    if (!review && current.mode === "live" && staged?.mode === "live" && draft?.text === staged.text && draft.text.length <= 400) {
      window.dispatchEvent(new CustomEvent("room-mic-final", { detail: draft.text }));
    }
    resume(failures ? Math.min(500 * 2 ** (failures - 1), 8000) : 120);
  }

  function stage(draft, stagedMode) {
    // Canlı söz, oyuncunun yazılı düzeltmesinin üzerine yazılmaz.
    if (!editor.value || editor.value === staged?.text || (!keepListening && stagedMode !== "live")) {
      editor.value = draft.text;
      draftDmOnly = Boolean(draft.dmOnly);
    }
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
    const heardText = [text, current.interim].filter(Boolean).join(" ");
    if (heardText) beginSpeech(current, 3000);
    if (heardText && current.mode === "live") speakUp(current);
    showSentence(heardText);
    clearTimeout(current.pauseTimer);
    if (current.mode === "live" && text && !interim.length && current.phase === "listening") {
      current.pauseTimer = setTimeout(() => { if (capture === current) finish(); }, 450);
    }
  }

  // Chrome reports the real reason in `error`: a silent device, a blocked service and an
  // unreachable endpoint each get their own plain sentence. The code itself goes to the console.
  function describeError(code) {
    switch (code) {
      case "not-allowed": case "service-not-allowed":
        return "Mikrofon izni verilmedi. Adres çubuğundaki mikrofon simgesinden izin ver.";
      case "audio-capture":
        return "Mikrofon bulunamadı. Takılı olduğuna ve Windows ses ayarlarında seçili olduğuna bak.";
      case "network":
        return "İnternete ulaşılamadığı için sözün yazıya çevrilemedi. Yeniden dene ya da yaz.";
      case "no-speech":
        return "Konuştuğunu duyamadım. Mikrofona yaklaş ya da biraz daha yüksek konuş.";
      case "language-not-supported":
        return "Bu tarayıcı Türkçe konuşmayı yazıya çeviremiyor. Chrome kullan ya da yaz.";
      case "audio-busy":
        return "Mikrofonu başka bir uygulama kullanıyor. Onu kapatıp yeniden dene.";
      case "aborted":
        return "Dinleme durdu.";
      default:
        return "Sözün yazıya çevrilemedi. Yeniden söyle ya da yaz.";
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
          status.textContent = "Mikrofondan hiç ses gelmiyor. Windows ses ayarlarında doğru mikrofon seçili mi, bak.";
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
    return peak < 0.002 ? " Mikrofondan hiç ses gelmedi." : "";
  }

  // Paket arkada iner; konuşma o sırada tarayıcı tanımasıyla sürer, inince sonraki cümlede devreye girer.
  function fetchPack(Speech) {
    if (typeof Speech.install !== "function") return false;
    if (!packAsked) {
      packAsked = true;
      Promise.resolve().then(() => Speech.install(language)).catch(() => { /* Tarayıcı tanıması sürer. */ });
    }
    return true;
  }

  // Keep the existing browser fallback for live/draft. Device-only never leaves the browser.
  async function attachRecognizer(Speech, current) {
    let note = "";
    let local = false;
    captions.listen(false);  // aynı anda tek tanıma çalışır
    if (typeof Speech !== "function") {
      end(current, "Bu tarayıcı konuşmayı yazıya çeviremiyor. Sözünü kutuya yazabilirsin.", null, false, { fatal: true });
      return false;
    }
    if (typeof Speech.available === "function") {
      let result = null;
      try { result = await Speech.available(language); }
      catch { result = null; }
      if (capture !== current) return false;
      const coming = result === "downloading" || result === "downloadable" && fetchPack(Speech);
      local = result === "available";
      if (!local) {
        note = coming
          ? "Mikrofon açık. Konuşabilirsin."
          : "Mikrofon açık. Konuşabilirsin.";
      }
    }
    if (!local && current.deviceOnly) {
      end(current, "Bu bilgisayar sözünü kendi başına yazıya çeviremiyor. Ses ayarlarından başka bir seçenek seç ya da yaz.", null, false, { fatal: true });
      return false;
    }
    let recognizer;
    try { recognizer = new Speech(); }
    catch {
      end(current, "Mikrofon başlatılamadı. Sözünü kutuya yazabilirsin.", null, false, { fatal: true });
      return false;
    }
    recognizer.lang = "tr-TR";
    if ("processLocally" in recognizer) recognizer.processLocally = local;
    if (local && recognizer.processLocally !== true) {
      end(current, "Bu bilgisayar sözünü kendi başına yazıya çeviremiyor. Ses ayarlarından başka bir seçenek seç ya da yaz.", null, false, { fatal: true });
      return false;
    }
    recognizer.continuous = true;
    recognizer.interimResults = true;
    recognizer.maxAlternatives = 3;
    recognizer.onstart = () => {
      if (capture === current && current.phase === "listening" && !current.started) {
        current.started = true;
        changed();
        clearTimeout(current.startTimer);
        status.textContent = "Mikrofon açık. Konuşabilirsin.";
      }
    };
    recognizer.onresult = event => { if (capture === current) readResults(event, current); };
    recognizer.onaudiostart = () => { if (capture === current) current.audioStarted = true; };
    recognizer.onsoundstart = () => {
      if (capture !== current) return;
      current.soundStarted = true;
      beginSpeech(current, 500);
    };
    recognizer.onspeechstart = () => {
      if (capture !== current) return;
      clearTimeout(current.pauseTimer);
      beginSpeech(current, 500);
      status.textContent = "Seni duyuyorum…";
    };
    recognizer.onspeechend = () => { if (capture === current) current.speechEnded = true; };
    recognizer.onnomatch = () => {
      if (capture === current) current.note = "Sesin geldi ama ne dediğin anlaşılmadı. Yeniden söyle.";
    };
    recognizer.onend = () => {
      // Chrome fires onend after onerror too; the error path already reported it.
      if (capture !== current) return;
      end(current, "Söz duyulmadı." + levelNote(current), current.draft);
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

  /* Canlı yazı: sunucu tanıması cümleyi ancak bitince yazar. Bu yüzden yanında tarayıcının tanıması yalnız
     ekrana yazmak için dinler; masaya giden söz yine sunucununkidir. Çalışmazsa oyun etkilenmez. */
  const captions = (() => {
    let engine = null, timer = null, wanted = false, failed = 0, words = [], used = 0;
    const phone = /Android|iPhone|iPad/i.test(globalThis.navigator?.userAgent || "");  // telefonda mikrofonu iki dinleyici paylaşamaz
    const drop = () => {
      clearTimeout(timer);
      const old = engine;
      engine = null;
      words = [];
      used = 0;
      try { old?.abort(); } catch { /* Zaten durmuş. */ }
    };
    async function open() {
      const Speech = speechAPI();
      if (!wanted || engine || phone || failed >= 4 || typeof Speech !== "function") return;
      const mine = engine = new Speech();
      mine.lang = "tr-TR";
      mine.continuous = true;
      mine.interimResults = true;
      let local = false;
      try {
        const result = await Speech.available?.(language);
        local = result === "available";
        if (result === "downloadable") fetchPack(Speech);
      } catch { /* Tarayıcı tanıması kullanılır. */ }
      if (engine !== mine) return;
      if ("processLocally" in mine) mine.processLocally = local;
      mine.onresult = event => {
        if (engine !== mine) return;
        failed = 0;
        words = Array.from(event.results, item => item[0].transcript).join(" ").split(/\s+/).filter(Boolean);
        const text = words.slice(used).join(" ");
        if (!text || !capture?.recorder || !capture.floorTaken) return;
        capture.caption = text;
        showSentence(capture.overDm && window.roomVoice?.echoes?.(text) ? "" : text);
      };
      mine.onerror = event => {
        if (engine !== mine || ["no-speech", "aborted"].includes(event.error)) return;
        failed = ["not-allowed", "service-not-allowed", "language-not-supported"].includes(event.error) ? 9 : failed + 1;
      };
      mine.onend = () => {
        if (engine !== mine) return;
        engine = null;
        words = [];
        used = 0;
        timer = setTimeout(open, 250 * 2 ** failed);
      };
      try { mine.start(); } catch { engine = null; }
    }
    return {
      listen(on) {
        if (on === wanted) return;
        wanted = on;
        if (on) open(); else drop();
      },
      /* Buraya kadar yazılanlar önceki söze aittir. */
      mark() { used = words.length; },
      get running() { return Boolean(engine); },
    };
  })();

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
      analyser.fftSize = 2048;
      // Üfleme ve şebeke uğultusu 150 Hz'in altındadır; insan sesinin üst harmonikleri süzgeçten geçer.
      let node = audio.createMediaStreamSource(stream);
      for (let pass = 0; pass < 2 && audio.createBiquadFilter; pass += 1) {
        const filter = audio.createBiquadFilter();
        filter.type = "highpass";
        filter.frequency.value = 150;
        node.connect(filter);
        node = filter;
      }
      node.connect(analyser);
      const buffer = new Float32Array(analyser.fftSize);
      const recent = [];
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
        const dmSpeaking = Boolean(window.roomVoice?.playing || window.roomVoice?.nodding);
        const least = SENSITIVITY[sensitivity?.value] || SENSITIVITY.normal;
        // Eşik odaya uyar: fanlı odada yükselir, sessiz odada en düşük değere iner. DM çalarken hoparlörden
        // sızan ses de insan sesidir; o sırada eşik biraz daha yüksektir.
        const threshold = Math.min(0.04, Math.max(least * (dmSpeaking ? 1.3 : 1), roomNoise * (dmSpeaking ? 3 : 2.5)))
          * (current.heard ? 0.6 : 1);
        const pitch = rms > threshold ? voicing(buffer, audio.sampleRate || 48000) : 0;
        const loud = pitch > (current.heard ? STILL_VOICED : VOICED);
        // Gürültü tabanı hızlı iner, yavaş çıkar: konuşmadan önceki nefes eşiği yükseltmez.
        if (!loud && !current.heard) {
          roomNoise = rms < roomNoise ? roomNoise + (rms - roomNoise) * 0.2 : Math.min(rms, roomNoise * 1.005 + 0.00001);
        }
        recent.push(loud);
        if (recent.length > WINDOW_TICKS) recent.shift();
        const voicedNow = recent.filter(Boolean).length;
        if (loud) {
          if (!current.voicedTicks) current.questionAtStart = asked;
          beginSpeech(current, 300);
          current.heardHidden ||= document.hidden;
          current.voicedTicks = (current.voicedTicks || 0) + 1;
          current.firstLoudAt ||= clock();
        } else if (!current.heard && !voicedNow) {
          current.heardHidden = false;
          current.firstLoudAt = 0;
          current.voicedTicks = 0;
          forgetSpeech(current);
        }
        if (rms > threshold * 0.6) current.stirredAt = now;
        current.lastRms = rms;
        current.lastPitch = pitch;
        current.maxRms = Math.max(current.maxRms || 0, rms);
        current.lastThreshold = threshold;
        current.lastTickAt = now;
        if (loud && (current.heard || voicedNow >= (dmSpeaking ? NEED_TICKS_OVER_DM : NEED_TICKS))) {
          if (!current.heard) {
            current.heard = true;
            failures = 0;
            speakUp(current);
          }
          current.heardAt = now;
          current.overDm ||= dmSpeaking;
          status.textContent = current.overDm ? "Seni duyuyorum, DM kısıldı…" : "Seni duyuyorum…";
        } else if (current.heard && now - current.heardAt >= silenceMs(current)) {
          finishServer(current);
          return;
        } else if (current.heard && !dmSpeaking && current.mode === "live" && now - current.heardAt >= NOD_PAUSE_MS
                   && current.voicedTicks * TICK_MS >= NOD_AFTER_MS && now - lastNod >= NOD_EVERY_MS) {
          lastNod = now;
          window.roomVoice?.nod?.();
        } else if (!current.heard && now - current.openedAt >= CAPTURE_CAP_MS && !(isHandsFree() && keepListening && !muted)) {
          end(current, "Konuşma algılanmadı; mikrofon kapatıldı. Yeniden dene.", null, true);
          return;
        } else if (!current.heard && now - current.startedAt >= FRESH_CLIP_MS && !voicedNow && now - (current.stirredAt || 0) >= 400) {
          freshClip(current);
        }
        if (current.heard && now - current.startedAt >= CAPTURE_CAP_MS) end(current, CAP_NOTE, null, true, { quiet: true });
      }, TICK_MS);
    } catch { /* Level metering is a diagnostic, never a requirement. */ }
  }

  function openRecorder(current) {
    const type = recorderMime();
    const recorder = type
      ? new MediaRecorder(current.stream, { mimeType: type, audioBitsPerSecond: 32000 })
      : new MediaRecorder(current.stream);
    current.recorder = recorder;
    current.clips = [];
    recorder.ondataavailable = event => {
      if (current.recorder === recorder && (capture === current || current.detached) && event.data?.size) current.clips.push(event.data);
    };
    recorder.onstop = () => {
      if (current.recorder !== recorder) return;
      if (current.detached) { deliver(current); return; }
      if (capture !== current) return;
      if (current.phase === "finishing") transcribeClip(current);
      else end(current, "Kayıt kesildi. Yeniden dene.", null, true);
    };
    recorder.start(250);
    current.startedAt = Date.now();
  }

  /* Konuşma gelmeden dolan kayıt atılır, yenisi aynı anda başlar. Mikrofon kapanmaz. */
  function freshClip(current) {
    const old = current.recorder;
    try {
      openRecorder(current);
      if (old.state !== "inactive") old.stop();
    } catch { end(current, "Bu tarayıcı ses kaydını yenileyemedi.", null, true); }
  }

  async function startServerCapture(current) {
    const stream = await acquire();
    if (capture !== current) return;
    current.stream = stream;
    if (!stream.getAudioTracks()[0]) { end(current, "Mikrofon bulunamadı.", null, true); return; }
    try { openRecorder(current); }
    catch { end(current, "Bu tarayıcı ses kaydını başlatamadı.", null, true); return; }
    clearTimeout(current.startTimer);
    current.started = true;
    current.phase = "listening";
    current.openedAt = current.startedAt;
    current.heardAt = 0;
    current.heard = false;
    current.peak = 0;
    status.textContent = current.mode === "live"
      ? "Mikrofon açık. Konuş, susunca DM’e gider."
      : "Mikrofon açık. Konuş, susunca yazıya dökülür.";
    watchServerLevel(stream, current);
    captions.listen(true);
    changed();
  }

  function finishServer(current) {
    if (capture !== current || current.phase !== "listening") return;
    current.heardHidden ||= document.hidden;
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
      try { current.recorder.stop(); } catch { status.textContent = "Mikrofon durdurulamadı. Sayfayı yenile."; }
      changed();
      start();
      return;
    }
    changed();
    try { current.recorder?.stop(); }
    catch { end(current, "Mikrofon durdurulamadı. Sayfayı yenile.", null, true); return; }
    current.timer = setTimeout(() => {
      if (capture === current) end(current, "Sözün yazıya çevrilemedi. Yeniden söyle ya da yaz.", null, true);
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
    if (!blob.size) throw benign("Söz duyulmadı.");
    // A silent clip is not a turn: the device sent room noise, so nothing is uploaded
    // and no bogus sentence reaches the table.
    if (!current.heard || (current.peak || 0) < MIN_PEAK_RMS) {
      throw benign("Söz duyulmadı, bir şey gönderilmedi.");
    }
    try {
      const headers = { "Content-Type": type };
      if (current.seat) headers["X-Vaelthar-Seat"] = current.seat;
      const place = context?.split("/").at(-1);
      if (place) headers["X-Vaelthar-Scene"] = encodeURIComponent(place);
      // Tarayıcının canlı yazısı ikinci kulaktır: sunucu emin olmadığı sözü bununla karşılaştırır.
      if (current.caption && !current.overDm) headers["X-Vaelthar-Heard"] = encodeURIComponent(current.caption.slice(0, 200));
      const response = await fetch("/api/stt", {
        method: "POST", credentials: "same-origin", headers, body: blob, signal: current.upload.signal,
      });
      const data = await response.json().catch(() => ({}));
      // Server-side no-speech guard (silence artefacts): benign, not a failure.
      if (response.status === 422) throw Object.assign(benign(data.detail || "Konuşma algılanmadı."), { silent: true });
      if (response.status === 429) {
        // Ücretsiz kota doldu: bu sayfa açık kaldıkça tarayıcı tanımasına geçilir.
        stt.available = false;
        stt.checked = true;
        throw benign("Son sözün alınamadı. Lütfen tekrar söyle.");
      }
      if (!response.ok) throw new Error(data.detail || "Sözün yazıya çevrilemedi. Yeniden söyle ya da yaz.");
      const text = String(data.text || "").trim();
      if (!text) throw new Error("Sesin geldi ama ne dediğin anlaşılmadı. Yeniden söyle.");
      if (text.length > 400) throw benign("Sözün çok uzun oldu. İkiye bölerek söyle.");
      const options = (Array.isArray(data.options) ? data.options : []).map(String)
        .filter(option => option && option !== text && option.length <= 400).slice(0, 2);
      return { text, ms: waited(), sure: data.sure !== false, options };
    } catch (error) {
      if (error.name === "AbortError") throw new Error("Sözün yazıya çevrilemedi. Yeniden söyle ya da yaz.");
      if (!error.benign) console.warn("vaelthar: söz yazıya çevrilemedi", waited() + " ms", error.message);
      throw error;
    }
  }

  async function transcribeClip(current) {
    current.upload = new AbortController();
    try {
      const { text, ms, sure, options } = await readClip(current);
      if (capture !== current) return;
      if (current.mode === "live") {
        if (!sure) {
          if (consumed(text, current.overDm)) { end(current, status.textContent); return; }
          end(current, "");
          return askBack(text, options, toldToDm(current));
        }
        const answer = answered(text, current);
        if (!answer) { end(current, status.textContent); return; }
        if (answer.text !== text || answer.dmOnly !== toldToDm(current)) {
          end(current, "");
          send(answer.text, options, answer.dmOnly);
          return;
        }
      }
      end(current, "", { text, alternatives: options });
      if (!staged || staged.text !== text) return;
      status.textContent = current.mode === "live"
        ? "Cümle alındı."
        : "Sözün yazı kutusunda. Kontrol edip Gönder’e bas.";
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
        // Masa başında "söz çıkmadı" bir hata değildir; mikrofon zaten dinliyor.
        status.textContent = error.silent ? "Mikrofon açık · dinliyorum." : error.message;
        if (!capture?.floorTaken) showSentence("");
        // Kota dolduysa açık kayıt da sunucuya gidemez; tarayıcı tanımasıyla yeniden başlar.
        if (stt.checked && !stt.available && capture?.recorder) end(capture, error.message, null, true, { quiet: true });
        return;
      }
      if (consumed(result.text, current.overDm)) return;
      if (!result.sure) return askBack(result.text, result.options, toldToDm(current));
      const answer = answered(result.text, current);
      if (!answer) return;
      send(answer.text, result.options, answer.dmOnly);
      status.textContent = "Cümle alındı.";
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
        end(current, "Mikrofon bulunamadı.", null, true);
        return;
      }
      current.startedAt = Date.now();
      current.phase = "listening";
      status.textContent = current.mode === "sample" ? "Mikrofon açık · Deneme metni kullanılacak."
        : current.note || "Mikrofon açılıyor…";
      if (current.mode !== "sample") watchLevel(stream, current);
      // SpeechRecognition.start() takes no arguments; passing the track threw the
      // recognizer onto its own default device and looked like "no speech".
      current.recognizer?.start();
      if (current.mode !== "sample" && !current.started) {
        current.startTimer = setTimeout(() => {
          if (capture === current && !current.started) {
            end(current, "Mikrofon açılamadı. Yeniden dene.", null, true);
          }
        }, 8000);
      }
      if (current.mode === "live") current.limitTimer = setTimeout(() => { if (capture === current) finish(); }, 20000);
      changed();
    } catch (error) {
      end(current, error.name === "NotAllowedError" ? "Mikrofon izni verilmedi."
        : "Mikrofon açılamadı. Yeniden dene ya da yaz.", null, true, { fatal: error.name === "NotAllowedError" });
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
    status.textContent = "Mikrofon hazırlanıyor…";
    current.startTimer = setTimeout(() => {
      end(current, "Mikrofon açılamadı. Tarayıcının mikrofon iznini kontrol et ya da yaz.", null, true);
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
    current.timer = setTimeout(() => end(current, "Söz duyulmadı.", current.draft, true), 1200);
    status.textContent = "Mikrofon kapatılıyor…";
    try { current.recognizer.stop(); }
    catch { end(current, "Dinleme durdu.", current.draft, true); }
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
  const stopOpenCapture = () => { if (capture) end(capture, "Mikrofon kapatıldı.", null, true); };
  // Keep the shared table listening across tabs, but never continue private capture.
  window.addEventListener("pagehide", () => { clearTimeout(resumeTimer); stopOpenCapture(); release(); });
  window.addEventListener("pageshow", () => resume());
  document.addEventListener("visibilitychange", () => {
    showAsk();
    if (hiddenPrivately()) stopOpenCapture();
    if (!document.hidden) {
      try { capture?.wake?.(); } catch { /* Nothing to wake. */ }
      resume();
    }
  });

  // Mikrofon teşhisi: canlı seviye, eşik ve durum. Konsolda `roomMic.diag` ya da
  // `vaelBargeInTest()` ile okunur; "Ses ve görüntü ayarları" panelindeki ölçer aynı veriyi gösterir.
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
      floor: Number(roomNoise.toFixed(4)),
      pitch: capture?.lastPitch === undefined ? null : Number(capture.lastPitch.toFixed(2)),
      captions: captions.running,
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
    if (!window.roomVoice?.playTest) { say("Ses henüz hazır değil. Birkaç saniye sonra yeniden dene."); return null; }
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
    say("Deneme sesi çalıyor. Şimdi üstüne normal sesinle konuş, örneğin “bekle, dur” de.");
    await window.roomVoice.playTest(7000);
    const deadline = Date.now() + 8000;
    while (Date.now() < deadline && window.roomVoice.playing && (window.__bargeIn || []).length === before) {
      await new Promise(resolve => setTimeout(resolve, 50));
    }
    clearInterval(timer);
    const hit = (window.__bargeIn || []).length > before ? window.__bargeIn.at(-1) : null;
    const peak = trace.reduce((top, item) => Math.max(top, item.maxRms || 0), 0);
    const result = { ducked: Boolean(hit), report: hit, peakRms: Number(peak.toFixed(4)),
      threshold: trace.at(-1)?.threshold ?? null, samples: trace.length };
    window.__bargeInTest = { result, trace };
    say(hit
      ? "Mikrofonun çalışıyor: konuşunca seni duydu ve sesi kıstı."
      : "Seni duyamadım. Ses seçeneklerinden mikrofon hassasiyetini “Çok” yap ve yeniden dene.");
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
        ? (d.heard ? "Seni duyuyorum" : d.rms > d.threshold ? "Ses geliyor" : "Mikrofon açık, sessiz")
        : "Mikrofon kapalı";
    }, 250);
  }

  window.roomMic = {
    get diag() { return diagnostics(); },
    get listening() { return Boolean(capture?.started || capture?.mode === "sample" && capture.stream); },
    // Bu oyuncu şu an gerçekten konuşuyor; nefes ve gürültü sayılmaz.
    get speaking() { return Boolean(capture?.floorTaken && capture.phase === "listening"); },
    get recording() { return Boolean(capture); },
    // Sözü kim yazıya çeviriyor: ekranda yazmaz, teşhis içindir.
    get engine() { return !capture ? null : capture.recorder ? "server" : capture.local ? "device" : "browser"; },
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
    clearDraft() { staged = null; renderDmOnly(); },
    /* "Yalnız DM" düğmesinin durumu; `draftDmOnly` yazı kutusundaki sözünkidir. */
    get dmOnly() { return dmOnly; },
    get draftDmOnly() { return dmOnly || Boolean(draftDmOnly && editor.value); },
    dmSince,
    privateFor(text) { return Boolean(text === staged?.text && staged.dmOnly); },
    /* Özel söz gönderilemedi, metni kutuda duruyor: düğme kapansa da özel kalır. */
    holdDraft() { draftDmOnly = true; renderDmOnly(); },
    showDmOnly(shared) { dmShared = shared; renderDmOnly(); },
    setRoom(nextContext, connected, nextSeat) {
      seat = nextSeat;
      const moved = context !== nextContext;
      if (moved) {
        dropAsk();
        if (context !== null) editor.value = "";
        staged = null;
        draftDmOnly = false;
        context = nextContext;
        if (context) readDmOnly();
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
