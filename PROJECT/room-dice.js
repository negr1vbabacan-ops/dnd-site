/* Sinematik zar (görsel katman). Sonucu her zaman sunucu belirler: oyuncu zarı
   sürükleyip bırakınca asıl istek gider, zar yalnızca o cevabın sayısına iner.
   Hareket (sürükleme, fırlatma, dönme) sonucu hiçbir biçimde etkilemez.
   Gizli veri yok: ekrana yalnız oyuncunun kendi zarı ve cevabın metni gelir.
   Zar gerçek bir 3B d20'dir (ikosahedron): canvas'ta yazılım 3B ile çizilir, harici kütüphane yok. */
(function () {
  const FLIGHT_MS = 1500;   // en az bu kadar yuvarlanır, istek daha geç dönerse döner
  const SETTLE_MS = 720;
  const GRAVITY = 3200;     // px/sn²: ekran piksel dünyasında zarın yere düşüşü
  const BOUNCE = .5;        // her sekmede dikey hızın korunan oranı
  const LINGER_MS = 2600;   // sonuç göründükten sonra kendiliğinden kapanma
  const PART_MS = 460;      // bonuslar tek tek uçar, toplam sayılır
  const MIN_FLING = 380;    // px/sn: bundan yavaş bırakış "dokunuş" sayılır, varsayılan fırlatış

  /* Ağır zar (hayal gücü ekranı): her şey durur, taş bir zar masaya iner, kenarında dengede kalır, sonra devrilir.
     Sonuç yine sunucunundur; ağırlık yalnız sürede, yer çekiminde, seste ve sarsıntıdadır. */
  const LIGHT = { flight: FLIGHT_MS, settle: SETTLE_MS, gravity: GRAVITY, bounce: BOUNCE, part: PART_MS, beat: 0, spin: 1 };
  const HEAVY = { flight: 1900, settle: 2300, gravity: 5200, bounce: .36, part: 640, beat: 750, spin: .7 };
  const EDGE_AT = .43;      // iki yüzün ortası: zar kenarının üstünde
  /* Ağır zarın yerleşmesi: 0 komşu yüz, 1 asıl yüz. Kenara çıkar, titrer, sonra düşer. */
  function teeter(t) {
    if (t < .34) return EDGE_AT * ease(t / .34);
    if (t < .8) return EDGE_AT + Math.sin((t - .34) * 46) * .045 * (1 - (t - .34) / .6);
    return EDGE_AT + (1 - EDGE_AT) * Math.pow(Math.min(1, (t - .8) / .2), 2.4);
  }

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
      const missed = kind === "strike" ? "Yetişemedin" : "Başarısız";
      return { face: ok ? "✦" : "×", line: outcome?.message || outcome?.text || "", verdict: ok ? "Başarı" : missed, tone: ok ? "good" : "bad", natural: null };
    }
    const modifier = Number.isInteger(roll.modifier) ? roll.modifier : 0;
    const total = Number.isInteger(roll.total) ? roll.total : roll.die + modifier;
    const sign = modifier < 0 ? " − " : " + ";
    let line = "Zar " + roll.die + sign + "bonus " + Math.abs(modifier) + " = " + total;
    if (Number.isInteger(roll.dc)) line += " · Gereken " + roll.dc;
    const success = outcome?.success;
    const words = kind === "strike" ? ["İsabet", "Iska"] : ["Başarı", "Başarısız"];
    return {
      face: String(roll.die), line, verdict: success ? words[0] : words[1], tone: success ? "good" : "bad",
      natural: roll.die === 20 ? "En yüksek zar: 20" : roll.die === 1 ? "En düşük zar: 1" : null,
    };
  }


  /* Zarın yanında duran bonuslar. Sunucunun sonucuyla tutmuyorsa (ör. durum değişti) tek bonus gösterilir. */
  function bonusParts(offered, roll) {
    if (!Number.isInteger(roll?.modifier)) return [];
    const list = offered || [];
    if (list.length && list.reduce((sum, part) => sum + part.value, 0) === roll.modifier) return list;
    return [{ label: "Bonus", value: roll.modifier }];
  }

  /* ---- Küçük 3B matematik: vektör [x,y,z], kuaterniyon [x,y,z,w]. Sağ elli: x sağ, y yukarı, z izleyiciye. ---- */
  const vsub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  const vadd = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
  const vmul = (a, k) => [a[0] * k, a[1] * k, a[2] * k];
  const vdot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const vcross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const vlen = a => Math.hypot(a[0], a[1], a[2]);
  const vunit = a => { const l = vlen(a) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };

  const qmul = (a, b) => [
    a[3] * b[0] + a[0] * b[3] + a[1] * b[2] - a[2] * b[1],
    a[3] * b[1] - a[0] * b[2] + a[1] * b[3] + a[2] * b[0],
    a[3] * b[2] + a[0] * b[1] - a[1] * b[0] + a[2] * b[3],
    a[3] * b[3] - a[0] * b[0] - a[1] * b[1] - a[2] * b[2],
  ];
  const qnorm = q => { const l = Math.hypot(q[0], q[1], q[2], q[3]) || 1; return [q[0] / l, q[1] / l, q[2] / l, q[3] / l]; };
  const qaxis = (axis, angle) => { const s = Math.sin(angle / 2), u = vunit(axis); return [u[0] * s, u[1] * s, u[2] * s, Math.cos(angle / 2)]; };
  function qrotate(q, v) {
    const u = [q[0], q[1], q[2]];
    const t = vmul(vcross(u, v), 2);
    return vadd(vadd(v, vmul(t, q[3])), vcross(u, t));
  }
  /* a'yı b'ye çeviren en kısa dönüş. */
  function qfromto(a, b) {
    const d = vdot(a, b);
    if (d < -.999999) {
      const axis = Math.abs(a[0]) < .9 ? vcross(a, [1, 0, 0]) : vcross(a, [0, 1, 0]);
      return qaxis(axis, Math.PI);
    }
    const c = vcross(a, b);
    return qnorm([c[0], c[1], c[2], 1 + d]);
  }
  function qslerp(a, b, t) {
    let d = a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3];
    if (d < 0) { b = [-b[0], -b[1], -b[2], -b[3]]; d = -d; }
    if (d > .9995) return qnorm(a.map((v, i) => v + (b[i] - v) * t));
    const theta = Math.acos(d), s = Math.sin(theta);
    const wa = Math.sin((1 - t) * theta) / s, wb = Math.sin(t * theta) / s;
    return qnorm(a.map((v, i) => v * wa + b[i] * wb));
  }
  /* w açısal hız vektörüyle (rad/sn) dt kadar döndürür. */
  function qintegrate(q, w, dt) {
    const speed = vlen(w);
    if (speed < 1e-6) return q;
    return qnorm(qmul(qaxis(w, speed * dt), q));
  }

  /* d20 = ikosahedron: 12 köşe, 20 üçgen yüz. Karşılıklı yüzlerin toplamı 21'dir (gerçek zar gibi). */
  function buildDie() {
    const phi = (1 + Math.sqrt(5)) / 2;
    const verts = [[0, 1, phi], [0, -1, phi], [0, 1, -phi], [0, -1, -phi], [1, phi, 0], [-1, phi, 0],
      [1, -phi, 0], [-1, -phi, 0], [phi, 0, 1], [-phi, 0, 1], [phi, 0, -1], [-phi, 0, -1]].map(vunit);
    const edge = vlen(vsub(verts[0], verts[1]));
    const near = (i, j) => Math.abs(vlen(vsub(verts[i], verts[j])) - edge) < 1e-6;
    const faces = [];
    for (let i = 0; i < 12; i += 1) for (let j = i + 1; j < 12; j += 1) for (let k = j + 1; k < 12; k += 1) {
      if (!(near(i, j) && near(j, k) && near(i, k))) continue;
      const c = vmul(vadd(vadd(verts[i], verts[j]), verts[k]), 1 / 3);
      let order = [i, j, k];
      if (vdot(vcross(vsub(verts[j], verts[i]), vsub(verts[k], verts[i])), c) < 0) order = [i, k, j];
      faces.push({ idx: order, c, n: vunit(c), up: vunit(vsub(verts[order[0]], c)), value: 0 });
    }
    let next = 1;
    for (const face of faces) {
      if (face.value) continue;
      const opposite = faces.find(other => !other.value && other !== face && vdot(other.n, face.n) < -.999);
      face.value = next; if (opposite) opposite.value = 21 - next;
      next += 1;
    }
    return { verts, faces, edge, inradius: vlen(faces[0].c), faceRadius: edge / (2 * Math.sqrt(3)) };
  }

  /* Üst yüzü izleyiciye çeviren duruş: sayı dik okunur, hafif eğim yan yüzleri de gösterir. */
  function restingQuat(face) {
    const toViewer = qfromto(face.n, [0, 0, 1]);
    const up = qrotate(toViewer, face.up);
    const roll = qaxis([0, 0, 1], Math.PI / 2 - Math.atan2(up[1], up[0]));
    return qnorm(qmul(qaxis([1, 0, 0], -.3), qmul(roll, toViewer)));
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


  const DIE = buildDie();

  function createDice(doc = document, win = window) {
    const byId = id => doc.getElementById(id);
    const stage = byId("dice-stage");
    if (!stage) return { offer: async () => null, isOpen: () => false, close() {} };
    const die = byId("dice-die");
    const canvas = byId("dice-canvas");
    const title = byId("dice-title");
    const hint = byId("dice-hint");
    const result = byId("dice-result");
    const verdict = byId("dice-verdict");
    const line = byId("dice-line");
    const sealed = byId("dice-dc");
    const chips = byId("dice-parts");
    const totalLine = byId("dice-total");
    const throwButton = byId("dice-throw");
    const closeButton = byId("dice-close");
    const reduced = () => Boolean(win.matchMedia?.("(prefers-reduced-motion: reduce)").matches);
    const ctx = canvas?.getContext?.("2d") || null;

    let phase = "closed";            // closed | idle | dragging | flying | settled
    let session = null;
    let body = null;                 // {x, y, h, vx, vy, vh, q, w}: y yerdeki nokta, h yerden yükseklik
    let frame = 0;
    let lastTick = 0;
    let lingerTimer = 0;
    let samples = [];
    let grab = { x: 0, y: 0 };
    let opener = null;
    let flight = null;               // uçuş durumu: başlangıç, cevap, yerleşme
    let sparks = [];                 // doğal 20 ve doğal 1: zardan saçılan köz
    let countTimers = [];
    let label = null;                // inen yüzün yazısı (sayı değilse ✦ ya da ×)
    let landedAt = 0;
    let pace = LIGHT;
    let shake = { power: 0, at: 0 };
    let dust = [];                   // çarpmada yerden kalkan toz
    let audio = null;
    let dpr = 1;
    let fontFamily = "Georgia, serif";

    const size = () => die.getBoundingClientRect().width || 120;
    const center = () => ({ x: win.innerWidth / 2, y: win.innerHeight * (win.innerHeight < 860 ? .5 : .46) });
    const bounds = () => {
      const half = size() / 2 + 10;
      return { minX: half, maxX: win.innerWidth - half, minY: half + 60, maxY: win.innerHeight - half - 40 };
    };
    const fresh = (at = center()) => ({ x: at.x, y: at.y, h: 0, vx: 0, vy: 0, vh: 0, q: restingQuat(DIE.faces.find(face => face.value === 20)), w: [0, 0, 0] });

    function fit() {
      if (!canvas || !ctx) return;
      dpr = Math.min(2, win.devicePixelRatio || 1);
      try { fontFamily = win.getComputedStyle(stage).getPropertyValue("--font-display").trim() || fontFamily; } catch { /* Varsayılan yazı tipi. */ }
      const w = Math.round(win.innerWidth * dpr), h = Math.round(win.innerHeight * dpr);
      if (canvas.width !== w) canvas.width = w;
      if (canvas.height !== h) canvas.height = h;
    }

    /* Telefon döndürülünce ya da pencere boyutu değişince zar ezilmesin, ekranda kalsın. */
    win.addEventListener?.("resize", () => {
      if (stage.hidden || !body) return;
      fit();
      const area = bounds();
      if (!flight) Object.assign(body, landedAt || stage.dataset.phase === "idle" ? center()
        : { x: Math.min(area.maxX, Math.max(area.minX, body.x)), y: Math.min(area.maxY, Math.max(area.minY, body.y)) });
      sync();
      draw(win.performance?.now?.() ?? 0);
    });

    /* Zar düğmesi (sürükleme ve klavye hedefi) görünmez, ama zarın bulunduğu yerde durur. */
    function sync() {
      const half = size() / 2;
      die.style.transform = "translate3d(" + (body.x - half) + "px," + (body.y - body.h - half) + "px,0)";
    }

    /* Çarpma: tok bir ses, kısa bir sarsıntı, toz. power 0–1. */
    function thud(power) {
      if (pace !== HEAVY || reduced()) return;
      const now = performance.now();
      shake = { power: 15 * power, at: now };
      if (body) for (let i = 0; i < 34 * power; i += 1) {
        const side = Math.random() < .5 ? -1 : 1;
        dust.push({ x: body.x + side * size() * .3, y: body.y + size() * .42, vx: side * (40 + Math.random() * 230) * power, vy: -Math.random() * 46 * power,
          size: 26 + Math.random() * 60, life: 700 + Math.random() * 900, at: now });
      }
      if (!audio) return;
      const at = audio.currentTime;
      const tone = audio.createOscillator(), body_ = audio.createGain();
      tone.frequency.setValueAtTime(118, at);
      tone.frequency.exponentialRampToValueAtTime(38, at + .2);
      body_.gain.setValueAtTime(.5 * power, at);
      body_.gain.exponentialRampToValueAtTime(.001, at + .42);
      tone.connect(body_).connect(audio.destination);
      tone.start(at); tone.stop(at + .45);
      const click = audio.createBufferSource(), snap = audio.createGain(), dull = audio.createBiquadFilter();
      const grain = audio.createBuffer(1, Math.round(audio.sampleRate * .07), audio.sampleRate);
      const wave = grain.getChannelData(0);
      for (let i = 0; i < wave.length; i += 1) wave[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / wave.length, 3);
      dull.type = "lowpass"; dull.frequency.value = 1500;
      snap.gain.value = .35 * power;
      click.buffer = grain;
      click.connect(dull).connect(snap).connect(audio.destination);
      click.start(at);
    }
    function tremble(now) {
      const age = now - shake.at;
      const left = shake.power * Math.exp(-age / 110);
      canvas.style.transform = left > .3 ? "translate(" + (Math.sin(age * .11) * left).toFixed(1) + "px," + (Math.cos(age * .083) * left).toFixed(1) + "px)" : "";
    }
    function drawDust(now) {
      dust = dust.filter(puff => now - puff.at < puff.life);
      for (const puff of dust) {
        const age = (now - puff.at) / 1000, left = 1 - (now - puff.at) / puff.life;
        const slow = (1 - Math.exp(-2.6 * age)) / 2.6;
        const x = puff.x + puff.vx * slow * 2, y = puff.y + puff.vy * slow * 2, r = puff.size * (1 + age * 1.6);
        const cloud = ctx.createRadialGradient(x, y, 0, x, y, r);
        cloud.addColorStop(0, "rgba(168,142,112," + (.085 * left).toFixed(3) + ")"); cloud.addColorStop(1, "rgba(168,142,112,0)");
        ctx.fillStyle = cloud;
        ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fill();
      }
    }

    function projector(cx, cy, radius) {
      const focal = radius * 6;
      return v => { const k = focal / (focal - v[2] * radius); return [cx + v[0] * radius * k, cy - v[1] * radius * k]; };
    }

    function draw(now) {
      if (!ctx || !body) return;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, win.innerWidth, win.innerHeight);
      const radius = size() * .5;
      const lift = Math.min(1, body.h / 260);
      // Yer gölgesi: zar yükseldikçe küçülür ve silikleşir.
      ctx.save();
      ctx.translate(body.x, body.y + radius * .88);
      ctx.scale(1, .24);
      const sr = radius * (1.05 - lift * .35);
      const shade = ctx.createRadialGradient(0, 0, 0, 0, 0, sr);
      shade.addColorStop(0, "rgba(0,0,0," + (.62 - lift * .3).toFixed(3) + ")");
      shade.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = shade;
      ctx.beginPath(); ctx.arc(0, 0, sr, 0, Math.PI * 2); ctx.fill();
      ctx.restore();

      if (dust.length) drawDust(now);
      const pulse = landedAt && pace === LIGHT ? 1 + Math.max(0, 1 - (now - landedAt) / 520) * .14 * Math.cos((now - landedAt) / 70) : 1;
      const R = radius * .98 * pulse;
      const P = projector(body.x, body.y - body.h, R);
      const lightDir = vunit([-.5, .66, .56]);
      const gloss = vunit([-.28, .42, .86]);
      const stone = (level, shine) => {
        const mix = Math.min(1, level), hot = Math.min(1, shine * .6);
        const color = [[12, 138, 255], [9, 98, 222], [9, 70, 168]].map(([dark, light, spark]) => Math.round((dark + (light - dark) * mix) * (1 - hot) + spark * hot));
        return { level: mix + hot, color: "rgb(" + color.join() + ")" };
      };
      // Arkadan vuran köz ışığı zarı zeminden ayırır.
      const halo = ctx.createRadialGradient(body.x, body.y - body.h, radius * .5, body.x, body.y - body.h, radius * 1.75);
      halo.addColorStop(0, "rgba(232,116,58,.3)"); halo.addColorStop(1, "rgba(232,116,58,0)");
      ctx.fillStyle = halo;
      ctx.beginPath(); ctx.arc(body.x, body.y - body.h, radius * 1.75, 0, Math.PI * 2); ctx.fill();
      const drawn = [];
      for (const face of DIE.faces) {
        const n = qrotate(body.q, face.n);
        if (n[2] <= .02) continue;           // arka yüzler çizilmez (dışbükey gövde)
        drawn.push({ face, n, depth: qrotate(body.q, face.c)[2] });
      }
      drawn.sort((a, b) => a.depth - b.depth);
      ctx.lineJoin = "round";
      if (landedAt) { ctx.shadowColor = "rgba(232,116,58,.55)"; ctx.shadowBlur = 28 * dpr; }
      for (const { face, n } of drawn) {
        const pts = face.idx.map(i => P(qrotate(body.q, DIE.verts[i])));
        // Koyu taş: yüz ışığa göre açılır, köşeden köşeye geçiş cilalı bir eğim verir.
        const corners = face.idx.map(i => qrotate(body.q, vunit(DIE.verts[i])));
        const glow = corners.map(v => stone(Math.pow(.6 * Math.max(0, vdot(n, lightDir)) + .4 * Math.max(0, vdot(v, lightDir)), 1.7) * 1.25, Math.pow(Math.max(0, vdot(v, gloss)), 7)));
        const order = [0, 1, 2].sort((a, b) => glow[a].level - glow[b].level);
        const fill = ctx.createLinearGradient(...pts[order[0]], ...pts[order[2]]);
        fill.addColorStop(0, glow[order[0]].color); fill.addColorStop(1, glow[order[2]].color);
        ctx.beginPath();
        ctx.moveTo(pts[0][0], pts[0][1]); ctx.lineTo(pts[1][0], pts[1][1]); ctx.lineTo(pts[2][0], pts[2][1]); ctx.closePath();
        ctx.fillStyle = fill;
        ctx.fill();
        ctx.shadowColor = "transparent"; ctx.shadowBlur = 0;
        // Kenar: önce koyu oluk, üstüne ince altın kakma; ışığa bakan yüzde daha parlak.
        ctx.strokeStyle = "rgba(6,4,3,.95)"; ctx.lineWidth = Math.max(2.4, R / 22);
        ctx.stroke();
        ctx.strokeStyle = "rgba(226,178,98," + (.3 + .6 * Math.max(0, vdot(n, lightDir))).toFixed(2) + ")"; ctx.lineWidth = Math.max(1, R / 75);
        ctx.stroke();
        // Yüz numarası: yüzün kendi düzleminde, perspektifle birlikte eğilir.
        const c = qrotate(body.q, face.c);
        const up = qrotate(body.q, face.up);
        const right = vcross(up, n);
        const k = DIE.faceRadius * .9;
        const o = P(c);
        const pr = P(vadd(c, vmul(right, k))), pd = P(vadd(c, vmul(up, -k)));
        ctx.save();
        ctx.setTransform(dpr * (pr[0] - o[0]) / 1, dpr * (pr[1] - o[1]) / 1, dpr * (pd[0] - o[0]) / 1, dpr * (pd[1] - o[1]) / 1, dpr * o[0], dpr * o[1]);
        // Bu uzayda 1 birim = k; yazıyı yüzün iç çemberine sığdır.
        const text = face === DIE.target && label != null ? label : String(face.value);
        ctx.font = "700 " + (text.length > 1 ? 1.05 : 1.3) + "px " + fontFamily;
        ctx.textAlign = "center"; ctx.textBaseline = "middle";
        const ink = "rgba(246,208,136," + (.3 + .7 * n[2]).toFixed(2) + ")";
        ctx.fillStyle = ink;
        ctx.strokeStyle = "rgba(8,5,3,.9)"; ctx.lineWidth = .1;
        ctx.strokeText(text, 0, .12); ctx.fillText(text, 0, .12);
        ctx.restore();
        if (face.value === 6 || face.value === 9) {
          // 6 ile 9 karışmasın: alt çizgi.
          ctx.save();
          ctx.setTransform(dpr * (pr[0] - o[0]), dpr * (pr[1] - o[1]), dpr * (pd[0] - o[0]), dpr * (pd[1] - o[1]), dpr * o[0], dpr * o[1]);
          ctx.fillStyle = ink;
          ctx.fillRect(-.22, .62, .44, .07);
          ctx.restore();
        }
        if (landedAt) { ctx.shadowColor = "rgba(232,116,58,.55)"; ctx.shadowBlur = 28 * dpr; }
      }
      ctx.shadowColor = "transparent"; ctx.shadowBlur = 0;
      if (sparks.length) drawSparks(now);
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
      if (ctx) ctx.clearRect(0, 0, canvas.width, canvas.height);
      if (canvas?.style) canvas.style.transform = "";
      body = null; flight = null; landedAt = 0; label = null; DIE.target = null; sparks = [];
      countTimers.forEach(clearTimeout);
      const done = session?.done;
      session = null;
      try { opener?.focus?.({ preventScroll: true }); } catch { /* Odak taşınamadı. */ }
      opener = null;
      done?.();
    }

    /* Cevabın zarı: gösterilen sayıyı sunucu belirler; hareket yalnız oraya iner. */
    function pickFace(info) {
      const number = Number(info.face);
      const real = Number.isInteger(number) && number >= 1 && number <= 20;
      const value = real ? number : info.tone === "good" ? 20 : 1;
      DIE.target = DIE.faces.find(face => face.value === value);
      label = real ? null : info.face;
    }

    function show(outcome) {
      const info = describeRoll(session.kind, outcome);
      if (!DIE.target) pickFace(info);
      body = { ...body, ...center(), h: 0, vx: 0, vy: 0, vh: 0, w: [0, 0, 0], q: restingQuat(DIE.target) };
      sync();
      landedAt = performance.now();
      verdict.textContent = info.natural ? info.natural + " · " + info.verdict : info.verdict;
      line.textContent = info.line;
      result.dataset.tone = info.tone;
      result.hidden = false;
      stage.classList.add("landed");
      const wait = countUp(outcome?.roll);
      if (outcome?.roll?.die === 20) window.roomTheme?.sound(window.roomPlayer?.());
      if (info.natural && !reduced()) sparks = burst(info.tone === "good");
      setPhase("settled");
      hint.textContent = "";
      throwButton.hidden = true;
      closeButton.textContent = "Kapat";
      clearTimeout(lingerTimer);
      lingerTimer = setTimeout(finish, LINGER_MS + wait);
      draw(landedAt);
    }

    function showParts(parts) {
      chips?.replaceChildren(...parts.map(part => {
        const chip = doc.createElement("li");
        const value = doc.createElement("b");
        value.textContent = (part.value < 0 ? "−" : "+") + Math.abs(part.value);
        chip.append(part.label + " ", value);
        return chip;
      }));
    }

    /* Önce zarın kendisi, sonra bonuslar tek tek, en son mühürlü zorluk ve karar. Süreyi (ms) döndürür.
       Sayılar sunucunun cevabıdır; karar metni ekranda baştan vardır, yalnız görünürlüğü bekler. */
    function countUp(roll) {
      const parts = chips ? bonusParts(session.parts, roll) : [];
      const reveal = () => {
        stage.classList.add("revealed");
        if (sealed && Number.isInteger(roll?.dc)) sealed.querySelector("b").textContent = String(roll.dc);
      };
      if (!totalLine || !Number.isInteger(roll?.die)) { if (totalLine) totalLine.textContent = ""; reveal(); return 0; }
      showParts(parts);
      if (reduced()) {
        totalLine.textContent = String(roll.total ?? roll.die + (roll.modifier || 0));
        reveal();
        return 0;
      }
      let sum = roll.die;
      totalLine.textContent = String(sum);
      parts.forEach((part, index) => {
        countTimers.push(setTimeout(() => {
          sum += part.value;
          totalLine.textContent = String(sum);
          chips.children[index]?.classList.add("spent");
          thud(.42);
        }, pace.beat + pace.part * (index + 1)));
      });
      const wait = pace.beat + pace.part * (parts.length + 1);
      countTimers.push(setTimeout(() => { reveal(); thud(.75); }, wait));
      return wait;
    }

    function burst(good) {
      return Array.from({ length: good ? 70 : 34 }, () => {
        const angle = Math.random() * Math.PI * 2;
        const speed = (good ? 220 : 90) + Math.random() * (good ? 420 : 160);
        return { vx: Math.cos(angle) * speed, vy: Math.sin(angle) * speed - (good ? 160 : 40), size: 1.2 + Math.random() * 2.4,
          life: 900 + Math.random() * 900, color: good ? "255,196,110" : "196,72,48" };
      });
    }
    function drawSparks(now) {
      const age = now - landedAt, t = age / 1000;
      for (const spark of sparks) {
        const left = 1 - age / spark.life;
        if (left <= 0) continue;
        ctx.fillStyle = "rgba(" + spark.color + "," + left.toFixed(2) + ")";
        ctx.beginPath();
        ctx.arc(body.x + spark.vx * t, body.y + spark.vy * t + 260 * t * t, spark.size, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    /* Tek rAF döngüsü: her evrede zarı günceller ve çizer. */
    function update(dt, now) {
      if (phase === "idle") {
        body.q = qintegrate(body.q, [0, .55, 0], dt);
        body.h = 16 + Math.sin(now / 420) * 7;
        sync();
      } else if (phase === "dragging") {
        // Havada tutulan zar, imleç hızıyla savrulur ve yavaşça kendi etrafında döner.
        const fling = flingFrom(samples);
        const target = [fling.vy * .012, fling.vx * .012, 0];
        body.w = body.w.map((v, i) => v + (target[i] + (i === 1 ? .6 : 0) - v) * Math.min(1, dt * 10));
        body.q = qintegrate(body.q, body.w, dt);
        body.h += (70 - body.h) * Math.min(1, dt * 12);
        sync();
      } else if (phase === "flying") {
        fly(dt, now);
      }
    }

    /* Asıl yüzün bitişiğindeki yüz üste gelmiş duruş: zar oradan devrilir. */
    function neighbour(rest) {
      const target = DIE.target;
      const next = DIE.faces.filter(face => face !== target && face.idx.filter(i => target.idx.includes(i)).length === 2);
      const face = next[Math.floor(Math.random() * next.length)];
      return qnorm(qmul(qfromto(qrotate(rest, face.n), qrotate(rest, target.n)), rest));
    }

    function fly(dt, now) {
      if (flight.failed || (flight.ready && flight.outcome == null)) { finish(); return; }
      const elapsed = now - flight.start;
      if (!flight.settle) {
        // Yatay hareket duvardan yansır; dikey hareket yerçekimi ve sekmeyle.
        const moved = step({ x: body.x, y: body.y, vx: body.vx, vy: body.vy, angle: 0, spin: 0 }, dt, bounds());
        body.x = moved.x; body.y = moved.y; body.vx = moved.vx; body.vy = moved.vy;
        // Önce hız, sonra yer: ters sıra her sekmeye enerji katar, ağır zar hiç durulmaz.
        body.vh -= pace.gravity * dt;
        body.h += body.vh * dt;
        if (body.h <= 0) {
          body.h = 0;
          // Eşik kare süresiyle büyür: yavaş bilgisayarda yerçekiminin tek karelik payı sekme sayılmaz.
          if (Math.abs(body.vh) > Math.max(160, pace.gravity * dt * 1.6)) {
            thud(Math.min(1, Math.abs(body.vh) / 1500));
            body.vh = -body.vh * pace.bounce;
            body.vx *= .82; body.vy *= .82;
            // Sekme zarın dönüşünü bozar: her çarpışmada hafif yön değiştirir, hız düşer.
            body.w = vadd(vmul(body.w, .72), [(Math.random() - .5) * 7, (Math.random() - .5) * 7, (Math.random() - .5) * 5]);
          } else {
            body.vh = 0;
            const roll = Math.exp(-3.2 * dt);
            body.vx *= roll; body.vy *= roll;
            body.w = vmul(body.w, Math.exp(-2.6 * dt));
          }
        }
        body.q = qintegrate(body.q, body.w, dt);
        sync();
        const grounded = body.h < 6 && Math.abs(body.vh) < 200;
        if (flight.ready && elapsed >= pace.flight && (grounded || elapsed > pace.flight + 1400)) {
          if (!DIE.target) pickFace(describeRoll(session.kind, flight.outcome));
          flight.settle = { at: now, from: { x: body.x, y: body.y, h: body.h, q: body.q }, target: restingQuat(DIE.target) };
          if (pace === HEAVY) flight.settle.near = neighbour(flight.settle.target);
        }
      } else {
        const t = (now - flight.settle.at) / pace.settle;
        const home = center();
        const from = flight.settle.from;
        if (pace === HEAVY) {
          // Önce ortaya yuvarlanır ve kenarının üstüne kalkar; nefes tutulur; sonra asıl yüze devrilir.
          const come = ease(t / .34), tilt = teeter(t);
          const edge = qslerp(flight.settle.near, flight.settle.target, tilt);
          body.q = come < 1 ? qslerp(from.q, edge, come) : edge;
          body.x = from.x + (home.x - from.x) * come;
          body.y = from.y + (home.y - from.y) * come;
          body.h = from.h * (1 - come) + 12 * come * Math.max(0, 1 - Math.abs(tilt - EDGE_AT) / (1 - EDGE_AT));
          sync();
          if (t >= 1) { show(flight.outcome); thud(1); }
          return;
        }
        const k = ease(t);
        // Dönüş sürer ama sönümlenir; yerleşme duruşuna yumuşakça kilitlenir.
        body.w = vmul(body.w, Math.exp(-5 * dt));
        flight.settle.free = qintegrate(flight.settle.free || from.q, body.w, dt);
        body.q = qslerp(flight.settle.free, flight.settle.target, k * k);
        body.x = from.x + (home.x - from.x) * k;
        body.y = from.y + (home.y - from.y) * k;
        body.h = from.h * (1 - k);
        sync();
        if (t >= 1) { show(flight.outcome); }
      }
    }

    function loop(now) {
      if (phase === "closed") return;
      frame = requestAnimationFrame(loop);
      const dt = Math.min(.05, Math.max(0, (now - lastTick) / 1000));
      lastTick = now;
      update(dt, now);
      if (body) draw(now);
      if (shake.power) tremble(now);
    }
    function startLoop() {
      cancelAnimationFrame(frame);
      lastTick = performance.now();
      frame = requestAnimationFrame(loop);
    }

    function launch(velocity) {
      if (phase !== "idle" && phase !== "dragging") return;
      setPhase("flying");
      hint.textContent = "";
      throwButton.hidden = true;
      closeButton.textContent = "Gizle";
      const start = body || fresh();
      const Sound = win.AudioContext;
      if (pace === HEAVY && Sound) { try { audio ||= new Sound(); audio.resume?.(); } catch { /* Ses yoksa zar sessiz iner. */ } }
      // Gerçek istek hareketten bağımsız olarak şimdi gider; sonuç yalnız göstermeye iner.
      session.promise = Promise.resolve().then(session.run);
      // Pencere uçuş bitmeden kapanabilir (flight = null): cevap kendi uçuşuna yazılır.
      const current = { start: performance.now(), ready: false, failed: false, outcome: undefined, settle: null };
      flight = current;
      session.promise.then(value => { current.ready = true; current.outcome = value; }, () => { current.failed = true; });
      if (reduced()) {
        body = { ...start, ...center(), h: 0, vx: 0, vy: 0, vh: 0, w: [0, 0, 0] };
        sync(); draw(performance.now());
        session.promise.then(outcome => { if (phase === "flying") (outcome == null ? finish() : show(outcome)); }, finish);
        return;
      }
      const speed = Math.hypot(velocity.vx, velocity.vy);
      const dir = speed > 0 ? [velocity.vx / speed, velocity.vy / speed] : [0, -1];
      const spinRate = 14 + Math.min(16, speed / 130);
      body = {
        ...start, h: Math.max(start.h, 40), vx: velocity.vx * .8, vy: velocity.vy * .8,
        vh: 760 + Math.min(340, speed * .12),
        w: vmul(vunit([dir[1] + (Math.random() - .5) * .6, dir[0] + (Math.random() - .5) * .6, (Math.random() - .5) * .9]), spinRate * pace.spin),
      };
      startLoop();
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
      body.w = [0, 0, 0];
      samples = [{ x: event.clientX, y: event.clientY, t: event.timeStamp }];
      setPhase("dragging");
      watch(true);
    }
    function mine(event) { return activePointer === null || event.pointerId === undefined || event.pointerId === activePointer; }
    function onPointerMove(event) {
      if (phase !== "dragging" || !mine(event)) return;
      samples.push({ x: event.clientX, y: event.clientY, t: event.timeStamp });
      if (samples.length > 24) samples.shift();
      body.x = Math.min(win.innerWidth - 30, Math.max(30, event.clientX - grab.x));
      body.y = Math.min(win.innerHeight - 30, Math.max(30, event.clientY - grab.y)) + body.h;
      sync();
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
      if (phase === "dragging") { setPhase("idle"); body = { ...fresh(), q: body.q }; sync(); }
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
    // "Fırlat"a çift tıklayınca ikinci tık yerine kayan "Gizle"ye düşer; sonucu saklamasın.
    const justThrown = () => Boolean(flight) && performance.now() - flight.start < 600;
    closeButton.addEventListener("click", () => { if (!justThrown()) close(); });
    stage.addEventListener("click", event => {
      if (justThrown()) return;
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

    /* kind: "attack" | "adventure" | "rules". heavy: ağır zar. run: asıl isteği yapan ve cevabı döndüren
       işlev (hata olursa null). Döndürdüğü söz, pencere kapanınca çözülür. */
    function offer({ kind, title: heading, hint: sub, kicker, run, opener: from, parts, heavy }) {
      if (phase !== "closed") return Promise.resolve(null);
      return new Promise(resolve => {
        session = { kind, run, parts, done: () => resolve(session === null ? true : true), cancelled: false };
        opener = from || doc.activeElement;
        title.textContent = heading || "DM bir zar istiyor";
        const above = doc.getElementById?.("dice-kicker");
        if (above) above.textContent = kicker || "DM zar istedi";
        hint.textContent = sub || (reduced() ? "Zarı atmak için düğmeye bas." : "Zarı sürükleyip fırlat.");
        result.hidden = true;
        result.dataset.tone = "";
        stage.classList.remove("landed", "revealed");
        pace = heavy && !reduced() ? HEAVY : LIGHT;
        shake = { power: 0, at: 0 };
        dust = [];
        stage.classList.toggle?.("heavy", pace === HEAVY);
        countTimers = [];
        showParts(parts || []);
        if (sealed) { sealed.hidden = ["attack", "strike", "death"].includes(kind); sealed.querySelector("b").textContent = "?"; }
        landedAt = 0; label = null; DIE.target = null;
        throwButton.hidden = false;
        closeButton.textContent = "Şimdi değil";
        stage.hidden = false;
        setPhase("idle");
        fit();
        body = fresh();
        sync();
        if (reduced()) draw(0); else startLoop();
        (reduced() ? throwButton : die).focus?.({ preventScroll: true });
      });
    }

    return { offer, close, isOpen: () => phase !== "closed", phase: () => phase };
  }

  window.createDice = createDice;
  window.roomDiceMath = { flingFrom, launchVelocity, describeRoll, teeter, bonusParts, step, buildDie, restingQuat, qrotate, qslerp, qfromto };
})();
