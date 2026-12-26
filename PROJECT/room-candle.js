/* Lobide ve karakter ekranında yanan üç kollu şamdan: mumlar sayfa açık kaldıkça ağır ağır erir, ışığı odaya vurur.
   Bronz tek resimdir (art/candelabrum.webp, tools/render_candelabrum.py); mum ve alev burada çizilir.
   Yalnız süs. Saniyede en çok 30 kare; sekme gizliyken, lobi kapalıyken ve reduced-motion'da durur. */
(function () {
  const WIDE = 290, TALL = 510, FRAME_MS = 33, THICK = 10;
  const FULL = 96, STUB = 34, BURN_MS = 50 * 60 * 1000;   // elli dakikada yarısından çoğu erir

  /* Mumlar: yatay yeri, mumluğun ağzı (resimdeki yeri), boy payı ve alevin kendi zamanı. */
  const CANDLES = [[29, 203, .92, 11], [145, 171, 1, 0], [261, 203, .84, 23]];

  /* Mumun boyu: başta hızlı değil, hep aynı ağırlıkta kısalır ve dibe varmadan durur. */
  const height = passed => FULL - (FULL - STUB) * Math.min(1, Math.max(0, passed) / BURN_MS);

  /* Alevin esintisi: birbirine karışan üç yavaş dalga ve arada bir kısa çırpınma. -1 ile 1 arası. */
  function breath(t) {
    const flutter = Math.max(0, Math.sin(t * .23) - .93) * 9 * Math.sin(t * 17);
    return Math.max(-1, Math.min(1, .45 * Math.sin(t * 1.3) + .25 * Math.sin(t * 2.9 + 1) + .14 * Math.sin(t * 6.1 + 2) + flutter));
  }

  window.roomCandleMath = { height, breath, CANDLES, FULL, STUB, BURN_MS };
  if (typeof document === "undefined") return;

  const canvas = document.getElementById("candle"), glow = document.getElementById("candle-glow");
  const ctx = canvas?.getContext?.("2d");
  if (!ctx) return;
  const calm = window.matchMedia("(prefers-reduced-motion: reduce)");
  const scale = Math.min(2, window.devicePixelRatio || 1);
  canvas.width = WIDE * scale;
  canvas.height = TALL * scale;
  const lit = Date.now();
  let frame = 0, last = 0;
  const metal = new Image();
  metal.src = "/art/candelabrum.webp";
  metal.addEventListener("load", () => { if (calm.matches) wake(); });

  /* Bir mum: ``foot`` mumluğun ağzı, ``top`` erimiş tepesi. */
  function wax(x, foot, top) {
    const left = x - THICK, right = x + THICK;
    const side = ctx.createLinearGradient(left, 0, right, 0);
    side.addColorStop(0, "#3B2A1C"); side.addColorStop(.3, "#A98A62"); side.addColorStop(.52, "#CDB085"); side.addColorStop(.78, "#7C6041"); side.addColorStop(1, "#2B1E14");
    const body = new Path2D();
    body.moveTo(left, foot);
    body.lineTo(left, top + 3);
    body.bezierCurveTo(left + 2, top - 2, left + 5, top + 1, x - 2, top + 1);
    body.bezierCurveTo(x + 4, top + 1, right - 3, top - 3, right, top + 4);
    body.lineTo(right, foot);
    body.ellipse(x, foot, THICK, 3, 0, 0, Math.PI);
    ctx.fillStyle = side;
    ctx.fill(body);
    ctx.save();
    ctx.clip(body);
    // Alevin yakınında mum içten ışır, dibe doğru koyulaşır.
    const warm = ctx.createLinearGradient(0, top, 0, Math.max(top + 30, foot));
    warm.addColorStop(0, "rgba(255, 196, 112, .85)"); warm.addColorStop(.4, "rgba(236, 138, 58, .28)"); warm.addColorStop(1, "rgba(20, 12, 7, .5)");
    ctx.fillStyle = warm;
    ctx.fillRect(left, top - 4, THICK * 2, foot - top + 10);
    ctx.restore();
    // Akmış mum damlaları.
    ctx.fillStyle = "rgba(232, 204, 160, .5)";
    for (const [at, long, thick] of [[-.72, .34, 3.4], [.08, .2, 2.6], [.7, .52, 3.6]]) {
      ctx.beginPath();
      ctx.roundRect(x + at * THICK - thick / 2, top + 2, thick, (foot - top) * long, thick / 2);
      ctx.fill();
    }
  }

  function tongue(x, foot, wide, tall, lean, colors) {
    const fill = ctx.createLinearGradient(0, foot, 0, foot - tall);
    colors.forEach(([at, color]) => fill.addColorStop(at, color));
    ctx.fillStyle = fill;
    ctx.beginPath();
    ctx.moveTo(x, foot);
    ctx.bezierCurveTo(x - wide * 1.15, foot - tall * .06, x - wide * .92, foot - tall * .46, x + lean, foot - tall);
    ctx.bezierCurveTo(x + wide * .92, foot - tall * .46, x + wide * 1.15, foot - tall * .06, x, foot);
    ctx.fill();
  }

  function flame(x, top, t) {
    const sway = breath(t), foot = top - 3, tall = 43 + sway * 3.5, lean = sway * 4.6;
    ctx.strokeStyle = "#1A100A"; ctx.lineWidth = 1.7; ctx.lineCap = "round";
    ctx.beginPath(); ctx.moveTo(x, top + 2); ctx.quadraticCurveTo(x, top - 4, x + 1, top - 9); ctx.stroke();
    ctx.globalCompositeOperation = "lighter";
    const halo = ctx.createRadialGradient(x, foot - 19, 1, x, foot - 19, 50);
    halo.addColorStop(0, "rgba(255, 176, 84, .4)"); halo.addColorStop(.4, "rgba(240, 130, 48, .13)"); halo.addColorStop(1, "rgba(240, 130, 48, 0)");
    ctx.fillStyle = halo; ctx.fillRect(x - 50, foot - 70, 100, 102);
    ctx.filter = "blur(1.7px)";
    tongue(x, foot, 8.4, tall, lean, [[0, "rgba(70, 110, 220, .34)"], [.2, "rgba(255, 130, 34, .62)"], [.7, "rgba(255, 160, 62, .72)"], [1, "rgba(255, 120, 30, 0)"]]);
    ctx.filter = "blur(.7px)";
    tongue(x, foot - 3, 5.5, tall * .78, lean * .74, [[0, "rgba(255, 170, 80, .2)"], [.3, "rgba(255, 226, 158, .95)"], [.75, "rgba(255, 238, 190, .95)"], [1, "rgba(255, 200, 110, 0)"]]);
    ctx.filter = "none";
    ctx.globalCompositeOperation = "source-over";
    return sway;
  }

  function draw(t) {
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    ctx.clearRect(0, 0, WIDE, TALL);
    const left = height(Date.now() - lit), sway = breath(t);
    if (metal.complete && metal.naturalWidth) {
      const tall = WIDE * metal.naturalHeight / metal.naturalWidth;
      ctx.drawImage(metal, 0, TALL - tall, WIDE, tall);
      // Alevler oynadıkça bronzun parıltısı da oynar.
      ctx.globalCompositeOperation = "lighter";
      ctx.globalAlpha = .2 + sway * .1;
      ctx.drawImage(metal, 0, TALL - tall, WIDE, tall);
      ctx.globalAlpha = 1;
      ctx.globalCompositeOperation = "source-over";
    }
    for (const [x, foot, size, late] of CANDLES) {
      wax(x, foot, foot - left * size);
      flame(x, foot - left * size, t + late);
    }
    if (glow) {
      glow.style.opacity = (.82 + sway * .13).toFixed(3);
      glow.style.transform = `translate(${(sway * 5).toFixed(1)}px, ${(FULL - left).toFixed(0)}px)`;
    }
  }

  const awake = () => document.body.classList.contains("in-lobby") && !document.hidden;
  function tick(now) {
    frame = 0;
    if (!awake()) return;
    if (!calm.matches) frame = requestAnimationFrame(tick);
    if (now - last < FRAME_MS && frame) return;
    last = now;
    draw(calm.matches ? 0 : now / 1000);
  }
  const wake = () => { if (!frame && awake()) frame = requestAnimationFrame(tick); };
  new MutationObserver(wake).observe(document.body, { attributes: true, attributeFilter: ["class"] });
  document.addEventListener("visibilitychange", wake);
  calm.addEventListener("change", wake);
  wake();
})();
