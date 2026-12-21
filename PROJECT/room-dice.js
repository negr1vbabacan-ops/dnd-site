/* Sinematik zar (görsel katman). Sonucu her zaman sunucu belirler: oyuncu zarı
   sürükleyip bırakınca asıl istek gider, zar yalnızca o cevabın sayısına iner.
   Hareket (sürükleme, fırlatma, dönme) sonucu hiçbir biçimde etkilemez.
   Gizli veri yok: ekrana yalnız oyuncunun kendi zarı ve cevabın metni gelir. */
(function () {
  const FLIGHT_MS = 1300;   // en az bu kadar havada kalır, istek daha geç dönerse döner
  const SETTLE_MS = 460;
  const LINGER_MS = 2600;   // sonuç göründükten sonra kendiliğinden kapanma
  const MIN_FLING = 380;    // px/sn: bundan yavaş bırakış "dokunuş" sayılır, varsayılan fırlatış

  /* Son 120 ms'lik imleç örneklerinden hız (px/sn). Örnekler: {x, y, t}. */
  function flingFrom(samples) {
    const last = samples[samples.length - 1];
    if (!last) return { vx: 0, vy: 0, speed: 0 };
    const recent = samples.filter(sample => last.t - sample.t <= 120);
    const first = recent[0];
    const dt = (last.t - first.t) / 1000;
    if (recent.length < 2 || dt <= 0) return { vx: 0, vy: 0, speed: 0 };
    const vx = (last.x - first.x) / dt;
    const vy = (last.y - first.y) / dt;
    return { vx, vy, speed: Math.hypot(vx, vy) };
  }

  /* Dokunuşa ve yavaş bırakışa makul, hep aynı yönde değil ama sabit güçte bir fırlatış verir. */
  function launchVelocity(fling, random = Math.random) {
    if (fling.speed >= MIN_FLING) {
      const scale = Math.min(1, 2400 / fling.speed);
      return { vx: fling.vx * scale, vy: fling.vy * scale };
    }
    const angle = -Math.PI / 2 + (random() - .5) * 1.4;
    const speed = 1100 + random() * 500;
    return { vx: Math.cos(angle) * speed, vy: Math.sin(angle) * speed };
  }

  /* Cevabı ekranda gösterilecek parçalara çevirir. Hesap sunucunundur; burada yalnız biçim var. */
  function describeRoll(kind, outcome) {
    const roll = outcome?.roll && typeof outcome.roll === "object" ? outcome.roll : null;
    if (kind === "attack") {
      const hit = outcome?.cue === "impact";
      return { face: hit ? "✦" : "×", line: outcome?.text || "", verdict: hit ? "İsabet" : "Iska", tone: hit ? "good" : "bad", natural: null };
    }
    if (!roll || !Number.isInteger(roll.die)) {
      const ok = outcome?.success;
      return { face: ok ? "✦" : "×", line: outcome?.message || outcome?.text || "", verdict: ok ? "Başarı" : "Başarısız", tone: ok ? "good" : "bad", natural: null };
    }
    const modifier = Number.isInteger(roll.modifier) ? roll.modifier : 0;
    const total = Number.isInteger(roll.total) ? roll.total : roll.die + modifier;
    const sign = modifier < 0 ? " − " : " + ";
    let line = roll.die + sign + Math.abs(modifier) + " = " + total;
    if (Number.isInteger(roll.dc)) line += " · Zorluk " + roll.dc;
    const success = outcome?.success;
    return {
      face: String(roll.die), line, verdict: success ? "Başarı" : "Başarısız", tone: success ? "good" : "bad",
      natural: roll.die === 20 ? "Doğal 20" : roll.die === 1 ? "Doğal 1" : null,
    };
  }

  /* Duvara çarpınca yansıyan, sürtünmeyle yavaşlayan tek adım. Saf fonksiyon. */
  function step(body, dt, bounds) {
    const drag = Math.exp(-1.7 * dt);
    let { x, y, vx, vy, angle, spin } = body;
    x += vx * dt; y += vy * dt;
    vx *= drag; vy *= drag; spin *= Math.exp(-1.2 * dt);
    angle += spin * dt;
    if (x < bounds.minX) { x = bounds.minX; vx = Math.abs(vx) * .72; spin = -spin * .8; }
    if (x > bounds.maxX) { x = bounds.maxX; vx = -Math.abs(vx) * .72; spin = -spin * .8; }
    if (y < bounds.minY) { y = bounds.minY; vy = Math.abs(vy) * .72; spin = -spin * .8; }
    if (y > bounds.maxY) { y = bounds.maxY; vy = -Math.abs(vy) * .72; spin = -spin * .8; }
    return { x, y, vx, vy, angle, spin };
  }

  const ease = t => 1 - Math.pow(1 - Math.min(1, Math.max(0, t)), 3);

  function createDice(doc = document, win = window) {
    const byId = id => doc.getElementById(id);
    const stage = byId("dice-stage");
    if (!stage) return { offer: async () => null, isOpen: () => false, close() {} };
    const die = byId("dice-die");
    const face = byId("dice-face");
    const shadow = byId("dice-shadow");
    const title = byId("dice-title");
    const hint = byId("dice-hint");
    const result = byId("dice-result");
    const verdict = byId("dice-verdict");
    const line = byId("dice-line");
    const throwButton = byId("dice-throw");
    const closeButton = byId("dice-close");
    const reduced = () => Boolean(win.matchMedia?.("(prefers-reduced-motion: reduce)").matches);

    let phase = "closed";            // closed | idle | dragging | flying | settled
    let session = null;
    let body = null;
    let frame = 0;
    let lingerTimer = 0;
    let samples = [];
    let grab = { x: 0, y: 0 };
    let opener = null;

    const size = () => die.getBoundingClientRect().width || 120;
    const center = () => ({ x: win.innerWidth / 2, y: win.innerHeight * .46 });
    const bounds = () => {
      const half = size() / 2 + 10;
      return { minX: half, maxX: win.innerWidth - half, minY: half + 40, maxY: win.innerHeight - half - 70 };
    };

    function place(next) {
      body = next;
      const half = size() / 2;
      // Perspektifli devrilme: düz SVG yüzü üç eksende döndürerek zar gibi görünür.
      const tilt = Math.sin(next.angle * 2.1) * 38;
      die.style.transform = "translate3d(" + (next.x - half) + "px," + (next.y - half) + "px,0) perspective(700px) rotateX(" + tilt
        + "deg) rotateY(" + (Math.cos(next.angle * 1.3) * 34) + "deg) rotateZ(" + next.angle + "rad)";
      shadow.style.transform = "translate3d(" + (next.x - half) + "px," + (next.y + half * .9) + "px,0) scale(" +
        (.8 + Math.abs(Math.sin(next.angle)) * .25) + ")";
    }

    function setPhase(next) {
      phase = next;
      stage.dataset.phase = next;
    }

    function finish() {
      cancelAnimationFrame(frame);
      clearTimeout(lingerTimer);
      frame = 0;
      watch(false);
      activePointer = null;
      setPhase("closed");
      stage.hidden = true;
      die.style.transform = "";
      shadow.style.transform = "";
      const done = session?.done;
      session = null;
      try { opener?.focus?.({ preventScroll: true }); } catch { /* Odak taşınamadı. */ }
      opener = null;
      done?.();
    }

    function show(outcome) {
      const info = describeRoll(session.kind, outcome);
      face.textContent = info.face;
      verdict.textContent = info.natural ? info.natural + " · " + info.verdict : info.verdict;
      line.textContent = info.line;
      result.dataset.tone = info.tone;
      result.hidden = false;
      stage.classList.add("landed");
      setPhase("settled");
      hint.textContent = "";
      throwButton.hidden = true;
      closeButton.textContent = "Kapat";
      clearTimeout(lingerTimer);
      lingerTimer = setTimeout(finish, LINGER_MS);
    }

    function fly(startedAt) {
      let last = startedAt;
      let ready = false;
      let outcome;
      let failed = false;
      session.promise.then(value => { ready = true; outcome = value; }, () => { failed = true; });
      let settleFrom = null;
      const home = center();
      const loop = now => {
        if (phase !== "flying") return;
        const dt = Math.min(.05, (now - last) / 1000);
        last = now;
        const elapsed = now - startedAt;
        if (failed || (ready && outcome == null)) { finish(); return; }
        if (settleFrom === null) {
          let next = step(body, dt, bounds());
          // Süre dolmuşsa ve cevap yoksa zar merkeze doğru yavaşça döner.
          if (elapsed > FLIGHT_MS) {
            next = { ...next, x: next.x + (home.x - next.x) * Math.min(1, dt * 4), y: next.y + (home.y - next.y) * Math.min(1, dt * 4) };
          }
          place(next);
          if (Math.floor(elapsed / 70) !== Math.floor((elapsed - dt * 1000) / 70)) {
            face.textContent = String(1 + Math.floor(Math.random() * 20));
          }
          if (elapsed >= FLIGHT_MS && ready) settleFrom = { at: now, from: { ...body } };
        } else {
          const t = (now - settleFrom.at) / SETTLE_MS;
          const k = ease(t);
          const turns = Math.round(settleFrom.from.angle / (Math.PI * 2)) * Math.PI * 2;
          place({
            ...settleFrom.from,
            x: settleFrom.from.x + (home.x - settleFrom.from.x) * k,
            y: settleFrom.from.y + (home.y - settleFrom.from.y) * k,
            angle: settleFrom.from.angle + (turns - settleFrom.from.angle) * k,
          });
          if (t >= 1) {
            show(outcome);
            place({ ...body, x: home.x, y: home.y, angle: 0, vx: 0, vy: 0, spin: 0 });
            return;
          }
        }
        frame = requestAnimationFrame(loop);
      };
      frame = requestAnimationFrame(loop);
    }

    function launch(velocity) {
      if (phase !== "idle" && phase !== "dragging") return;
      setPhase("flying");
      hint.textContent = "";
      throwButton.hidden = true;
      closeButton.textContent = "Gizle";
      const start = body || { ...center(), vx: 0, vy: 0, angle: 0, spin: 0 };
      // Gerçek istek hareketten bağımsız olarak şimdi gider; sonuç yalnız göstermeye iner.
      session.promise = Promise.resolve().then(session.run);
      if (reduced()) {
        face.textContent = "…";
        place({ ...start, ...center(), vx: 0, vy: 0, angle: 0, spin: 0 });
        session.promise.then(outcome => { if (phase === "flying") (outcome == null ? finish() : show(outcome)); }, finish);
        return;
      }
      const spin = (velocity.vx >= 0 ? 1 : -1) * (9 + Math.min(14, Math.hypot(velocity.vx, velocity.vy) / 120));
      body = { ...start, vx: velocity.vx, vy: velocity.vy, spin };
      fly(performance.now());
    }

    /* Fare, kalem ve parmak aynı yoldan gider (pointer olayları). Sürükleme başlayınca
       move/up dinleyicileri pencereye bağlanır: imleç zarın dışına çıksa, zar küçük ya da
       tarayıcı yakalamayı vermese bile bırakış kaçmaz. Düğmenin kendi sürükle-bırak ve
       metin seçimi davranışı kapatılır. */
    let activePointer = null;
    function watch(on) {
      const method = on ? "addEventListener" : "removeEventListener";
      win[method]("pointermove", onPointerMove);
      win[method]("pointerup", onPointerUp);
      win[method]("pointercancel", onPointerCancel);
    }
    function onPointerDown(event) {
      if (phase !== "idle" || (event.button !== undefined && event.button > 0)) return;
      if (event.isPrimary === false) return;
      event.preventDefault();
      try { die.setPointerCapture?.(event.pointerId); } catch { /* Yakalama yoksa pencere dinleyicisi yeter. */ }
      activePointer = event.pointerId;
      const rect = die.getBoundingClientRect();
      grab = { x: event.clientX - (rect.left + rect.width / 2), y: event.clientY - (rect.top + rect.height / 2) };
      samples = [{ x: event.clientX, y: event.clientY, t: event.timeStamp }];
      setPhase("dragging");
      watch(true);
    }
    function mine(event) { return activePointer === null || event.pointerId === undefined || event.pointerId === activePointer; }
    function onPointerMove(event) {
      if (phase !== "dragging" || !mine(event)) return;
      samples.push({ x: event.clientX, y: event.clientY, t: event.timeStamp });
      if (samples.length > 24) samples.shift();
      const next = {
        x: Math.min(win.innerWidth - 30, Math.max(30, event.clientX - grab.x)),
        y: Math.min(win.innerHeight - 30, Math.max(30, event.clientY - grab.y)),
        vx: 0, vy: 0, angle: (body?.angle || 0) + .06, spin: 0,
      };
      place(next);
    }
    function onPointerUp(event) {
      if (phase !== "dragging" || !mine(event)) return;
      watch(false);
      activePointer = null;
      samples.push({ x: event.clientX, y: event.clientY, t: event.timeStamp });
      const velocity = launchVelocity(flingFrom(samples));
      launch(velocity);
    }
    function onPointerCancel(event) {
      if (!mine(event)) return;
      watch(false);
      activePointer = null;
      if (phase === "dragging") { setPhase("idle"); place({ ...center(), vx: 0, vy: 0, angle: 0, spin: 0 }); }
    }

    die.draggable = false;
    die.addEventListener("dragstart", event => event.preventDefault());
    die.addEventListener("pointerdown", onPointerDown);
    die.addEventListener("lostpointercapture", event => { if (phase === "dragging" && mine(event) && !event.buttons) onPointerCancel(event); });
    die.addEventListener("keydown", event => {
      if (phase === "idle" && (event.key === "Enter" || event.key === " ")) {
        event.preventDefault();
        launch(launchVelocity({ speed: 0 }));
      }
    });
    throwButton.addEventListener("click", () => launch(launchVelocity({ speed: 0 })));
    closeButton.addEventListener("click", () => close());
    stage.addEventListener("click", event => {
      if (event.target === stage || event.target.classList?.contains("dice-veil")) close();
    });
    doc.addEventListener("keydown", event => {
      if (phase === "closed") return;
      if (event.key === "Escape") { event.preventDefault(); close(); }
    });

    /* Zar penceresini kapatır. Zar henüz atılmadıysa istek hiç gitmez (oyuncu
       paneldeki düğmeyle yine atabilir); atıldıysa istek arkada biter ve sonuç
       her zamanki metin alanlarında görünür. */
    function close() {
      if (phase === "closed") return;
      const thrown = phase === "flying" || phase === "settled";
      if (session && !thrown) session.cancelled = true;
      finish();
    }

    /* kind: "attack" | "adventure" | "rules". run: asıl isteği yapan ve cevabı döndüren
       işlev (hata olursa null). Döndürdüğü söz, pencere kapanınca çözülür. */
    function offer({ kind, title: heading, hint: sub, run, opener: from }) {
      if (phase !== "closed") return Promise.resolve(null);
      return new Promise(resolve => {
        session = { kind, run, done: () => resolve(session === null ? true : true), cancelled: false };
        opener = from || doc.activeElement;
        title.textContent = heading || "DM bir zar istiyor";
        hint.textContent = sub || (reduced() ? "Zarı atmak için düğmeye bas." : "Zarı sürükleyip fırlat.");
        result.hidden = true;
        result.dataset.tone = "";
        stage.classList.remove("landed");
        face.textContent = "20";
        throwButton.hidden = false;
        closeButton.textContent = "Şimdi değil";
        stage.hidden = false;
        setPhase("idle");
        place({ ...center(), vx: 0, vy: 0, angle: 0, spin: 0 });
        (reduced() ? throwButton : die).focus?.({ preventScroll: true });
      });
    }

    return { offer, close, isOpen: () => phase !== "closed", phase: () => phase };
  }

  window.createDice = createDice;
  window.roomDiceMath = { flingFrom, launchVelocity, describeRoll, step };
})();
