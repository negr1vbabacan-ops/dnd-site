/* Lobide ve karakter ekranında yanan mum: sayfa açık kaldıkça ağır ağır erir, ışığı odaya vurur.
   Yalnız süs. Saniyede en çok 30 kare; sekme gizliyken, lobi kapalıyken ve reduced-motion'da durur. */
(function () {
  const WIDE = 150, TALL = 420, FRAME_MS = 33;
  const FULL = 250, STUB = 110, BURN_MS = 50 * 60 * 1000;   // elli dakikada yarısından çoğu erir

  /* Mumun boyu: başta hızlı değil, hep aynı ağırlıkta kısalır ve dibe varmadan durur. */
  const height = passed => FULL - (FULL - STUB) * Math.min(1, Math.max(0, passed) / BURN_MS);

  /* Alevin esintisi: birbirine karışan üç yavaş dalga ve arada bir kısa çırpınma. -1 ile 1 arası. */
  function breath(t) {
    const flutter = Math.max(0, Math.sin(t * .23) - .93) * 9 * Math.sin(t * 17);
    return Math.max(-1, Math.min(1, .45 * Math.sin(t * 1.3) + .25 * Math.sin(t * 2.9 + 1) + .14 * Math.sin(t * 6.1 + 2) + flutter));
  }

  window.roomCandleMath = { height, breath, FULL, STUB, BURN_MS };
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

  function wax(top) {
    const left = WIDE / 2 - 29, right = WIDE / 2 + 29;
    const side = ctx.createLinearGradient(left, 0, right, 0);
    side.addColorStop(0, "#3B2A1C"); side.addColorStop(.3, "#A98A62"); side.addColorStop(.52, "#CDB085"); side.addColorStop(.78, "#7C6041"); side.addColorStop(1, "#2B1E14");
    ctx.fillStyle = side;
    ctx.beginPath();
    ctx.moveTo(left, TALL);
    ctx.lineTo(left, top + 5);
    ctx.bezierCurveTo(left + 5, top - 5, left + 15, top + 3, WIDE / 2 - 6, top + 1);
    ctx.bezierCurveTo(WIDE / 2 + 12, top + 1, right - 9, top - 6, right, top + 9);
    ctx.lineTo(right, TALL);
    ctx.fill();
    // Akmış mum damlaları.
    for (const [x, long, thick] of [[-24, 74, 7], [-9, 38, 5], [15, 98, 7], [25, 52, 6]]) {
      ctx.beginPath();
      ctx.roundRect(WIDE / 2 + x - thick / 2, top + 4, thick, long, thick / 2);
      ctx.fillStyle = "rgba(226, 200, 158, .34)";
      ctx.fill();
    }
    // Alevin yakınında mum içten ışır, dibe doğru karanlığa gömülür.
    const warm = ctx.createLinearGradient(0, top, 0, top + 130);
    warm.addColorStop(0, "rgba(255, 190, 104, .78)"); warm.addColorStop(.35, "rgba(236, 138, 58, .3)"); warm.addColorStop(1, "rgba(236, 138, 58, 0)");
    ctx.globalCompositeOperation = "source-atop";
    ctx.fillStyle = warm;
    ctx.fillRect(0, top - 8, WIDE, 140);
    const dark = ctx.createLinearGradient(0, top + 60, 0, TALL);
    dark.addColorStop(0, "rgba(10, 8, 6, 0)"); dark.addColorStop(1, "rgba(10, 8, 6, .86)");
    ctx.fillStyle = dark;
    ctx.fillRect(0, top + 60, WIDE, TALL);
    ctx.globalCompositeOperation = "source-over";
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

  function draw(t) {
    const top = TALL - height(Date.now() - lit), sway = breath(t), x = WIDE / 2, foot = top - 5;
    const tall = 66 + sway * 5, lean = sway * 7;
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    ctx.clearRect(0, 0, WIDE, TALL);
    wax(top);
    ctx.strokeStyle = "#1A100A"; ctx.lineWidth = 2.6; ctx.lineCap = "round";
    ctx.beginPath(); ctx.moveTo(x, top + 3); ctx.quadraticCurveTo(x, top - 7, x + 2, top - 14); ctx.stroke();
    ctx.globalCompositeOperation = "lighter";
    const halo = ctx.createRadialGradient(x, foot - 30, 2, x, foot - 30, 74);
    halo.addColorStop(0, "rgba(255, 176, 84, .42)"); halo.addColorStop(.4, "rgba(240, 130, 48, .14)"); halo.addColorStop(1, "rgba(240, 130, 48, 0)");
    ctx.fillStyle = halo; ctx.fillRect(0, foot - 110, WIDE, 160);
    ctx.filter = "blur(2.4px)";
    tongue(x, foot, 13, tall, lean, [[0, "rgba(70, 110, 220, .34)"], [.2, "rgba(255, 130, 34, .62)"], [.7, "rgba(255, 160, 62, .72)"], [1, "rgba(255, 120, 30, 0)"]]);
    ctx.filter = "blur(1px)";
    tongue(x, foot - 5, 8.5, tall * .78, lean * .74, [[0, "rgba(255, 170, 80, .2)"], [.3, "rgba(255, 226, 158, .95)"], [.75, "rgba(255, 238, 190, .95)"], [1, "rgba(255, 200, 110, 0)"]]);
    ctx.filter = "none";
    ctx.globalCompositeOperation = "source-over";
    if (glow) {
      glow.style.opacity = (.82 + sway * .13).toFixed(3);
      glow.style.transform = `translate(${(lean * .8).toFixed(1)}px, ${(FULL - (TALL - top)).toFixed(0)}px)`;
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
