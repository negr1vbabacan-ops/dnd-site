(() => {
  function buildPolyhedron(sides) {
    if (sides === 4) {
      const v = [[0, -1, 0], [0.94, 0.35, 0], [-0.47, 0.35, 0.81], [-0.47, 0.35, -0.81]];
      const f = [[0, 1, 2], [0, 2, 3], [0, 3, 1], [1, 3, 2]];
      return { v, f, labels: ["3", "1", "4", "2"] };
    }
    if (sides === 6) {
      const s = 0.68;
      const v = [[-s, -s, -s], [s, -s, -s], [s, s, -s], [-s, s, -s], [-s, -s, s], [s, -s, s], [s, s, s], [-s, s, s]];
      const f = [[4, 5, 6, 7], [1, 0, 3, 2], [5, 1, 2, 6], [0, 4, 7, 3], [3, 7, 6, 2], [0, 1, 5, 4]];
      return { v, f, labels: ["5", "2", "3", "4", "6", "1"] };
    }
    if (sides === 8) {
      const v = [[0, 1.05, 0], [0, -1.05, 0], [0.95, 0, 0], [-0.95, 0, 0], [0, 0, 0.95], [0, 0, -0.95]];
      const f = [[0, 4, 2], [0, 2, 5], [0, 5, 3], [0, 3, 4], [1, 2, 4], [1, 5, 2], [1, 3, 5], [1, 4, 3]];
      return { v, f, labels: ["7", "3", "5", "1", "8", "4", "6", "2"] };
    }
    if (sides === 10 || sides === 100) {
      const v = [[0, 1.05, 0], [0, -1.05, 0]];
      const r = 0.9;
      for (let i = 0; i < 10; i++) {
        const a = (i * Math.PI) / 5;
        const y = i % 2 === 0 ? 0.16 : -0.16;
        v.push([r * Math.cos(a), y, r * Math.sin(a)]);
      }
      const f = [];
      for (let i = 0; i < 10; i++) {
        const next = (i + 1) % 10;
        f.push([i % 2 === 0 ? 0 : 1, 2 + i, 2 + next]);
      }
      const labels = sides === 100
        ? ["70", "20", "90", "40", "10", "60", "30", "80", "50", "00"]
        : ["8", "3", "6", "1", "9", "4", "7", "2", "5", "0"];
      return { v, f, labels };
    }
    if (sides === 12) {
      const phi = (1 + Math.sqrt(5)) / 2;
      const inv = 1 / phi;
      const raw = [
        [-1,-1,-1],[1,-1,-1],[1,1,-1],[-1,1,-1],[-1,-1,1],[1,-1,1],[1,1,1],[-1,1,1],
        [0,-inv,-phi],[0,inv,-phi],[0,-inv,phi],[0,inv,phi],
        [-inv,-phi,0],[inv,-phi,0],[inv,phi,0],[-inv,phi,0],
        [-phi,0,-inv],[phi,0,-inv],[phi,0,inv],[-phi,0,inv]
      ];
      const v = raw.map(([x, y, z]) => [x * 0.56, y * 0.56, z * 0.56]);
      const f = [
        [10, 5, 18, 6, 11], [11, 7, 19, 4, 10], [8, 9, 2, 17, 1], [9, 8, 0, 16, 3],
        [14, 15, 7, 11, 6], [12, 13, 5, 10, 4], [17, 18, 5, 13, 1], [16, 0, 12, 4, 19]
      ];
      return { v, f, labels: ["11", "4", "8", "2", "12", "6", "9", "3"] };
    }
    const t = (1 + Math.sqrt(5)) / 2;
    const raw = [
      [-1, t, 0], [1, t, 0], [-1, -t, 0], [1, -t, 0],
      [0, -1, t], [0, 1, t], [0, -1, -t], [0, 1, -t],
      [t, 0, -1], [t, 0, 1], [-t, 0, -1], [-t, 0, 1]
    ];
    const v = raw.map(([x, y, z]) => {
      const len = Math.hypot(x, y, z);
      return [x / len, y / len, z / len];
    });
    const f = [
      [0, 11, 5], [0, 5, 1], [0, 1, 7], [0, 7, 10], [0, 10, 11],
      [1, 5, 9], [5, 11, 4], [11, 10, 2], [10, 7, 6], [7, 1, 8],
      [3, 9, 4], [3, 4, 2], [3, 2, 6], [3, 6, 8], [3, 8, 9],
      [4, 9, 5], [2, 4, 11], [6, 2, 10], [8, 6, 7], [9, 8, 1]
    ];
    return { v, f, labels: ["17", "12", "5", "20", "8", "14", "3", "19", "11", "6", "15", "9", "2", "18", "7", "13", "4", "16", "10", "1"] };
  }

  function rotate([x, y, z], ax, ay, az) {
    let y1 = y * Math.cos(ax) - z * Math.sin(ax);
    let z1 = y * Math.sin(ax) + z * Math.cos(ax);
    let x2 = x * Math.cos(ay) + z1 * Math.sin(ay);
    let z2 = -x * Math.sin(ay) + z1 * Math.cos(ay);
    let x3 = x2 * Math.cos(az) - y1 * Math.sin(az);
    let y3 = x2 * Math.sin(az) + y1 * Math.cos(az);
    return [x3, y3, z2];
  }

  window.createDiceTray = () => {
    const byId = id => document.getElementById(id);
    const canvas = document.getElementById("crystal-die-canvas");
    const dieSelect = document.getElementById("dice-sides");
    const modeSelect = document.getElementById("dice-adv-mode");
    const rollBtn = document.getElementById("dice-roll-btn");
    const resultEl = document.getElementById("dice-tray-result");
    if (!dieSelect || !modeSelect || !rollBtn || !resultEl) return null;

    let currentDie = Number(dieSelect.value || 20);
    let currentResult = 17;
    let animT = 1;
    let animStart = 0;
    const ROLL_DURATION = 900;

    // Drag-to-roll. The gesture only changes how the die is presented; the number
    // still comes from roll(), so the mechanics path stays untouched.
    let dragX = 0;
    let dragY = 0;
    let kick = 1;
    let drag = null;
    const DRAG_EPSILON = 12;

    function drawCrystal(sides, labelText, now = Date.now()) {
      if (!canvas || typeof canvas.getContext !== "function") return;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      const w = canvas.width;
      const h = canvas.height;
      ctx.clearRect(0, 0, w, h);

      const p = animT < 1 ? Math.min(1, (now - animStart) / ROLL_DURATION) : 1;
      animT = p;
      if (p >= 1) kick = 1;
      const ease = 1 - Math.pow(1 - p, 3);
      const spin = (1 - ease) * Math.PI * 3.5 * kick;
      const ax = 0.42 + spin * 0.7 + dragX;
      const ay = 0.55 + spin + dragY;
      const az = 0.16 + spin * 0.35;

      const poly = buildPolyhedron(sides);
      const scale = Math.min(w, h) * 0.34;
      const cx = w / 2;
      const cy = h / 2;
      const rv = poly.v.map(pt => rotate(pt, ax, ay, az));
      const faces = poly.f.map((idx, fi) => {
        const pts = idx.map(i => rv[i]);
        const avgZ = pts.reduce((a, b) => a + b[2], 0) / pts.length;
        const p0 = pts[0], p1 = pts[1], p2 = pts[2];
        const ux = p1[0] - p0[0], uy = p1[1] - p0[1], uz = p1[2] - p0[2];
        const vx = p2[0] - p0[0], vy = p2[1] - p0[1], vz = p2[2] - p0[2];
        const nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
        const len = Math.hypot(nx, ny, nz) || 1;
        return { pts, avgZ, nz: nz / len, light: Math.max(0, (nx / len) * -0.35 + (ny / len) * -0.55 + (nz / len) * 0.75), fi };
      }).sort((a, b) => a.avgZ - b.avgZ);

      let frontFace = faces[faces.length - 1];
      for (const face of faces) {
        if (face.nz <= -0.05) continue;
        ctx.beginPath();
        face.pts.forEach((pt, i) => {
          const sx = cx + pt[0] * scale;
          const sy = cy + pt[1] * scale;
          if (i === 0) ctx.moveTo(sx, sy);
          else ctx.lineTo(sx, sy);
        });
        ctx.closePath();
        const alpha = 0.18 + face.light * 0.42;
        ctx.fillStyle = `rgba(255, 184, 107, ${alpha.toFixed(2)})`;
        ctx.fill();
        ctx.strokeStyle = "rgba(255, 184, 107, 0.78)";
        ctx.lineWidth = 1.4;
        ctx.stroke();
        if (face.avgZ >= frontFace.avgZ) frontFace = face;
      }

      if (frontFace && p >= 0.85) {
        const fx = cx + (frontFace.pts.reduce((a, b) => a + b[0], 0) / frontFace.pts.length) * scale;
        const fy = cy + (frontFace.pts.reduce((a, b) => a + b[1], 0) / frontFace.pts.length) * scale;
        ctx.fillStyle = "#E5E1E4";
        ctx.font = "700 " + Math.round(Math.min(w, h) * 0.15) + "px Georgia, serif";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(String(labelText), fx, fy);
      }

      if (p < 1 && typeof requestAnimationFrame === "function") {
        requestAnimationFrame(() => drawCrystal(sides, labelText, Date.now()));
      }
    }

    const bonusInput = byId("dice-bonus");
    const totalEl = byId("dice-tray-total");
    const stage = byId("dice-stage");
    const historyEl = byId("dice-history");
    const history = [];

    function roll(sides = Number(dieSelect.value || 20), mode = modeSelect.value || "normal", rng = Math.random) {
      currentDie = sides;
      const bonus = Math.max(-20, Math.min(20, Math.trunc(Number(bonusInput?.value) || 0)));
      const r1 = Math.floor(rng() * sides) + 1;
      let text;
      if (mode === "normal") {
        currentResult = r1;
        text = `1d${sides} = ${r1}`;
      } else {
        const r2 = Math.floor(rng() * sides) + 1;
        const picked = mode === "adv" ? Math.max(r1, r2) : Math.min(r1, r2);
        const label = mode === "adv" ? "Avantaj" : "Dezavantaj";
        currentResult = picked;
        text = `${label} (2d${sides}): [${r1}, ${r2}] → ${picked}`;
      }
      const total = currentResult + bonus;
      if (bonus) text += ` ${bonus > 0 ? "+" : "−"} ${Math.abs(bonus)} = ${total}`;
      resultEl.textContent = text;
      if (totalEl) totalEl.textContent = String(total);
      // A natural 20 or 1 on a d20 is the moment of the roll: gold or deep red.
      stage?.classList?.toggle("crit", sides === 20 && currentResult === 20);
      stage?.classList?.toggle("fumble", sides === 20 && currentResult === 1);
      history.unshift(text);
      history.length = Math.min(history.length, 5);
      if (historyEl && typeof document.createElement === "function") {
        historyEl.replaceChildren(...history.map(line => {
          const item = document.createElement("li");
          item.textContent = line;
          return item;
        }));
      }
      animT = 0;
      animStart = Date.now();
      drawCrystal(currentDie, currentResult, animStart);
      return currentResult;
    }

    /* Die and mode buttons over the hidden selects: one tap instead of a dropdown. */
    const SHAPES = {
      4: "M13 3 L24 22 L2 22 Z", 6: "M4 4 H22 V22 H4 Z", 8: "M13 2 L24 13 L13 24 L2 13 Z",
      10: "M13 2 L24 11 L13 24 L2 11 Z", 12: "M13 2 L24 9 L20 23 H6 L2 9 Z",
      20: "M13 2 L23 7.5 V18.5 L13 24 L3 18.5 V7.5 Z", 100: "M13 2 L24 11 L13 24 L2 11 Z M8 11 H18",
    };
    function drawPickers() {
      const grid = byId("dice-grid");
      const modes = byId("dice-modes");
      if (!grid || !modes || typeof document.createElement !== "function") return;
      grid.replaceChildren(...[...dieSelect.options].map(option => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "die-button";
        button.setAttribute("aria-pressed", String(option.value === dieSelect.value));
        button.innerHTML = '<svg viewBox="0 0 26 26" aria-hidden="true"><path d="' + SHAPES[option.value] + '"/></svg>';
        button.append(option.textContent);
        button.addEventListener("click", () => {
          dieSelect.value = option.value;
          dieSelect.dispatchEvent(new Event("change"));
          drawPickers();
        });
        return button;
      }));
      modes.replaceChildren(...[...modeSelect.options].map(option => {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = option.textContent;
        button.setAttribute("aria-pressed", String(option.value === modeSelect.value));
        button.addEventListener("click", () => { modeSelect.value = option.value; drawPickers(); });
        return button;
      }));
    }
    if (dieSelect.options) drawPickers();

    rollBtn.addEventListener("click", () => roll());

    // Drag or flick the die with a mouse, pen or finger. Releasing always rolls;
    // how hard it was flicked only decides how fast the die spins.
    function redraw() {
      animT = 1;
      drawCrystal(currentDie, currentResult, Date.now());
    }

    if (typeof canvas.addEventListener === "function") {
      canvas.addEventListener("pointerdown", event => {
        if (!canvas.getBoundingClientRect) return;
        drag = { startX: event.clientX, startY: event.clientY, moved: 0,
                 lastY: event.clientY, lastAt: Date.now(), speed: 0 };
        if (typeof event.preventDefault === "function") event.preventDefault();
      });

      canvas.addEventListener("pointermove", event => {
        if (!drag) return;
        const dx = event.clientX - drag.startX;
        const dy = event.clientY - drag.startY;
        drag.moved = Math.max(drag.moved, Math.hypot(dx, dy));
        const now = Date.now();
        drag.speed = (event.clientY - drag.lastY) / Math.max(1, now - drag.lastAt);
        drag.lastY = event.clientY;
        drag.lastAt = now;
        dragX = dx * 0.02;
        dragY = dy * 0.02;
        redraw();
        if (typeof event.preventDefault === "function") event.preventDefault();
      });

      const release = () => {
        if (!drag) return;
        const flick = Math.abs(drag.speed);
        const moved = drag.moved;
        drag = null;
        dragX = 0;
        dragY = 0;
        kick = moved < DRAG_EPSILON ? 1 : Math.min(2.5, 1 + flick * 2);
        roll();
      };

      canvas.addEventListener("pointerup", release);
      canvas.addEventListener("pointercancel", () => {
        if (!drag) return;
        drag = null;
        dragX = 0;
        dragY = 0;
        kick = 1;
        redraw();
      });
    }

    dieSelect.addEventListener("change", () => {
      currentDie = Number(dieSelect.value || 20);
      drawCrystal(currentDie, currentDie, Date.now());
    });
    drawCrystal(currentDie, currentResult, Date.now());
    return { roll };
  };

  if (typeof document !== "undefined" && document.getElementById("dice-roll-btn")) {
    window.createDiceTray();
  }
})();
