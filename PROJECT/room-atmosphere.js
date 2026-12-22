/* Sahne havası: resmin üstünde ağır ağır akan yağmur, kar, köz, kül ve ışık tozu.
   Yalnız süs: bilgi taşımaz. Yarı çözünürlükte, saniyede en çok 30 kare çizilir; sekme gizliyken,
   ekranda görünmezken, zar penceresi açıkken ve reduced-motion'da durur. İmleç, parçacıkları hafifçe iter. */
(function () {
  // n: parçacık sayısı, vx/vy: px/sn, r: yarıçap, sway: yana salınım, len: çizgi boyu (yağmur), glow: parlama.
  const KINDS = {
    alley: { color: "178,196,214", n: 70, vx: -60, vy: 620, r: .8, len: 18, alpha: .3 },
    korvath: { color: "178,196,214", n: 34, vx: -40, vy: 560, r: .7, len: 14, alpha: .22 },
    hrafnvik: { color: "236,242,250", n: 70, vx: -26, vy: 42, r: 1.7, sway: 16, alpha: .7 },
    lethariel: { color: "206,226,142", n: 34, vx: 5, vy: -7, r: 1.7, sway: 22, alpha: .75, glow: true },
    astravel: { color: "176,206,255", n: 52, vx: 4, vy: -5, r: 1.2, sway: 8, alpha: .85, glow: true },
    marhaal: { color: "255,176,96", n: 46, vx: 26, vy: -34, r: 1.5, sway: 14, alpha: .8, glow: true },
    hollowspire: { color: "176,168,160", n: 64, vx: 58, vy: 20, r: 1.8, sway: 10, alpha: .5 },
    "kale-rain": { color: "178,196,214", n: 80, vx: -90, vy: 640, r: .7, len: 20, alpha: .26 },
    "kale-wind": { color: "178,196,214", n: 90, vx: -520, vy: 460, r: .7, len: 16, alpha: .24 },
    "kale-ember": { color: "242,138,72", n: 30, vx: 6, vy: -26, r: 1.3, sway: 18, alpha: .75, glow: true },
    "kale-dust": { color: "214,196,168", n: 34, vx: 5, vy: 4, r: 1.1, sway: 9, alpha: .4 },
    ember: { color: "242,138,72", n: 40, vx: 5, vy: -30, r: 1.5, sway: 18, alpha: .8, glow: true },
  };
  const FRAME_MS = 33;
  const SCALE = .5;

  /* Parçacığı dt saniye ilerletir; ekrandan çıkan öbür kenardan girer. */
  function drift(p, kind, dt, width, height) {
    p.t += dt;
    p.px *= Math.exp(-2.4 * dt);
    p.py *= Math.exp(-2.4 * dt);
    p.x += (kind.vx * p.k + Math.sin(p.t * p.f) * (kind.sway || 0) + p.px) * dt;
    p.y += (kind.vy * p.k + p.py) * dt;
    const pad = 24;
    if (p.x < -pad) p.x = width + pad; else if (p.x > width + pad) p.x = -pad;
    if (p.y < -pad) p.y = height + pad; else if (p.y > height + pad) p.y = -pad;
    return p;
  }

  function create(canvas) {
    const ctx = canvas?.getContext?.("2d");
    if (!ctx) return { set() {} };
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)");
    let kind = null, name = "", particles = [], width = 0, height = 0, frame = 0, last = 0, onScreen = true;

    function seed() {
      const share = Math.min(1, (width * height) / 900000);
      particles = Array.from({ length: Math.round(kind.n * Math.max(.35, share)) }, () => ({
        x: Math.random() * width, y: Math.random() * height, k: .5 + Math.random(), f: .4 + Math.random() * .9,
        t: Math.random() * 9, px: 0, py: 0,
      }));
    }
    function fit() {
      width = canvas.clientWidth;
      height = canvas.clientHeight;
      canvas.width = Math.round(width * SCALE);
      canvas.height = Math.round(height * SCALE);
      if (kind) seed();
    }
    const awake = () => kind && onScreen && width && !document.hidden && !calm.matches
      && !document.querySelector("#dice-stage:not([hidden])");

    function draw() {
      ctx.setTransform(SCALE, 0, 0, SCALE, 0, 0);
      ctx.clearRect(0, 0, width, height);
      ctx.fillStyle = ctx.strokeStyle = "rgb(" + kind.color + ")";
      for (const p of particles) {
        const twinkle = kind.glow ? .45 + .55 * Math.abs(Math.sin(p.t * p.f)) : 1;
        ctx.globalAlpha = kind.alpha * twinkle * Math.min(1, p.k);
        if (kind.len) {
          ctx.lineWidth = kind.r * 2 * p.k;
          ctx.beginPath();
          ctx.moveTo(p.x, p.y);
          ctx.lineTo(p.x - kind.vx / kind.vy * kind.len * p.k, p.y - kind.len * p.k);
          ctx.stroke();
          continue;
        }
        const radius = kind.r * (.6 + p.k * .8);
        ctx.beginPath(); ctx.arc(p.x, p.y, radius, 0, 7); ctx.fill();
        if (kind.glow) { ctx.globalAlpha *= .16; ctx.beginPath(); ctx.arc(p.x, p.y, radius * 3.6, 0, 7); ctx.fill(); }
      }
      ctx.globalAlpha = 1;
    }
    function tick(now) {
      frame = 0;
      if (!awake()) return;
      frame = requestAnimationFrame(tick);
      if (now - last < FRAME_MS) return;
      const dt = Math.min(.1, (now - last) / 1000);
      last = now;
      for (const p of particles) drift(p, kind, dt, width, height);
      draw();
    }
    function wake() {
      canvas.classList.toggle("is-awake", Boolean(awake()));
      if (!frame && awake()) { last = performance.now(); frame = requestAnimationFrame(tick); }
    }

    new ResizeObserver(() => { fit(); wake(); }).observe(canvas);
    new IntersectionObserver(entries => { onScreen = entries.at(-1).isIntersecting; wake(); }).observe(canvas);
    document.addEventListener("visibilitychange", wake);
    calm.addEventListener("change", wake);
    const dice = document.getElementById("dice-stage");
    if (dice) new MutationObserver(wake).observe(dice, { attributes: true, attributeFilter: ["hidden"] });
    window.addEventListener("pointermove", event => {
      if (!frame || event.pointerType === "touch") return;
      const box = canvas.getBoundingClientRect();
      const x = event.clientX - box.left, y = event.clientY - box.top;
      for (const p of particles) {
        const dx = p.x - x, dy = p.y - y, far = Math.hypot(dx, dy);
        if (far > 130 || far < 1) continue;
        const push = (1 - far / 130) * 60;
        p.px += dx / far * push;
        p.py += dy / far * push;
      }
    }, { passive: true });

    return {
      set(next) {
        const wanted = KINDS[next] ? next : "ember";
        if (wanted === name) return;
        name = wanted;
        kind = KINDS[name];
        if (width) seed();
        wake();
      },
    };
  }

  window.roomAtmosphere = { create, drift, KINDS };
})();
