/* Küllerin Mirası: girişten ilk sahneye kadar tek sayfa, tek kamera. Kırılan aydan yağan kül sayfada söze, haritaya ve
   yola dönüşür; oyuncunun kendi cümlesi çözülüp maceranın yerine akar, orada sahnenin çizimi olur ve boyanır.
   Bu dosya yalnız resmi çizer. Hangi ekranın açık olduğunu sayfadan okur (`stage`), oyunun işleyişine karışmaz:
   WebGL yoksa ya da oyuncu hareketi azaltmışsa ekranlar düz parşömenle aynen çalışır. */
(function () {
  /* Sayfanın düzlemi: harita 1600 x 1000, altında yazı için boş alan. Kamera {x, y, h}; h görünen yükseklik. */
  const PLACES = { map: { x: 800, y: 580, h: 1270 }, blank: { x: 800, y: 1960, h: 900 } };
  const CLOSE_UPS = { Veradan: [110, 430, 660], Skarvheim: [290, 20, 1000], Caerwen: [490, 322, 430], Asterion: [560, 240, 960], Mirzahar: [520, 545, 720], Drael: [1040, 500, 560] };
  const GRAINS = 24000, SHOT = 96;      // SHOT: sahne çiziminin haritadaki genişliği
  const MOST_PIXELS = 2300000;
  /** Çizimi ekran kartı yerine işlemci mi yapıyor? Tarayıcı bunu her zaman kendisi bildirmez, adından anlaşılır. */
  const SOFTWARE = /swiftshader|llvmpipe|softpipe|software|basic render/i;
  function onProcessor(gl) {
    const names = gl.getExtension("WEBGL_debug_renderer_info");
    return SOFTWARE.test(String(gl.getParameter(names ? names.UNMASKED_RENDERER_WEBGL : gl.RENDERER)));
  }

  const ease = t => t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
  const clamp = (value, low = 0, high = 1) => Math.min(Math.max(value, low), high);
  /** İki kamera arası: yükseklik oranla değişir, yoksa yakınlaşma sona doğru hızlanıyor görünür. Saf işlev. */
  function between(a, b, t) {
    const h = a.h * Math.pow(b.h / a.h, t);
    const share = Math.abs(b.h - a.h) < 1 ? t : (a.h - h) / (a.h - b.h);
    return { x: a.x + (b.x - a.x) * share, y: a.y + (b.y - a.y) * share, h };
  }
  /** Sözden maceranın yerine giden kıvrımlı yol. Saf işlev. */
  function route(from, to, count = 90) {
    const points = [];
    for (let i = 0; i <= count; i++) {
      const t = i / count, u = 1 - t, sway = Math.sin(t * Math.PI * 3) * 70 * u * Math.min(1, t * 4);
      points.push([u * u * from[0] + 2 * u * t * (from[0] * .35 + to[0] * .65 + 240) + t * t * to[0] + sway, u * u * from[1] + 2 * u * t * (from[1] * .4 + to[1] * .6) + t * t * to[1]]);
    }
    return points;
  }
  /** Hangi ekran açık: sayfanın yeri. Oyun masası açıksa boş döner. */
  function stage(open) {
    if (open("lore")) return "map";
    if (open("intro")) return "land";
    if (open("creator") || open("selves") || open("solo-lobby")) return "blank";
    return "";
  }

  const QUAD = `#version 300 es
in vec2 p; out vec2 uv; void main(){ uv=p*.5+.5; gl_Position=vec4(p,0.,1.); }`;
  const NOISE = `
float hash(vec2 p){ vec3 q=fract(vec3(p.xyx)*.1031); q+=dot(q,q.yzx+33.33); return fract((q.x+q.y)*q.z); }
float noise(vec2 p){ vec2 i=floor(p),f=fract(p); f=f*f*(3.-2.*f); return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+vec2(1,1)),f.x),f.y); }
float fbm(vec2 p){ float s=0.,a=.5; for(int i=0;i<5;i++){ s+=a*noise(p); p=mat2(1.6,1.2,-1.2,1.6)*p; a*=.5; } return s; }`;
  /* Kâğıt bir kez pişirilir: rgb rengi, a kabartısı. */
  const BAKE = `#version 300 es
precision highp float; in vec2 uv; out vec4 o; ${NOISE}
void main(){ vec2 p=uv*vec2(26.,30.); float cloud=fbm(p*.32+7.), stain=fbm(p*.9+fbm(p*.5)*2.), fiber=noise(vec2(p.x*9.+fbm(p*2.)*5.,p.y*46.))*.7+noise(vec2(p.x*44.,p.y*8.+fbm(p*2.)*4.))*.3;
 float fleck=smoothstep(.80,.92,noise(p*13.))*smoothstep(.5,.8,noise(p*2.1+9.)), fold=abs(fbm(p*.55+3.)-.5);
 vec3 c=mix(vec3(.87,.785,.63),vec3(.79,.685,.52),smoothstep(.25,.8,cloud)); c*=.945+.10*stain; c*=.95+.10*fiber; c=mix(c,vec3(.42,.27,.15),fleck*.30); c*=mix(.93,1.,smoothstep(0.,.018,fold));
 o=vec4(c, .55*stain+.25*fiber+.2*smoothstep(0.,.05,fold)); }`;
  const PAGE = `#version 300 es
precision highp float; in vec2 uv; out vec4 o; ${NOISE}
uniform sampler2D paper,map,near,scene; uniform vec2 res; uniform vec3 cam; uniform float time,drawn,close,paint,whole,flick,fade; uniform vec3 box; uniform vec4 shot; uniform float shotRatio;
float lum(vec3 c){ return dot(c,vec3(.3,.59,.11)); }
vec3 chart(vec3 page, sampler2D t, vec2 q, float ink, float wash){ vec3 c=texture(t,q).rgb, soft=textureLod(t,q,4.5).rgb; float line=smoothstep(.012,.15,lum(soft)-lum(c)); float sea=smoothstep(.0,.10,soft.b-soft.r);
 vec3 tone=mix(soft/vec3(.64,.52,.37),vec3(1.),sea); vec3 r=page*mix(vec3(1.),mix(tone,vec3(lum(tone)),.12),wash*.86); r=mix(r,vec3(.235,.325,.40)*(.55+lum(page)*.95),sea*wash*.84); return mix(r,vec3(.15,.085,.05),line*ink*.92); }
float edges(vec2 q, vec2 px){ float a=lum(textureLod(scene,q+px*vec2(-1,-1),1.).rgb),b=lum(textureLod(scene,q+px*vec2(1,-1),1.).rgb),c=lum(textureLod(scene,q+px*vec2(-1,1),1.).rgb),d=lum(textureLod(scene,q+px*vec2(1,1),1.).rgb); float l=(a+b+c+d)*.25+.045; return length(vec2(d-a,c-b))/l; }
void main(){ float ratio=res.x/res.y; vec2 s=(uv-.5)*vec2(ratio,-1.); vec2 w=cam.xy+s*cam.z;
 vec2 sheet=(w-vec2(-560.,-330.))/vec2(2720.,3140.); float rag=(fbm(w*.018)-.5)*46.+(noise(w*.16)-.5)*9.; vec2 e=min(w-vec2(-560.,-330.),vec2(2160.,2810.)-w); float inside=min(e.x,e.y)+rag;
 vec4 pap=texture(paper,sheet*vec2(1.,1.)); vec4 fine=texture(paper,w*.0021); vec3 bare, page=mix(pap.rgb,pap.rgb*fine.rgb/vec3(.80,.70,.54),.55); float h=pap.a*.6+fine.a*.4;
 float hx=texture(paper,w*.0021+vec2(.0009,0)).a-fine.a, hy=texture(paper,w*.0021+vec2(0,.0009)).a-fine.a;
 page*=1.+(hx+hy)*1.7; page*=mix(.52,1.,smoothstep(0.,90.,inside)); bare=page;
 vec2 q=w/vec2(1600.,1000.); float rim=smoothstep(0.,70.,min(min(w.x+90.,1690.-w.x),min(w.y+80.,1100.-w.y))+(fbm(w*.0065+3.)-.62)*230.+(fbm(w*.05)-.5)*26.);
 if(rim>0.&&drawn>0.){ float front=length((w-vec2(800.,470.))/vec2(1.15,.85))/760.*.62+fbm(w*.009)*.5; float ink=smoothstep(front,front+.05,drawn*1.3)*rim, wash=smoothstep(front+.16,front+.55,drawn*1.62)*rim; vec3 m=chart(page,map,clamp(q,0.,1.),ink,wash);
  if(close>0.){ vec2 n=(w-box.xy)/vec2(box.z,box.z*.625); vec2 d=min(n,1.-n); float k=close*smoothstep(0.,.10,min(d.x,d.y)); if(k>0.) m=mix(m,chart(page,near,clamp(n,0.,1.),ink,wash),k); } page=m; }
 float lit=1.; vec3 art=vec3(0.);
 if(shot.w>0.){ vec2 n=(w-shot.xy)/vec2(shot.z,shot.z/shotRatio)+.5; vec2 d=min(n,1.-n); float grain=fbm(n*vec2(9.,6.)*1.6+4.), feather=smoothstep(.0,.16,min(d.x,d.y)+(grain-.5)*.16); feather=mix(feather,step(0.,min(d.x,d.y)),whole);
  if(feather>0.){ vec2 px=vec2(1.)/vec2(textureSize(scene,0)); float far=length((n-vec2(.5,.52))*vec2(1.2,1.)); float line=smoothstep(.16,.55,edges(n,px*1.5)); float ink=smoothstep(far*.8+grain*.35,far*.8+grain*.35+.12,shot.w*1.35); art=texture(scene,n).rgb; page=mix(page,bare,feather*smoothstep(far*.7+grain*.3,far*.7+grain*.3+.3,shot.w*1.4)*.96);
   float dark=smoothstep(.20,.02,lum(textureLod(scene,n,2.).rgb)); vec3 sketch=mix(page*vec3(.97,.95,.92),vec3(.13,.08,.05),clamp(line+dark*.38*noise(vec2(n.x*340.+n.y*260.,n.y*60.)),0.,1.)*.92); float run=far*.62+grain*.62; float wet=smoothstep(run,run+.16,paint*1.5); float rimwet=smoothstep(run-.03,run+.03,paint*1.5)*(1.-wet);
   page=mix(page,sketch,feather*ink); page=mix(page,page*vec3(.62,.50,.40),rimwet*feather*.6); page=mix(page,art,wet*feather); lit=1.-wet*feather; } }
 vec3 wood=vec3(.075,.045,.028)*(.6+.9*fbm(vec2(w.x*.004,w.y*.07)))+vec3(.02,.011,.006)*noise(vec2(w.x*.02,w.y*.5)); wood*=smoothstep(-260.,10.,-inside)*.0+mix(.35,1.,smoothstep(0.,130.,-inside));
 vec3 c=mix(wood,page,smoothstep(-1.5,1.5,inside*(1100./cam.z)));
 vec2 l=s-vec2(-.18+sin(time*.21)*.03,-.12+cos(time*.17)*.02); float pool=exp(-dot(l*vec2(.86,1.12),l*vec2(.86,1.12))*1.5); vec3 warm=mix(vec3(.34,.26,.20),vec3(1.10,1.02,.90),pool)*(1.+flick*.05);
 float drift=fbm(vec2(s.x*1.3+time*.035,s.y*1.6-time*.02)); warm*=.90+.18*drift; c*=mix(vec3(1.),warm,lit);
 c+=(hash(gl_FragCoord.xy+fract(time)*61.)-.5)*.014; float dust=fbm(s*5.+w.yx*0.)*.9+.05, a=smoothstep(dust,dust+.22,fade*1.22); c+=vec3(1.,.30,.05)*pow(4.*a*(1.-a),3.)*.75*lit; c*=mix(.35,1.,smoothstep(.0,.9,a)); o=vec4(c*a,a); }`;
  const GRAIN = `#version 300 es
precision highp float; in vec3 a,b; in vec4 r; uniform vec2 res; uniform vec3 cam; uniform float t,time,alpha,size; out float v; out float hot;
vec2 place(vec3 q){ if(q.z<.5) return q.xy; vec2 s=(q.xy-cam.xy)/cam.z; return vec2(s.x*res.y/res.x+.5,s.y+.5); }
void main(){ float k=clamp((t*(1.+.55)-r.x*.55),0.,1.); float e=k*k*(3.-2.*k); vec2 p=mix(place(a),place(b),e); float air=sin(k*3.14159); float turn=r.y*6.283+time*.6+k*5.; vec2 gust=vec2(cos(turn+p.y*7.),sin(turn*1.3+p.x*6.))*(.02+.075*r.z)*air; gust+=vec2(.05,-.055)*air*r.w; p+=gust;
 hot=air*step(.80,r.w); v=alpha*mix(.55,1.,r.z)*smoothstep(0.,.02,a.z<0.?k:1.); gl_Position=vec4(p.x*2.-1.,1.-p.y*2.,0.,1.); gl_PointSize=size*(.55+r.z*1.0)*(1.+air*1.1); }`;
  const SPECK = `#version 300 es
precision highp float; in float v; in float hot; out vec4 o; void main(){ vec2 d=gl_PointCoord-.5; float m=smoothstep(.5,.18,length(d))*v; vec3 c=mix(vec3(.13,.08,.05),vec3(1.,.50,.14),hot*.85); o=vec4(c*m,m*(1.-hot*.55)); }`;
  const ROAD = `#version 300 es
in vec3 p; uniform vec2 res; uniform vec3 cam; out float at; void main(){ vec2 s=(p.xy-cam.xy)/cam.z; at=p.z; gl_Position=vec4(s.x*res.y/res.x*2.,-s.y*2.,0.,1.); }`;
  const INKED = `#version 300 es
precision highp float; in float at; uniform float head,alpha; out vec4 o; void main(){ float m=smoothstep(head,head-.004,at)*alpha; o=vec4(vec3(.36,.085,.05)*m,m); }`;

  function create(doc, win) {
    const calm = win.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    const byId = id => doc.getElementById(id);
    const open = id => { if (id === "solo-lobby") return doc.body.classList.contains("is-solo") && open("lobby-panel"); const node = byId(id); return Boolean(node) && !node.hidden && !node.closest("[hidden]"); };
    let canvas = null, gl = null, tools = null, broken = false, frame = 0, scale = 1, slow = 0, stuck = 0, last = 0;
    let at = { ...PLACES.map }, where = "", place = null, shown = "";
    const now = { drawn: 0, close: 0, paint: 0, whole: 0, shot: 0, fade: 0, t: 1, alpha: 0, head: 0, road: 0 };
    const moves = new Map();
    let shotAt = [800, 500], shotRatio = 16 / 9, nearBox = [0, 0, 1600], diving = null, line = null;

    /* ------------------------------------------------------------ çizim */

    function program(vertex, fragment) {
      const made = gl.createProgram();
      for (const [kind, text] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
        const shader = gl.createShader(kind);
        gl.shaderSource(shader, text);
        gl.compileShader(shader);
        gl.attachShader(made, shader);
      }
      gl.linkProgram(made);
      if (!gl.getProgramParameter(made, gl.LINK_STATUS)) throw new Error("page shader");
      const spots = {};
      return { made, at: name => spots[name] ??= gl.getUniformLocation(made, name) };
    }
    function texture(pixel) {
      const made = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, made);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(pixel));
      return made;
    }
    function soften(repeat) {
      gl.generateMipmap(gl.TEXTURE_2D);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
      for (const side of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, side, repeat ? gl.MIRRORED_REPEAT : gl.CLAMP_TO_EDGE);
    }
    const pictures = new Map();
    /** Resmi indirir ve dokuya yazar; inmezse boş döner, akış sürer. */
    function load(slot, url) {
      const key = slot + url;
      if (!pictures.has(key)) pictures.set(key, new Promise(done => {
        const image = new win.Image();
        image.onload = () => {
          if (gl) {
            gl.bindTexture(gl.TEXTURE_2D, tools[slot]);
            gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, image);
            soften(false);
          }
          done(image);
        };
        image.onerror = () => done(null);
        image.src = url;
      }));
      return pictures.get(key);
    }
    function start() {
      if (canvas || broken) return !broken;
      canvas = doc.createElement("canvas");
      canvas.id = "ash";
      canvas.className = "ash";
      canvas.setAttribute("aria-hidden", "true");
      try {
        // Ekran kartı yoksa (yazılım çizimi) sayfa takılır; o bilgisayarda ekranlar düz parşömenle çalışır.
        gl = canvas.getContext("webgl2", { alpha: true, premultipliedAlpha: true, antialias: true, failIfMajorPerformanceCaveat: true });
        if (!gl || onProcessor(gl)) throw new Error("webgl2");
        const quad = gl.createBuffer(), lay = gl.createVertexArray();
        gl.bindVertexArray(lay);
        gl.bindBuffer(gl.ARRAY_BUFFER, quad);
        gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
        gl.enableVertexAttribArray(0);
        gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
        tools = { lay, page: program(QUAD, PAGE), grain: program(GRAIN, SPECK), road: program(ROAD, INKED),
          paper: texture([200, 170, 120, 128]), map: texture([163, 133, 95, 255]), near: texture([163, 133, 95, 255]), scene: texture([20, 16, 14, 255]) };
        const bake = program(QUAD, BAKE), wide = 1536, target = gl.createFramebuffer();
        gl.bindTexture(gl.TEXTURE_2D, tools.paper);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, wide, wide, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
        gl.bindFramebuffer(gl.FRAMEBUFFER, target);
        gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tools.paper, 0);
        gl.viewport(0, 0, wide, wide);
        gl.useProgram(bake.made);
        gl.drawArrays(gl.TRIANGLES, 0, 3);
        gl.bindFramebuffer(gl.FRAMEBUFFER, null);
        soften(true);
        tools.dust = gl.createVertexArray();
        gl.bindVertexArray(tools.dust);
        tools.a = gl.createBuffer(); tools.b = gl.createBuffer(); tools.r = gl.createBuffer();
        for (const [name, count] of [["a", 3], ["b", 3], ["r", 4]]) {
          const slot = gl.getAttribLocation(tools.grain.made, name);
          gl.bindBuffer(gl.ARRAY_BUFFER, tools[name]);
          gl.bufferData(gl.ARRAY_BUFFER, name === "r" ? Float32Array.from({ length: GRAINS * 4 }, Math.random) : new Float32Array(GRAINS * count), gl.DYNAMIC_DRAW);
          gl.enableVertexAttribArray(slot);
          gl.vertexAttribPointer(slot, count, gl.FLOAT, false, 0, 0);
        }
        tools.path = gl.createVertexArray();
        tools.strip = gl.createBuffer();
        gl.bindVertexArray(tools.path);
        gl.bindBuffer(gl.ARRAY_BUFFER, tools.strip);
        const slot = gl.getAttribLocation(tools.road.made, "p");
        gl.enableVertexAttribArray(slot);
        gl.vertexAttribPointer(slot, 3, gl.FLOAT, false, 0, 0);
      } catch {
        broken = true;
        gl = null;
        return false;
      }
      canvas.addEventListener("webglcontextlost", quit);
      doc.body.prepend(canvas);
      return true;
    }
    /** Çizim sürdürülemiyor: açık ekran düz parşömende kalır, bekleyen her hareket hemen biter. */
    function quit() {
      if (broken) return;
      broken = true;
      gl = null;
      const pending = [...moves.values()];
      moves.clear();
      for (const move of pending) move.done();
      if (diving) leave();
      canvas.remove();
    }
    function fitCanvas() {
      const wide = win.innerWidth, tall = win.innerHeight, dense = Math.min(win.devicePixelRatio || 1, Math.sqrt(MOST_PIXELS / (wide * tall))) * scale;
      const w = Math.round(wide * dense), h = Math.round(tall * dense);
      if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    }
    function put(tool, names) {
      gl.useProgram(tool.made);
      for (const [name, value] of Object.entries(names)) {
        const spot = tool.at(name);
        if (!Array.isArray(value)) gl.uniform1f(spot, value);
        else gl["uniform" + value.length + "fv"](spot, value);
      }
    }
    function draw(time) {
      frame = 0;
      if (!gl) return;
      for (const [name, move] of moves) {
        const t = clamp((time - move.from) / move.span);
        move.step(ease(t), t);
        if (t >= 1) { moves.delete(name); move.done(); }
      }
      // Yavaş ekran kartında çözünürlük kendiliğinden düşer; sayfa akıcı kalır.
      const gap = time - last;
      last = time;
      if (gap > 30 && gap < 400) slow += 1; else if (slow) slow -= 1;
      if (slow > 24 && scale > .5) { scale *= .8; slow = 0; }
      // Kare saniyenin dörtte birinden uzun sürüyorsa çözünürlük kurtarmaz: çizim bırakılır (arka sekmenin uzun boşluğu sayılmaz).
      stuck = gap > 250 && gap < 5000 ? stuck + 1 : 0;
      if (stuck > 5) { quit(); return; }
      fitCanvas();
      const res = [canvas.width, canvas.height], cam = [at.x, at.y, at.h], seconds = time / 1000;
      gl.viewport(0, 0, ...res);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      const flick = Math.sin(seconds * 7.3) * .4 + Math.sin(seconds * 12.7) * .3 + Math.sin(seconds * 2.9) * .3;
      put(tools.page, { res, cam, time: seconds, drawn: now.drawn, close: now.close, paint: now.paint, whole: now.whole, fade: now.fade, flick,
        box: nearBox, shot: [...shotAt, SHOT, now.shot], shotRatio });
      ["paper", "map", "near", "scene"].forEach((name, unit) => {
        gl.activeTexture(gl.TEXTURE0 + unit);
        gl.bindTexture(gl.TEXTURE_2D, tools[name]);
        gl.uniform1i(tools.page.at(name), unit);
      });
      gl.activeTexture(gl.TEXTURE0);
      gl.bindVertexArray(tools.lay);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
      if (line && now.road > 0) {
        put(tools.road, { res, cam, head: now.head, alpha: now.road * now.fade });
        gl.bindVertexArray(tools.path);
        gl.drawArrays(gl.TRIANGLE_STRIP, 0, line.count);
      }
      if (now.alpha > 0) {
        put(tools.grain, { res, cam, t: now.t, time: seconds, alpha: now.alpha * now.fade, size: res[1] / 900 * 2.3 });
        gl.bindVertexArray(tools.dust);
        gl.drawArrays(gl.POINTS, 0, GRAINS);
      }
      if (now.fade > 0 || moves.size) frame = win.requestAnimationFrame(draw);
      else canvas.hidden = true;
    }
    function wake() {
      canvas.hidden = false;
      if (!frame) { last = win.performance.now(); frame = win.requestAnimationFrame(draw); }
    }
    /** Bir değeri zaman içinde taşır; aynı ada yeni hareket eskisinin yerini alır. */
    function move(name, span, step) {
      moves.get(name)?.done();
      return new Promise(done => {
        if (calm || !gl || doc.hidden) { moves.delete(name); step(1, 1); done(); if (gl) wake(); return; }
        moves.set(name, { from: win.performance.now(), span, step, done });
        wake();
      });
    }
    const to = (key, value, span) => { const from = now[key]; return move(key, span, t => { now[key] = from + (value - from) * t; }); };
    const travel = (goal, span) => { const from = { ...at }; return move("camera", span, t => { at = between(from, goal, t); }); };

    /* ------------------------------------------------------------ kül */

    /** Ekrandaki yazının mürekkepli noktaları (0-1 ekran oranı). */
    function lettersOf(nodes) {
      const wide = win.innerWidth, tall = win.innerHeight, board = doc.createElement("canvas");
      board.width = wide; board.height = tall;
      const pen = board.getContext("2d", { willReadFrequently: true });
      const range = doc.createRange();
      for (const node of nodes) {
        const style = win.getComputedStyle(node);
        pen.font = style.fontStyle + " " + style.fontWeight + " " + style.fontSize + " " + style.fontFamily;
        pen.textBaseline = "alphabetic";
        const walk = doc.createTreeWalker(node, 4);
        while (walk.nextNode()) {
          const text = walk.currentNode;
          for (const word of text.data.matchAll(/\S+/g)) {
            range.setStart(text, word.index);
            range.setEnd(text, word.index + word[0].length);
            const box = range.getBoundingClientRect();
            if (box.bottom < 0 || box.top > tall) continue;
            const size = pen.measureText(word[0]), rise = size.fontBoundingBoxAscent, fall = size.fontBoundingBoxDescent;
            pen.fillText(word[0], box.left, box.top + (box.height - rise - fall) / 2 + rise);
          }
        }
      }
      return dark(pen, wide, tall, 3, (pixels, i) => pixels[i + 3] > 110).map(([x, y]) => [x / wide, y / tall, 0]);
    }
    function dark(pen, wide, tall, step, hit) {
      const pixels = pen.getImageData(0, 0, wide, tall).data, found = [];
      const stride = wide * tall > 400000 ? 1 : step > 2 ? 1 : step;
      for (let y = 0; y < tall; y += stride) for (let x = 0; x < wide; x += stride) if (hit(pixels, (y * wide + x) * 4)) found.push([x, y]);
      return found;
    }
    function sketchOf(image, wide, tall, hit) {
      const board = doc.createElement("canvas");
      board.width = wide; board.height = tall;
      const pen = board.getContext("2d", { willReadFrequently: true });
      pen.drawImage(image, 0, 0, wide, tall);
      return dark(pen, wide, tall, 1, hit);
    }
    /** Her taneye bir hedef: noktalar karıştırılıp paylaştırılır. */
    function targets(points) {
      const out = new Float32Array(GRAINS * 3);
      if (!points.length) { for (let i = 0; i < GRAINS; i++) out.set([Math.random(), -.1, 0], i * 3); return out; }
      for (let i = 0; i < GRAINS; i++) {
        const point = points[Math.floor(Math.random() * points.length)];
        out.set(point, i * 3);
      }
      return out;
    }
    const sky = () => Array.from({ length: 500 }, () => [Math.random() * 1.3 - .1, -.05 - Math.random() * .5, 0]);
    const around = (x, y, reach) => Array.from({ length: 900 }, () => { const turn = Math.random() * 6.283, far = Math.sqrt(Math.random()) * reach; return [x + Math.cos(turn) * far, y + Math.sin(turn) * far, 1]; });
    function scatter(from, goal) {
      for (const [name, points] of [["a", from], ["b", goal]]) {
        gl.bindBuffer(gl.ARRAY_BUFFER, tools[name]);
        gl.bufferData(gl.ARRAY_BUFFER, targets(points), gl.DYNAMIC_DRAW);
      }
      now.t = 0;
      now.alpha = 1;
    }
    let rest = null;      // külün şu an durduğu noktalar
    /** Kül bulunduğu yerden kalkıp yeni şekle oturur. */
    function become(points, span) {
      if (!gl) return Promise.resolve();
      scatter(rest || sky(), points);
      rest = points;
      return move("dust", span, (_, t) => { now.t = t; });
    }

    /* ------------------------------------------------------------ dışarıya */

    /** Yazıyı külden oluşturur. Yazının kendisi hep sayfadadır; yalnız görünürlüğü külü bekler. */
    async function write(node, span = 1500) {
      if (!node || calm || !gl || !where || doc.hidden) { node?.classList.remove("is-ash"); return; }
      node.classList.add("is-ash");
      await doc.fonts?.ready;
      const points = lettersOf([node]);
      if (!points.length) { node.classList.remove("is-ash"); return; }
      const going = become(points, span);
      win.setTimeout(() => node.classList.remove("is-ash"), span * .72);
      await going;
      await to("alpha", 0, 700);
    }
    async function inkMap(span = 4200) {
      if (!gl) return;
      const image = await load("map", "/art/ink-map.jpg");
      if (!image) return;
      if (now.drawn < .01 && !calm) {
        const points = sketchOf(image, 800, 500, (pixels, i) => pixels[i] < 74 && pixels[i] > pixels[i + 2]).map(([x, y]) => [x * 2, y * 2, 1]);
        become(points, span * .8).then(() => to("alpha", 0, 900));
      }
      if (where === "map") travel(PLACES.map, span + 900);
      await to("drawn", 1, span);
    }
    function drawRoad(points) {
      const strip = [];
      points.forEach(([x, y], i) => {
        const [ax, ay] = points[Math.max(0, i - 1)], [bx, by] = points[Math.min(points.length - 1, i + 1)], long = Math.hypot(bx - ax, by - ay) || 1;
        const wide = 3.4 + Math.sin(i * 1.7) * .7 - i / points.length * 1.7, nx = -(by - ay) / long * wide, ny = (bx - ax) / long * wide;
        strip.push(x + nx, y + ny, i / (points.length - 1), x - nx, y - ny, i / (points.length - 1));
      });
      gl.bindBuffer(gl.ARRAY_BUFFER, tools.strip);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(strip), gl.DYNAMIC_DRAW);
      line = { count: strip.length / 3 };
    }
    /** Söz çözülür, yola dönüşür; kamera yolu izleyip haritanın içine iner, çizim boyanır ve sahne açılır. */
    async function dive(words, art) {
      const spot = place?.spot || [800, 500], mine = diving = {};
      const over = () => diving !== mine;
      win.setTimeout(() => { if (!over()) finish(mine); }, 16000);   // resim inmezse ya da çizim takılırsa masa yine açılır
      const picture = load("scene", "/art/scene-" + art + ".jpg");
      const land = CLOSE_UPS[place?.region];
      if (land) load("near", "/art/ink-map-" + place.region.toLowerCase() + ".jpg");
      load("map", "/art/ink-map.jpg");
      canvas.classList.add("is-diving", "is-shut");   // iniş sürerken görünmeyen düğmeye basılmaz; ilk dokunuş inişi geçer
      nearBox = land || [0, 0, 1600];
      shotAt = spot;
      Object.assign(now, { drawn: 1, shot: 0, paint: 0, whole: 0, head: 0, road: 1, close: 0 });
      const from = [at.x, at.y], path = route(from, spot);
      drawRoad(path);
      rest = words;
      become(path.filter((_, i) => i > 4).flatMap(([x, y]) => Array.from({ length: 6 }, () => [x + (Math.random() - .5) * 9, y + (Math.random() - .5) * 9, 1])), 2600).then(() => { if (!over()) to("alpha", 0, 500); });
      const begin = { ...at };
      to("head", 1.01, 3300);
      await move("camera", 3300, t => {
        const step = path[Math.min(path.length - 1, Math.floor(t * (path.length - 1)))], h = begin.h + (430 - begin.h) * t;
        const blend = clamp(t * 3);
        at = { x: at.x + (step[0] - at.x) * .16 * (.3 + blend), y: at.y + (step[1] - at.y) * .16 * (.3 + blend), h };
        if (t === 1) at = { ...at, h: 430 };
      });
      if (over()) return;
      const image = await picture;
      if (over()) return;
      if (!image) return finish(mine);
      shotRatio = image.width / image.height;
      const ratio = win.innerWidth / win.innerHeight, full = Math.min(SHOT / shotRatio, SHOT / ratio) * .985;
      now.close = 0;
      to("close", land ? 1 : 0, 900);
      rest = around(...spot, 60);
      const drawnLines = sketchOf(image, 480, Math.round(480 / shotRatio), (pixels, i) => { const here = pixels[i] + pixels[i + 1] + pixels[i + 2], next = pixels[i + 4] + pixels[i + 5] + pixels[i + 6]; return Math.abs(here - next) > 46; });
      become(drawnLines.map(([x, y]) => [spot[0] + (x / 480 - .5) * SHOT, spot[1] + (y / 480 * shotRatio - .5) * SHOT / shotRatio, 1]), 2300).then(() => { if (!over()) to("alpha", 0, 500); });
      to("road", 0, 1600);
      to("shot", 1, 2300);
      const near = travel({ x: spot[0], y: spot[1], h: full }, 4000);
      await new Promise(done => win.setTimeout(done, calm ? 0 : 3100));
      if (over()) return;
      to("whole", 1, 1500);
      await Promise.all([near, to("paint", 1, 3000)]);
      if (!over()) await finish(mine);
    }
    async function finish(mine) {
      canvas.classList.remove("is-shut");
      await to("fade", 0, 900);
      if (diving === mine) leave();
    }
    function leave() {
      diving = null;
      where = "";
      canvas?.classList.remove("is-diving", "is-shut");
      doc.body.classList.remove("on-page");
      now.fade = 0; now.alpha = 0; now.road = 0;
      for (const move of [...moves.values()]) move.done();
      moves.clear();   // sayfa kapandı: görünmeyen çizim ekran kartını yormaz
    }

    /* DM konuşurken harita maceranın başladığı toprağa doğru yavaşça yaklaşır. */
    const goal = name => name === "land" ? { x: (place?.spot || [800, 500])[0], y: (place?.spot || [800, 500])[1] + 70, h: 640 } : PLACES[name];
    /** Açık ekrana göre sayfayı yerine getirir. Her çizimde ve ekran değişiminde çağrılır. */
    function sync() {
      const next = stage(open);
      if (next === shown) return;
      const before = shown;
      shown = next;
      if (next) {
        doc.body.classList.add("on-page");
        if (diving) leave();
        if (!start()) { where = next; doc.body.classList.add("on-page"); return; }
        const fresh = !where;
        where = next;
        load("map", "/art/ink-map.jpg");
        if (fresh) { at = { ...(next === "land" ? PLACES.map : PLACES[next]), ...(next === "map" ? { h: 760 } : {}) }; Object.assign(now, { shot: 0, paint: 0, whole: 0, road: 0, close: 0, drawn: next === "map" ? 0 : 1 }); }
        if (arriving) { now.fade = 1; arriving = false; wake(); win.requestAnimationFrame(() => win.requestAnimationFrame(() => doc.documentElement.classList.toggle("from-ash", false))); } else to("fade", 1, fresh ? 1100 : 300);
        if (next === "land") travel(PLACES.map, 2600).then(() => { if (where === "land" && !diving) travel(goal(next), 14000); });
        else if (!fresh || next !== "map") travel(goal(next), fresh ? 10 : 2300);
        return;
      }
      if (!gl || !where) { doc.body.classList.remove("on-page"); where = ""; return; }
      const art = win.roomShots?.telling || win.roomShots?.showing;
      const words = before === "blank" && (said || lettersNow());
      said = null;
      if (words && art && !calm && begun()) dive(words, art);
      else finish(diving = {});
    }
    let said = null;
    const begun = () => !open("lobby-panel") && (open("scene") || open("gathering"));
    const lettersNow = () => [[.5, .5, 0]];
    /** Kapanmak üzere olan ekranın sözünü saklar: dalış bu harflerden başlar. */
    function keep(nodes) { if (gl && where && !calm) said = lettersOf(nodes.filter(Boolean)); }

    /* Ana sayfadan masaya: kırılan aydan yağan kül ekranı kaplayıp sayfa olur, sonra form gönderilir. Yeni sayfa
       aynı parşömenle açılır (ARRIVED). Çizim başlamazsa form beklemeden gider. */
    const ARRIVED = "vaelthar:ash";
    let arriving = false;
    try { arriving = Date.now() - Number(win.sessionStorage.getItem(ARRIVED)) < 15000; win.sessionStorage.removeItem(ARRIVED); } catch { /* Private mode. */ }
    doc.documentElement.classList.toggle("from-ash", arriving);   // ilk kare çizilene kadar da parşömen görünür
    if (arriving) win.setTimeout(() => doc.documentElement.classList.toggle("from-ash", false), 6000);
    const adventure = byId("new-adventure");
    let sent = false;
    adventure?.addEventListener("submit", async event => {
      if (sent || calm || !start()) return;
      event.preventDefault();
      sent = true;
      canvas.classList.add("is-diving");
      at = { ...PLACES.map, h: 760 };
      Object.assign(now, { drawn: 0, shot: 0, paint: 0, whole: 0, road: 0, close: 0, fade: 0 });
      const moon = around(.66, .23, .11).map(([x, y]) => [x, y, 0]);
      rest = moon;
      become(Array.from({ length: 900 }, () => [Math.random(), Math.random() * 1.1, 0]), 2100);
      await Promise.race([new Promise(done => win.setTimeout(done, 700)).then(() => to("fade", 1, 1500)), new Promise(done => win.setTimeout(done, 4000))]);
      try { win.sessionStorage.setItem(ARRIVED, String(Date.now())); } catch { /* Private mode. */ }
      adventure.requestSubmit(event.submitter);
    });
    win.addEventListener("pageshow", event => {   // tarayıcının geri tuşu: ana sayfa külsüz döner
      if (event.persisted && sent) { sent = false; leave(); }
    });
    if (win.MutationObserver) {
      const watch = new win.MutationObserver(() => win.setTimeout(sync));
      for (const id of ["lore", "creator", "intro", "selves", "table", "lobby-panel"]) if (byId(id)) watch.observe(byId(id), { attributes: true, attributeFilter: ["hidden"] });
    }
    for (const kind of ["pointerdown", "keydown"]) win.addEventListener(kind, () => { if (diving && now.fade > .5) finish(diving = {}); }, true);
    return {
      sync, write, inkMap, keep, travel: (goal, span = 1800) => gl && travel(goal, span), home: () => gl && travel(goal(where) || PLACES.map, 1600),
      set place(value) { place = value; }, get active() { return Boolean(gl && where); }, get diving() { return Boolean(diving); }, get calm() { return calm || broken; },
      get camera() { return { ...at }; },
    };
  }

  if (typeof window !== "undefined" && typeof document !== "undefined" && document.getElementById?.("lore")) window.roomAsh = create(document, window);
  if (typeof module !== "undefined") module.exports = { create, between, route, stage, onProcessor, PLACES };
})();
