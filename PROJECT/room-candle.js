/* Lobide ve karakter ekranında duran dört kollu şamdan: masadaki her kişi için bir mum yanar (body data-lit, room-lobby.js).
   Yanan mum ağır ağır erir, ışığı odaya vurur.
   Bronz tek resimdir (art/candelabrum.webp, tools/render_candelabrum.py); mum ve alev burada çizilir.
   Yalnız süs. Saniyede en çok 30 kare; sekme gizliyken, lobi kapalıyken ve reduced-motion'da durur. */
(function () {
  const WIDE = 290, TALL = 510, FRAME_MS = 33, THICK = 10;
  const FULL = 96, STUB = 34, BURN_MS = 50 * 60 * 1000;   // elli dakikada yarısından çoğu erir

  /* Mumlar, yanma sırasıyla: yatay yeri, mumluğun ağzı (resimdeki yeri), boy payı ve alevin kendi zamanı. */
  const CANDLES = [[92, 148, .92, 0], [198, 148, .86, 11], [29, 203, .92, 23], [261, 203, .96, 37]];

  /* Mumun boyu: başta hızlı değil, hep aynı ağırlıkta kısalır ve dibe varmadan durur. */
  const height = passed => FULL - (FULL - STUB) * Math.min(1, Math.max(0, passed) / BURN_MS);

  /* Alevin esintisi: birbirine karışan üç yavaş dalga ve arada bir kısa çırpınma. -1 ile 1 arası. */
  function breath(t) {
    const flutter = Math.max(0, Math.sin(t * .23) - .93) * 9 * Math.sin(t * 17);
    return Math.max(-1, Math.min(1, .45 * Math.sin(t * 1.3) + .25 * Math.sin(t * 2.9 + 1) + .14 * Math.sin(t * 6.1 + 2) + flutter));
  }

  /* Kaç mum yanar: masadaki kişi sayısı, en çok mum sayısı kadar. */
  const burning = people => Math.min(CANDLES.length, Math.max(0, Math.floor(Number(people) || 0)));

  window.roomCandleMath = { height, burning, breath, CANDLES, FULL, STUB, BURN_MS };
  if (typeof document === "undefined") return;

  const canvas = document.getElementById("candle"), glow = document.getElementById("candle-glow");
  const ctx = canvas?.getContext?.("2d");
  if (!ctx) return;
  const calm = window.matchMedia("(prefers-reduced-motion: reduce)");
  const scale = Math.min(2, window.devicePixelRatio || 1);
  canvas.width = WIDE * scale;
  canvas.height = TALL * scale;
  // Her mumun yandığı an ve alevinin o anki gücü (0 sönük, 1 tam).
  const lit = CANDLES.map(() => 0), power = CANDLES.map(() => 0);
  let frame = 0, last = 0;
  const metal = new Image();
  metal.src = "/art/candelabrum.webp";
  metal.addEventListener("load", () => { if (calm.matches) wake(); });

  /* Bir mum: ``foot`` mumluğun ağzı, ``top`` erimiş tepesi. */
  function wax(x, foot, top, light) {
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
    ctx.fillStyle = `rgba(14, 10, 8, ${(.5 * (1 - light)).toFixed(3)})`;
    ctx.fillRect(left, top - 4, THICK * 2, foot - top + 10);
    // Alevin yakınında mum içten ışır, dibe doğru koyulaşır.
    ctx.globalAlpha = light;
    const warm = ctx.createLinearGradient(0, top, 0, Math.max(top + 30, foot));
    warm.addColorStop(0, "rgba(255, 196, 112, .85)"); warm.addColorStop(.4, "rgba(236, 138, 58, .28)"); warm.addColorStop(1, "rgba(20, 12, 7, .5)");
    ctx.fillStyle = warm;
    ctx.fillRect(left, top - 4, THICK * 2, foot - top + 10);
    ctx.restore();
    // Akmış mum damlaları.
    ctx.fillStyle = `rgba(232, 204, 160, ${(.14 + .36 * light).toFixed(3)})`;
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

  function flame(x, top, t, light) {
    const sway = breath(t), foot = top - 3, tall = (43 + sway * 3.5) * light, lean = sway * 4.6;
    ctx.strokeStyle = "#1A100A"; ctx.lineWidth = 1.7; ctx.lineCap = "round";
    ctx.beginPath(); ctx.moveTo(x, top + 2); ctx.quadraticCurveTo(x, top - 4, x + 1, top - 9); ctx.stroke();
    if (light < .02) return;
    ctx.globalAlpha = light;
    ctx.globalCompositeOperation = "lighter";
    const halo = ctx.createRadialGradient(x, foot - 19, 1, x, foot - 19, 50);
    halo.addColorStop(0, "rgba(255, 176, 84, .4)"); halo.addColorStop(.4, "rgba(240, 130, 48, .13)"); halo.addColorStop(1, "rgba(240, 130, 48, 0)");
    ctx.fillStyle = halo; ctx.fillRect(x - 50, foot - 70, 100, 102);
    ctx.filter = "blur(1.7px)";
    tongue(x, foot, 8.4, tall, lean, [[0, "rgba(70, 110, 220, .34)"], [.2, "rgba(255, 130, 34, .62)"], [.7, "rgba(255, 160, 62, .72)"], [1, "rgba(255, 120, 30, 0)"]]);
    ctx.filter = "blur(.7px)";
    tongue(x, foot - 3, 5.5, tall * .78, lean * .74, [[0, "rgba(255, 170, 80, .2)"], [.3, "rgba(255, 226, 158, .95)"], [.75, "rgba(255, 238, 190, .95)"], [1, "rgba(255, 200, 110, 0)"]]);
    ctx.filter = "none";
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = "source-over";
  }

  function draw(t) {
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    ctx.clearRect(0, 0, WIDE, TALL);
    const count = burning(document.body.dataset.lit), sway = breath(t), now = Date.now();
    CANDLES.forEach((_, i) => {
      const on = i < count;
      if (on && !lit[i]) lit[i] = now;
      power[i] = calm.matches ? Number(on) : Math.min(1, Math.max(0, power[i] + (on ? .04 : -.08)));
    });
    const light = power.reduce((sum, one) => sum + one, 0) / CANDLES.length;
    if (metal.complete && metal.naturalWidth) {
      const tall = WIDE * metal.naturalHeight / metal.naturalWidth;
      ctx.drawImage(metal, 0, TALL - tall, WIDE, tall);
      // Alevler oynadıkça bronzun parıltısı da oynar.
      ctx.globalCompositeOperation = "lighter";
      ctx.globalAlpha = (.2 + sway * .1) * light;
      ctx.drawImage(metal, 0, TALL - tall, WIDE, tall);
      ctx.globalAlpha = 1;
      ctx.globalCompositeOperation = "source-over";
    }
    CANDLES.forEach(([x, foot, size, late], i) => {
      const top = foot - height(lit[i] ? now - lit[i] : 0) * size;
      wax(x, foot, top, power[i]);
      flame(x, top, t + late, power[i]);
    });
    if (glow) {
      glow.style.opacity = light ? ((.82 + sway * .13) * (.35 + .65 * light)).toFixed(3) : "0";
      glow.style.transform = `translate(${(sway * 5).toFixed(1)}px, 0)`;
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
  new MutationObserver(wake).observe(document.body, { attributes: true, attributeFilter: ["class", "data-lit"] });
  document.addEventListener("visibilitychange", wake);
  calm.addEventListener("change", wake);
  wake();
})();
