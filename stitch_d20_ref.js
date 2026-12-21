
    (function () {
      const canvas = document.getElementById('crystal-die-canvas');
      const ctx = canvas.getContext('2d');
      const rawEl = document.getElementById('raw-result');
      const totalEl = document.getElementById('total-result');
      const subtitleEl = document.getElementById('roll-subtitle');

      // Authoritative results per die type (animation settles to these exact values; never alters mechanics)
      const authoritativeByDie = { 4: 3, 6: 5, 8: 7, 10: 8, 12: 11, 20: 17, 100: 74 };
      let currentDie = 20;
      let animT = 1; // 1 = settled
      let animStart = 0;
      const ROLL_DURATION = 1150;

      function buildPolyhedron(sides) {
        if (sides === 4) {
          const v = [[0, -1, 0], [0.94, 0.35, 0], [-0.47, 0.35, 0.81], [-0.47, 0.35, -0.81]];
          const f = [[0, 1, 2], [0, 2, 3], [0, 3, 1], [1, 3, 2]];
          return { v, f, labels: ['3', '1', '4', '2'] };
        }
        if (sides === 6) {
          const s = 0.68;
          const v = [[-s,-s,-s],[s,-s,-s],[s,s,-s],[-s,s,-s],[-s,-s,s],[s,-s,s],[s,s,s],[-s,s,s]];
          const f = [[4,5,6,7],[1,0,3,2],[5,1,2,6],[0,4,7,3],[3,7,6,2],[0,1,5,4]];
          return { v, f, labels: ['5','2','4','3','6','1'] };
        }
        if (sides === 8) {
          const v = [[0,0,1.05],[0,0,-1.05],[1.05,0,0],[-1.05,0,0],[0,1.05,0],[0,-1.05,0]];
          const f = [[0,2,4],[0,4,3],[0,3,5],[0,5,2],[1,4,2],[1,3,4],[1,5,3],[1,2,5]];
          return { v, f, labels: ['7','3','5','2','6','4','8','1'] };
        }
        if (sides === 10 || sides === 100) {
          const v = [[0, -1.05, 0], [0, 1.05, 0]];
          for (let i = 0; i < 10; i++) {
            const a = (i * Math.PI) / 5;
            const y = i % 2 === 0 ? -0.18 : 0.18;
            v.push([Math.cos(a) * 0.96, y, Math.sin(a) * 0.96]);
          }
          const f = [];
          for (let i = 0; i < 5; i++) {
            const p0 = 2 + i * 2;
            const p1 = 2 + ((i * 2 + 1) % 10);
            const p2 = 2 + ((i * 2 + 2) % 10);
            const p3 = 2 + ((i * 2 + 9) % 10);
            f.push([0, p0, p1, p2]);
            f.push([1, p1, p0, p3]);
          }
          const labels = sides === 100
            ? ['70','10','40','90','20','50','80','30','60','00']
            : ['8','2','5','9','1','6','7','4','3','0'];
          return { v, f, labels };
        }
        if (sides === 12) {
          const phi = (1 + Math.sqrt(5)) / 2;
          const inv = 1 / phi;
          const rawV = [
            [-1,-1,-1],[-1,-1,1],[-1,1,-1],[-1,1,1],[1,-1,-1],[1,-1,1],[1,1,-1],[1,1,1],
            [0,-inv,-phi],[0,-inv,phi],[0,inv,-phi],[0,inv,phi],
            [-inv,-phi,0],[-inv,phi,0],[inv,-phi,0],[inv,phi,0],
            [-phi,0,-inv],[-phi,0,inv],[phi,0,-inv],[phi,0,inv]
          ];
          const v = rawV.map(p => {
            const len = Math.hypot(p[0], p[1], p[2]);
            return [p[0]/len, p[1]/len, p[2]/len];
          });
          // Use clean front-facing dodecahedral silhouette approximation with 12 pentagonal faces
          const f = [
            [3,11,7,15,13],[1,9,5,19,11],[7,11,9,5,19],[3,13,2,16,17],
            [1,17,3,11,9],[5,14,4,18,19],[7,19,18,6,15],[13,15,6,10,2],
            [0,8,4,14,12],[0,12,1,17,16],[2,10,8,0,16],[4,8,10,6,18]
          ];
          return { v, f, labels: ['11','4','8','6','2','9','12','5','3','7','10','1'] };
        }
        // D20 Icosahedron
        const t = (1 + Math.sqrt(5)) / 2;
        const rawV = [
          [-1, t, 0],[1, t, 0],[-1, -t, 0],[1, -t, 0],
          [0, -1, t],[0, 1, t],[0, -1, -t],[0, 1, -t],
          [t, 0, -1],[t, 0, 1],[-t, 0, -1],[-t, 0, 1]
        ];
        const v = rawV.map(p => {
          const len = Math.hypot(p[0], p[1], p[2]);
          return [p[0]/len * 1.05, p[1]/len * 1.05, p[2]/len * 1.05];
        });
        const f = [
          [0,11,5],[0,5,1],[0,1,7],[0,7,10],[0,10,11],
          [1,5,9],[5,11,4],[11,10,2],[10,7,6],[7,1,8],
          [3,9,4],[3,4,2],[3,2,6],[3,6,8],[3,8,9],
          [4,9,5],[2,4,11],[6,2,10],[8,6,7],[9,8,1]
        ];
        return {
          v, f,
          labels: ['17','12','5','9','14','20','3','11','6','18','8','15','2','19','4','7','13','16','1','10']
        };
      }

      function rotatePoint(p, rx, ry, rz) {
        let [x, y, z] = p;
        // X
        let y1 = y * Math.cos(rx) - z * Math.sin(rx);
        let z1 = y * Math.sin(rx) + z * Math.cos(rx);
        y = y1; z = z1;
        // Y
        let x2 = x * Math.cos(ry) + z * Math.sin(ry);
        let z2 = -x * Math.sin(ry) + z * Math.cos(ry);
        x = x2; z = z2;
        // Z
        let x3 = x * Math.cos(rz) - y * Math.sin(rz);
        let y3 = x * Math.sin(rz) + y * Math.cos(rz);
        return [x3, y3, z];
      }

      function drawSingleDie(cx, cy, radius, sides, rx, ry, rz, labelOverride) {
        const poly = buildPolyhedron(sides);
        const pts = poly.v.map(p => rotatePoint(p, rx, ry, rz));

        // Contact shadow directly on tabletop surface
        const shadowGrad = ctx.createRadialGradient(cx + 6, cy + radius * 1.08, 6, cx + 6, cy + radius * 1.08, radius * 1.15);
        shadowGrad.addColorStop(0, 'rgba(3, 8, 18, 0.85)');
        shadowGrad.addColorStop(0.55, 'rgba(5, 16, 36, 0.42)');
        shadowGrad.addColorStop(1, 'rgba(0, 0, 0, 0)');
        ctx.fillStyle = shadowGrad;
        ctx.beginPath();
        ctx.ellipse(cx + 6, cy + radius * 1.06, radius * 1.05, radius * 0.34, 0, 0, Math.PI * 2);
        ctx.fill();

        // Ambient sapphire refraction aura
        const aura = ctx.createRadialGradient(cx, cy, radius * 0.15, cx, cy, radius * 1.35);
        aura.addColorStop(0, 'rgba(42, 130, 224, 0.20)');
        aura.addColorStop(1, 'rgba(15, 45, 92, 0)');
        ctx.fillStyle = aura;
        ctx.beginPath();
        ctx.arc(cx, cy, radius * 1.35, 0, Math.PI * 2);
        ctx.fill();

        const faces = poly.f.map((idxs, fi) => {
          const verts = idxs.map(i => pts[i]);
          const zAvg = verts.reduce((s, p) => s + p[2], 0) / verts.length;
          const ax = verts[1][0] - verts[0][0], ay = verts[1][1] - verts[0][1], az = verts[1][2] - verts[0][2];
          const bx = verts[2][0] - verts[0][0], by = verts[2][1] - verts[0][1], bz = verts[2][2] - verts[0][2];
          const nx = ay * bz - az * by;
          const ny = az * bx - ax * bz;
          const nz = ax * by - ay * bx;
          const len = Math.hypot(nx, ny, nz) || 1;
          return { verts, nz: nz / len, nx: nx / len, ny: ny / len, zAvg, label: poly.labels[fi] || String(fi + 1) };
        });

        // Sort back-to-front (draw translucent back faces subtly for internal crystal refraction!)
        faces.sort((a, b) => a.zAvg - b.zAvg);

        // Identify front-most face for authoritative result highlight
        let topFace = faces[faces.length - 1];
        for (const f of faces) {
          if (f.nz > topFace.nz) topFace = f;
        }
        if (labelOverride) {
          const dup = faces.find(f => f !== topFace && f.label === labelOverride);
          if (dup) dup.label = topFace.label;
          topFace.label = labelOverride;
        }

        for (const f of faces) {
          const proj = f.verts.map(p => [cx + p[0] * radius, cy + p[1] * radius]);
          ctx.beginPath();
          ctx.moveTo(proj[0][0], proj[0][1]);
          for (let i = 1; i < proj.length; i++) ctx.lineTo(proj[i][0], proj[i][1]);
          ctx.closePath();

          if (f.nz <= 0) {
            // Back internal refraction facet
            ctx.fillStyle = 'rgba(10, 34, 78, 0.24)';
            ctx.fill();
            ctx.strokeStyle = 'rgba(105, 178, 245, 0.16)';
            ctx.lineWidth = 0.8;
            ctx.stroke();
            continue;
          }

          const light = Math.max(0, Math.min(1, (-f.nx * 0.45 - f.ny * 0.65 + f.nz * 0.72)));
          const isTop = f === topFace;
          const fcx = proj.reduce((s, p) => s + p[0], 0) / proj.length;
          const fcy = proj.reduce((s, p) => s + p[1], 0) / proj.length;

          const grad = ctx.createLinearGradient(proj[0][0], proj[0][1], fcx + radius * 0.3, fcy + radius * 0.3);
          if (isTop) {
            grad.addColorStop(0, 'rgba(92, 182, 255, 0.86)');
            grad.addColorStop(0.55, 'rgba(30, 102, 198, 0.84)');
            grad.addColorStop(1, 'rgba(14, 48, 108, 0.90)');
          } else {
            const alpha = 0.68 + light * 0.2;
            const r = Math.round(14 + light * 48);
            const g = Math.round(52 + light * 96);
            const b = Math.round(122 + light * 112);
            grad.addColorStop(0, `rgba(${r + 18}, ${g + 22}, ${b + 16}, ${alpha})`);
            grad.addColorStop(1, `rgba(${r}, ${g}, ${b}, ${alpha})`);
          }
          ctx.fillStyle = grad;
          ctx.fill();

          // Specular crystal bevel edge
          ctx.strokeStyle = isTop ? 'rgba(225, 244, 255, 0.92)' : `rgba(145, 206, 255, ${0.28 + light * 0.45})`;
          ctx.lineWidth = isTop ? 1.8 : 1.15;
          ctx.stroke();

          // Engraved number on front faces
          if (f.nz > 0.26) {
            const text = isTop && labelOverride ? labelOverride : f.label;
            ctx.save();
            ctx.translate(fcx, fcy);
            const scale = Math.max(0.55, f.nz);
            ctx.scale(scale, scale);
            ctx.font = isTop ? '700 32px "Playfair Display", serif' : '600 18px "Playfair Display", serif';
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            ctx.fillStyle = 'rgba(6, 18, 42, 0.72)';
            ctx.fillText(text, 1, 1.5);
            ctx.fillStyle = isTop ? '#F5EFE4' : 'rgba(218, 236, 255, 0.78)';
            ctx.fillText(text, 0, 0);
            ctx.restore();
          }
        }
      }

      function render(now) {
        ctx.clearRect(0, 0, canvas.width, canvas.height);

        let ease = 1;
        if (animT < 1) {
          animT = Math.min(1, (now - animStart) / ROLL_DURATION);
          ease = 1 - Math.pow(1 - animT, 3);
        }

        // Settled target angles align top face cleanly toward viewer
        const targetRx = -0.32;
        const targetRy = 0.08;
        const targetRz = 0.0;
        const spin = (1 - ease) * Math.PI * 3.4;
        const bounce = Math.abs(Math.sin((1 - ease) * Math.PI * 2.5)) * (1 - ease) * 32;

        const rx = targetRx + spin * 0.85;
        const ry = targetRy + spin;
        const rz = targetRz + spin * 0.35;

        const authVal = authoritativeByDie[currentDie];
        const settled = animT >= 1;

        if (currentDie === 100) {
          const tens = String(Math.floor(authVal / 10) * 10).padStart(2, '0');
          const ones = String(authVal % 10);
          drawSingleDie(canvas.width * 0.35, canvas.height * 0.50 - bounce, 92, 100, rx, ry, rz, settled ? tens : null);
          drawSingleDie(canvas.width * 0.65, canvas.height * 0.50 - bounce * 0.85, 92, 10, rx * 0.9, ry * 1.1, rz, settled ? ones : null);
        } else {
          drawSingleDie(canvas.width * 0.5, canvas.height * 0.50 - bounce, 114, currentDie, rx, ry, rz, settled ? String(authVal) : null);
        }

        if (animT < 1) {
          requestAnimationFrame(render);
        }
      }

      function triggerRoll() {
        animT = 0;
        animStart = performance.now();
        requestAnimationFrame(render);
      }

      document.querySelectorAll('.die-btn').forEach(btn => {
        btn.addEventListener('click', () => {
          document.querySelectorAll('.die-btn').forEach(b => {
            b.className = 'die-btn px-3 py-1 rounded-full font-mono text-mono-sm text-on-surface-variant hover:text-primary';
          });
          btn.className = 'die-btn px-3.5 py-1 rounded-full bg-primary/20 border border-primary font-mono text-mono-sm text-primary';
          currentDie = Number(btn.dataset.die);
          const val = authoritativeByDie[currentDie];
          rawEl.textContent = String(val);
          totalEl.textContent = String(val + 4);
          subtitleEl.textContent = `İkna Zar Atışı (D${currentDie}) • Yetkili Sonuç`;
          triggerRoll();
        });
      });

      document.getElementById('reroll-btn').addEventListener('click', triggerRoll);
      requestAnimationFrame(render);
    })();
  