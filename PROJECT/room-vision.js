/* Hayal gücü ekranı: masanın durduğu yer, bakılabilen bir mekân olarak.
   Kamera resmin içinde gezer (sürükle, kenara yaklaş, "etrafıma bakıyorum" de). Yalnız görünen yollar,
   kişiler ve duyulan sesler adıyla durur; görev, ipucu ya da en iyi hamle yazmaz (D03, K36).
   Her şey sunucunun `vision` alanından gelir; burada karar verilmez. Metin hep textContent ile yazılır. */
(() => {
  const WIDE = 16 / 9;
  const OVERSCAN = 1.08;      // resim ekrandan biraz yüksek: kamera yana kayabilsin
  const EDGE = .16;           // imleç bu paydaki kenara gelince kamera döner
  const TURN_SPEED = 420;     // px/sn, kenarda en çok
  const SWEEP_MS = 9000;      // "etrafıma bakıyorum": ağır bir tur
  const BURN_MS = 1900;       // yer değişimi: eski yerin resmi köz kenarıyla yanar
  const READ_MS = 62;         // yazı, harf başına bu kadar okunmadan geri çekilmez
  const READ_LEAST = 6500;
  const LOOKING = /(?:etraf|çevre)\S* (?:\S+ ){0,3}bak|ne(?:ler)? (?:\S+ ){0,2}gör|göz (?:gezdir|at)/i;

  const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
  const smooth = t => t * t * (3 - 2 * t);

  /** Resmin ekrandaki boyu ve kameranın gidebileceği en uzak sol kayma. */
  function frame(width, height) {
    const h = Math.max(height * OVERSCAN, width / WIDE);
    return { width: h * WIDE, height: h, reach: Math.max(0, h * WIDE - width), rise: (h - height) / 2 };
  }

  /** Resmin % x noktasını görüşün ortasına alan kamera konumu. ``extra``: sağdaki yazı sütununun örttüğü pay. */
  const aim = (x, size, view, extra = 0) => clamp(size.width * x / 100 - view / 2, 0, size.reach + extra);

  /** Bu söz okunana kadar yazı durur. */
  const readingTime = text => Math.max(READ_LEAST, 2500 + text.length * READ_MS);

  /** Yazılar üst üste binmesin: sırası gelen, çakıştığı yazının altına iner; altta yer (``floor``) yoksa üstüne çıkar.
      Kutular: {x, y, w, h}, orta nokta. */
  function spread(boxes, floor = Infinity, gap = 6) {
    const placed = [];
    for (const box of boxes) {
      const spot = { ...box, y: Math.min(box.y, floor) };
      let side = 1;
      for (let tries = 0; tries < 8; tries += 1) {
        const hit = placed.find(other => Math.abs(other.x - spot.x) < (other.w + spot.w) / 2 + gap
          && Math.abs(other.y - spot.y) < (other.h + spot.h) / 2 + gap);
        if (!hit) break;
        const step = (hit.h + spot.h) / 2 + gap + 1;
        if (hit.y + step > floor) side = -1;
        spot.y = hit.y + side * step;
      }
      placed.push(spot);
    }
    return placed;
  }

  /* --- yanan geçiş: eski resim, gürültüden eşiği geçen yerlerde köz kenarıyla yok olur --- */
  const VERTEX = "attribute vec2 p;varying vec2 u;void main(){u=vec2(p.x*.5+.5,.5-p.y*.5);gl_Position=vec4(p,0.,1.);}";
  const FRAGMENT = `precision mediump float;varying vec2 u;uniform sampler2D old;uniform float t;uniform vec2 from;
    float h(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}
    float n(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);
      return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x),f.y);}
    void main(){vec2 q=u*vec2(16./9.,1.);
      float grain=n(q*4.)*.5+n(q*11.)*.3+n(q*31.)*.2;
      float level=grain*.62+distance(q,from*vec2(16./9.,1.))*.42;
      float edge=level-t*1.25;
      if(edge<0.)discard;
      vec3 c=texture2D(old,u).rgb;
      float char_=smoothstep(.16,.02,edge),ember=smoothstep(.035,.0,edge);
      c=mix(c,vec3(.03,.018,.012),char_*.9);
      c+=vec3(1.,.42,.1)*ember*1.3+vec3(1.,.75,.4)*smoothstep(.012,.0,edge);
      gl_FragColor=vec4(c,1.);}`;

  function burner(canvas) {
    const gl = canvas.getContext("webgl", { premultipliedAlpha: false, alpha: true });
    if (!gl) return null;
    const program = gl.createProgram();
    for (const [type, code] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, code);
      gl.compileShader(shader);
      gl.attachShader(program, shader);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;
    gl.useProgram(program);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    const corner = gl.getAttribLocation(program, "p");
    gl.enableVertexAttribArray(corner);
    gl.vertexAttribPointer(corner, 2, gl.FLOAT, false, 0, 0);
    gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
    for (const [name, value] of [[gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE], [gl.TEXTURE_MIN_FILTER, gl.LINEAR]]) gl.texParameteri(gl.TEXTURE_2D, name, value);
    const at = name => gl.getUniformLocation(program, name);
    return {
      load(image, from) {
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, image);
        gl.uniform2f(at("from"), from.x / 100, from.y / 100);
      },
      draw(t) {
        gl.viewport(0, 0, canvas.width, canvas.height);
        gl.clear(gl.COLOR_BUFFER_BIT);
        gl.uniform1f(at("t"), t);
        gl.drawArrays(gl.TRIANGLES, 0, 3);
      },
    };
  }

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  const source = art => "/art/scene-" + art + ".jpg";

  function create(behind, table) {
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)");
    const stage = element("div", "vision-stage");       // resim: anlatımın ve çubukların arkasında
    stage.setAttribute("aria-hidden", "true");
    const world = element("div", "vision-world");
    const picture = element("img", "vision-picture");
    picture.alt = "";
    const fires = element("div", "vision-fires");
    world.append(picture, fires);
    const burning = element("canvas", "vision-burning");
    burning.hidden = true;
    const close = element("img", "vision-close");       // karşılaşma: kişi ekranı doldurur
    close.alt = "";
    stage.append(world, burning, close, element("i", "vision-shade"));
    stage.append(element("i", "vision-veil"));         // yazı sütununun zemini; yazı çekilince açılır
    behind.prepend(stage);

    const field = element("section", "vision-field");   // yazılar: resmin üstünde, yalnız bilgi
    field.setAttribute("aria-label", "Gördüğün yer");
    const marks = element("div", "vision-marks");
    const plate = element("p", "vision-plate");
    plate.hidden = true;
    field.append(marks, plate);
    table.append(field);
    const recall = element("button", "vision-recall", "Son sözü göster");
    recall.type = "button";
    recall.hidden = true;
    table.append(recall);

    let shown = null, signature = "", lastLine = null;
    let size = frame(1, 1), view = { width: 1, height: 1 };
    let taken = [];
    let floor = 40, ceiling = 70, lane = 0, extra = 0, resting = 0, x = 0, goal = null, zoom = 1, zoomGoal = 1, focus = { x: 50, y: 50 };
    let sweep = null, drag = null, pointer = 0, burn = null, clock = 0, running = 0;
    let flame;

    function place() {
      const top = -size.rise;
      const px = size.width * focus.x / 100, py = size.height * focus.y / 100;
      const move = "translate3d(" + -x + "px," + top + "px,0) translate(" + px + "px," + py + "px) scale(" + zoom + ") translate(" + -px + "px," + -py + "px)";
      world.style.transform = move;
      // Yazılar büyümez, yalnız yerleri resimle birlikte açılır.
      const laid = [];
      for (const mark of marks.children) {
        const at = mark.at;
        const left = px + (at.x - px) * zoom - x;
        let high = clamp(py + (at.y - py) * zoom + top, 0, view.height - floor);   // arkanda kalan yol, ayağının dibinde yazar
        // Yerin adının ve portrelerin üstüne binen yazı, onların üst kenarına çıkar.
        const w = (at.w || 0) / 2 + 8, h = (at.h || 0) / 2 + 6;
        for (const box of taken) if (left + w > box.left && left - w < box.right && high + h > box.top) high = Math.min(high, box.top - h);
        const out = left - (at.w || 0) / 2 < 6 || left + (at.w || 0) / 2 > lane - 12;
        // Yukarı itilen yazı başka bir yazının üstüne düşmez: onun da üstüne çıkar.
        for (let tries = 0; !out && tries < laid.length; tries += 1) {
          const hit = laid.find(other => Math.abs(other.left - left) < other.w + w - 8 && Math.abs(other.high - high) < other.h + h - 6);
          if (!hit) break;
          high = hit.high - hit.h - h + 5;
        }
        if (!out) laid.push({ left, high, w, h });
        mark.style.transform = "translate3d(" + left + "px," + high + "px,0) translate(-50%,-50%)";
        // Yazı konuşma sütununa taşmaz: kenarı sütuna değen etiket sütunun arkasında kalmış sayılır.
        mark.classList.toggle("is-out", out || high < ceiling);
      }
    }

    function settle() {
      const nodes = [...marks.children];
      spread(nodes.map(node => ({ x: size.width * node.spot.x / 100, y: size.height * node.spot.y / 100, w: node.offsetWidth, h: node.offsetHeight })), view.height - floor + size.rise)
        .forEach((box, index) => { nodes[index].at = box; });
    }

    function fit() {
      const box = field.getBoundingClientRect();
      if (!box.width || !box.height) return;
      const middle = size.width > 1 ? (x + (lane || view.width) / 2) / size.width * 100 : focus.x;
      const away = document.body.classList.contains("is-withdrawn");
      view = { width: box.width, height: box.height };
      size = frame(view.width, view.height);
      const narrow = window.innerWidth < 960;
      floor = narrow ? (away ? 236 : 74) : 40;   // telefonda resmin altında yerin adı, yazı çekilince konuşma çubuğu durur
      const column = document.getElementById("utterance-text").getBoundingClientRect();
      ceiling = narrow ? 128 : 70;                 // üstte menü, telefonda bir de grup durur
      taken = narrow ? [] : ["scene-title", "party"].map(id => document.getElementById(id)?.getBoundingClientRect())
        .filter(rect => rect?.width && rect.height)
        .map(rect => ({ left: rect.left - box.left, right: rect.right - box.left, top: rect.top - box.top }));
      lane = narrow || away || !column.width ? view.width : Math.min(view.width, column.left - box.left);
      extra = (view.width - lane) * .8;   // yazı dururken kamera sütunun arkasına kadar kayabilir
      stage.style.width = view.width + "px";
      stage.style.height = view.height + "px";
      stage.style.top = box.top + "px";
      world.style.width = size.width + "px";
      world.style.height = size.height + "px";
      x = aim(middle, size, lane, extra);
      settle();
      place();
    }

    const look = to => { goal = aim(to, size, lane, extra); wake(); };

    /* Yazı okununca geri çekilir, mekân bütün ekranı alır. Yeni söz, sütuna gelen imleç ya da düğme geri getirir. */
    function withdraw(on) {
      if (document.body.classList.contains("is-withdrawn") === on) return;
      const middle = (x + lane / 2) / size.width * 100;
      const from = x;
      document.body.classList.toggle("is-withdrawn", on);
      recall.hidden = !on;
      fit();
      if (window.innerWidth >= 960) { x = from; look(middle); }
    }
    const hovers = window.matchMedia("(hover: hover)");   // dokunmatikte son dokunulan yer "hover" kalır
    const busy = () => document.hidden || document.querySelector(".dice-stage:not([hidden]), #prose-skip:not([hidden]), #drawer-toggle:checked" + (hovers.matches ? ", .narration-body:hover" : ""))
      || document.body.classList.contains("in-combat");
    function rest(wait) {
      clearTimeout(resting);
      resting = setTimeout(() => { if (busy()) rest(1500); else if (shown) withdraw(true); }, wait);
    }
    const story = document.querySelector(".narration-body");
    function read() {
      withdraw(false);
      rest(readingTime(story.lastElementChild ? document.getElementById("scene-narration").textContent : ""));
    }
    recall.addEventListener("click", read);
    story.addEventListener("pointerenter", event => { if (event.pointerType === "mouse") read(); });
    story.addEventListener("focusin", read);

    function tick(now) {
      running = 0;
      const dt = Math.min(.05, (now - clock) / 1000);
      clock = now;
      let busy = false;
      if (burn) busy = blaze(now);
      if (sweep) {
        const t = (now - sweep.start) / SWEEP_MS;
        if (t >= 1) { x = sweep.home; sweep = null; }
        else {
          // Bir uca, öbür uca, sonra bakılan yere: baş çevirir gibi.
          const [a, b] = t < .28 ? [sweep.home, sweep.first] : t < .78 ? [sweep.first, sweep.second] : [sweep.second, sweep.home];
          const k = t < .28 ? t / .28 : t < .78 ? (t - .28) / .5 : (t - .78) / .22;
          x = a + (b - a) * smooth(k);
          busy = true;
        }
      } else if (goal !== null) {
        x += (goal - x) * Math.min(1, dt * 3.2);
        if (Math.abs(goal - x) < .4) { x = goal; goal = null; } else busy = true;
      } else if (pointer && !drag) {
        x = clamp(x + pointer * TURN_SPEED * dt, 0, size.reach + extra);
        busy = true;
      }
      if (Math.abs(zoomGoal - zoom) > .0008) { zoom += (zoomGoal - zoom) * Math.min(1, dt * 1.7); busy = true; } else zoom = zoomGoal;
      place();
      if (busy) wake();
    }
    function wake() {
      if (running) return;
      clock = performance.now();
      running = requestAnimationFrame(tick);
    }

    function blaze(now) {
      const t = (now - burn.start) / BURN_MS;
      if (t >= 1) { burning.hidden = true; burn = null; return false; }
      burn.draw(smooth(t));
      return true;
    }

    /* Eski resim olduğu yerde, çıkılan kapıya doğru yanar; altında yeni yer durur. */
    function leave(old, from) {
      if (calm.matches || !old.complete || !old.naturalWidth) return;
      burning.width = Math.min(1280, Math.round(size.width));
      burning.height = Math.round(burning.width / WIDE);
      burning.style.width = size.width + "px";
      burning.style.height = size.height + "px";
      burning.style.setProperty("--from", from.x + "% " + from.y + "%");
      burning.style.transform = "translate3d(" + -x + "px," + -size.rise + "px,0)";
      if (flame === undefined) flame = burner(burning);
      burning.hidden = false;
      burning.classList.remove("is-leaving");
      void burning.offsetWidth;
      burning.classList.add("is-leaving");
      if (!flame) { setTimeout(() => { burning.hidden = true; }, BURN_MS); return; }
      flame.load(old, from);
      flame.draw(0);
      burn = { start: performance.now(), draw: flame.draw };
      wake();
    }

    /* Yazılar bilgidir, düğme değildir: ne yapılacağını oyuncu kendi sözüyle söyler. */
    function mark(kind, spot, text) {
      const node = element("span", "vision-" + kind, text);
      node.spot = spot;
      return node;
    }

    function label(vision) {
      const passing = [...vision.hears.map(item => ["sound", item]), ...vision.sees.map(item => ["sight", item])];
      const nodes = [
        ...vision.people.map(person => mark("person", person, person.name)),
        ...vision.ways.map(way => mark("way", way, way.label)),
        ...passing.map(([kind, item], index) => {
          const node = mark(kind, item, item.text);
          node.style.setProperty("--turn", index);
          return node;
        }),
      ];
      marks.replaceChildren(...nodes);
      settle();
    }

    function kindle(list) {
      fires.replaceChildren(...list.map(([left, top, wide], index) => {
        const node = element("i");
        node.style.left = left + "%";
        node.style.top = top + "%";
        node.style.width = wide + "%";
        node.style.setProperty("--beat", (1.7 + index * .37 % 1.1).toFixed(2) + "s");
        return node;
      }));
    }

    function render(scene, player) {
      const vision = scene?.id === "alley" ? scene.vision : null;
      document.body.classList.toggle("has-vision", Boolean(vision));
      stage.hidden = field.hidden = !vision;
      if (!vision) { shown = null; signature = ""; clearTimeout(resting); withdraw(false); return; }
      if (view.width <= 1) fit();
      const first = !shown;
      const moved = first || shown.place !== vision.place || shown.visit !== vision.visit;
      if (first || shown.art !== vision.art) {
        const from = vision.door ? { x: vision.door[0], y: vision.door[1] } : { x: shown?.focus ?? 50, y: 55 };
        // Karanlıktan yeni yere geçerken eski yer bir an aydınlanmasın.
        if (!first && !(shown.off && !shown.framed)) leave(picture, from);
        picture.src = source(vision.art);
        kindle(vision.fires);
      }
      if (moved) {
        // Yeni yerin yazıları, resim yerine oturduktan sonra belirir.
        marks.classList.remove("is-new");
        void marks.offsetWidth;
        if (!first) marks.classList.add("is-new");
        sweep = goal = null;
        focus = { x: vision.focus, y: 55 };
        x = aim(vision.focus, size, lane, extra);
        zoom = calm.matches || first ? 1 : 1.12;   // içeri girince bakış yerine oturur
        zoomGoal = 1;
      }
      const key = JSON.stringify([vision.ways, vision.people, vision.hears, vision.sees]);
      if (key !== signature) { signature = key; label(vision); }

      const meeting = vision.meeting;
      if (meeting) {
        if (shown?.meeting?.name !== meeting.name || moved) close.src = source(meeting.art);
        plate.textContent = meeting.name;
        plate.dataset.where = vision.name;   // karşındaki kişi öne çıkınca nerede olduğun kaybolmaz
      }
      plate.hidden = !meeting;
      document.body.classList.toggle("is-met", Boolean(meeting));
      document.body.classList.toggle("is-off", vision.off && !vision.framed);
      document.body.classList.toggle("is-dawn", vision.light === "dawn");

      const lines = scene.messages || [];
      const last = lines.at(-1);
      const news = first || moved || (last && last.id !== lastLine);
      if (last && last.id !== lastLine && last.author === "dm" && !moved && !meeting) {
        const asked = lines.findLast(line => line.author !== "dm");
        const voices = (scene.voices?.[last.id] || []).map(voice => voice.name);
        const alone = vision.people.length === 1 && /[“"]/.test(last.text) ? vision.people[0] : null;
        const speaker = vision.people.find(person => voices.includes(person.name)) || alone;
        if (speaker) {
          // Konuşan kişiye yaklaşılır; söz sürerken yüzü ekranın ortasındadır.
          focus = { x: speaker.x, y: speaker.y };
          zoomGoal = calm.matches ? 1 : 1.5;
          look(speaker.x);
        } else {
          zoomGoal = 1;
          if (asked && LOOKING.test(asked.text) && !calm.matches && size.reach + extra) {
            const far = size.reach + extra, near = x > far / 2 ? far : 0;
            sweep = { start: performance.now(), home: aim(vision.focus, size, lane, extra), first: near, second: size.reach + extra - near };
          }
        }
      }
      if (last) lastLine = last.id;
      shown = vision;
      if (news) read();
      place();
      wake();
    }

    field.addEventListener("pointerdown", event => {
      if (event.button > 0) return;
      drag = { from: event.clientX, x };
      sweep = goal = null;
      zoomGoal = 1;
      field.setPointerCapture?.(event.pointerId);
      field.classList.add("is-held");
    });
    field.addEventListener("pointermove", event => {
      if (drag) { x = clamp(drag.x - (event.clientX - drag.from), 0, size.reach + extra); wake(); return; }
      if (event.pointerType !== "mouse") return;
      const at = event.clientX / lane;
      const turn = at < EDGE ? at / EDGE - 1 : at > 1 - EDGE ? (at - 1 + EDGE) / EDGE : 0;
      pointer = turn;
      if (pointer) { sweep = goal = null; wake(); }
    });
    const release = () => { drag = null; field.classList.remove("is-held"); };
    field.addEventListener("pointerup", release);
    field.addEventListener("pointercancel", release);
    field.addEventListener("pointerleave", () => { pointer = 0; });
    const sizes = new ResizeObserver(fit);
    sizes.observe(field);
    sizes.observe(document.getElementById("utterance-text"));   // sütun sonradan açılır
    window.addEventListener("resize", fit);
    document.fonts?.ready.then(() => { settle(); place(); });
    return { render };
  }

  window.roomVision = { create };
  window.roomVisionMath = { frame, aim, spread, readingTime, LOOKING };
})();
