// Vaelthar'ın 3B haritası. Arazi, ağaç ve yapılar tools/render_world_map.py çıktısıdır (veri/);
// adlar tools/world_map_places.py'den gelir. Dış istek yok, three.js yanında durur (three-LICENSE.txt).
import * as T from "./three.min.js";

const W = 1600, H = 1000, COLS = 1001, ROWS = 626;
const PAGE = new T.Color("#0A1013"); // kıtanın ötesi: gece rengi açık deniz
const $ = (id) => document.getElementById(id);

// ---------------------------------------------------------------- ayarlar

const DEFAULTS = { kalite: "oto", mevsim: "dogal", saat: "kapali", agac: 100, ruzgar: true, dalga: true };
const settings = { ...DEFAULTS };
try { Object.assign(settings, JSON.parse(localStorage.getItem("vaelthar-harita") || "{}")); } catch { /* özel pencere */ }
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
const weak = matchMedia("(pointer: coarse)").matches || (navigator.hardwareConcurrency || 4) <= 4;
const quality = () => (settings.kalite === "oto" ? (weak ? "dusuk" : "normal") : settings.kalite);
const LEVELS = {
  dusuk: { pixel: 1.5, shadow: 0, trees: 0.45, ground: "zemin-kucuk.webp", step: 2 },
  normal: { pixel: 1.5, shadow: 2048, trees: 1, ground: "zemin.webp", step: 1 },
  keskin: { pixel: 2.5, shadow: 4096, trees: 1, ground: "zemin.webp", step: 1 },
};
const level = LEVELS[quality()] || LEVELS.normal;

// ---------------------------------------------------------------- veri

const asset = (name) => new URL("veri/" + name, import.meta.url).href;
async function loadHeights() {
  const packed = await fetch(asset("yukseklik.bin.gz"));
  const stream = packed.body.pipeThrough(new DecompressionStream("gzip"));
  // satır içi farklar, önce alt sonra üst baytlar (tools/render_world_map.py yazar)
  const raw = new Uint8Array(await new Response(stream).arrayBuffer()), half = raw.length / 2, out = new Float32Array(half);
  for (let i = 0, value = 0; i < half; i++) {
    value = ((i % COLS ? value : 0) + raw[i] + (raw[half + i] << 8)) & 0xffff;
    out[i] = (value / 65535) * 120 - 8;
  }
  return out;
}
const json = async (name) => (await fetch(asset(name))).json();
const texture = (name, space) => new Promise((done, fail) => new T.TextureLoader().load(asset(name), (t) => {
  t.colorSpace = space; t.anisotropy = 8; done(t);
}, undefined, fail));

// ---------------------------------------------------------------- sahne

let heights;
function heightAt(x, y) {
  const u = Math.min(Math.max((x / W) * (COLS - 1), 0), COLS - 1.001), v = Math.min(Math.max((y / H) * (ROWS - 1), 0), ROWS - 1.001);
  const i = u | 0, j = v | 0, a = u - i, b = v - j, at = j * COLS + i;
  return (heights[at] * (1 - a) + heights[at + 1] * a) * (1 - b) + (heights[at + COLS] * (1 - a) + heights[at + COLS + 1] * a) * b;
}
const place = (x, y, lift = 0) => new T.Vector3(x - W / 2, Math.max(heightAt(x, y), 0) + lift, y - H / 2);

// Bütün malzemelerin paylaştığı değerler
const shared = {
  uTime: { value: 0 }, uNight: { value: 0 }, uSnow: { value: 0 }, uAutumn: { value: 0 }, uWind: { value: 1 },
  uSun: { value: new T.Vector3() }, uSunColor: { value: new T.Color() }, uSky: { value: new T.Color() },
};
const NOISE = `
float hash(vec2 p){ p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
float noise(vec2 p){ vec2 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f);
  return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y); }
float cold(vec3 at){ return 1. - smoothstep(120., 230., at.z) * smoothstep(-230., -120., at.x); } // güneyin kumu ve külü kar tutmaz
float fbm(vec2 p){ return noise(p) * .5 + noise(p * 2.03 + 7.) * .27 + noise(p * 4.1 + 3.) * .15 + noise(p * 8.3) * .08; }`;

function patch(material, { vertexHead = "", vertex = "", head = "", color = "", emissive = "" }) {
  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, shared, material.userData.uniforms || {});
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", "#include <common>\nuniform float uTime, uWind; varying vec3 vWorld;\n" + vertexHead)
      .replace("#include <begin_vertex>", "#include <begin_vertex>\n" + vertex + `
        vec4 worldAt = vec4(transformed, 1.);
        #ifdef USE_INSTANCING
          worldAt = instanceMatrix * worldAt;
        #endif
        vWorld = (modelMatrix * worldAt).xyz;`);
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <common>", "#include <common>\nuniform float uTime, uNight, uSnow, uAutumn; varying vec3 vWorld;\n" + NOISE + head)
      .replace("#include <color_fragment>", "#include <color_fragment>\n" + color)
      .replace("#include <emissivemap_fragment>", "#include <emissivemap_fragment>\n" + emissive);
  };
  return material;
}

function buildGround(maps) {
  const cols = (COLS - 1) / level.step + 1, rows = Math.floor((ROWS - 1) / level.step) + 1;
  const position = new Float32Array(cols * rows * 3), uv = new Float32Array(cols * rows * 2), index = new Uint32Array((cols - 1) * (rows - 1) * 6);
  for (let j = 0, n = 0; j < rows; j++) for (let i = 0; i < cols; i++, n++) {
    const u = i / (cols - 1), v = Math.min((j * level.step) / (ROWS - 1), 1);
    position.set([(u - 0.5) * W, heights[Math.min(j * level.step, ROWS - 1) * COLS + i * level.step], (v - 0.5) * H], n * 3);
    uv.set([u, 1 - v], n * 2);
  }
  for (let j = 0, n = 0; j < rows - 1; j++) for (let i = 0; i < cols - 1; i++, n += 6) {
    const a = j * cols + i;
    index.set([a, a + cols, a + 1, a + 1, a + cols, a + cols + 1], n);
  }
  const shape = new T.BufferGeometry();
  shape.setAttribute("position", new T.BufferAttribute(position, 3));
  shape.setAttribute("uv", new T.BufferAttribute(uv, 2));
  shape.setIndex(new T.BufferAttribute(index, 1));
  shape.computeVertexNormals();
  const material = new T.MeshStandardMaterial({ map: maps.ground, normalMap: maps.normal, normalMapType: T.ObjectSpaceNormalMap, roughness: 0.95 });
  material.userData.uniforms = { uMask: { value: maps.mask } };
  patch(material, {
    head: "uniform sampler2D uMask;",
    color: `
      // dik yamaçta doku uzayıp çizgi çizgi olur: ortalama kaya rengine yatay katmanlar koy
      float steep = smoothstep(.78, .42, texture2D(normalMap, vMapUv).g * 2. - 1.) * smoothstep(3., 9., vWorld.y);
      vec2 face = vec2((vWorld.x + vWorld.z) * .35, vWorld.y * .9);
      vec3 rock = texture2D(map, vMapUv, 4.5).rgb * (.55 + .8 * fbm(face + fbm(vWorld.xz * .12) * 3.));
      diffuseColor.rgb = mix(diffuseColor.rgb, rock, steep * .75);
      vec3 mask = texture2D(uMask, vMapUv).rgb;
      vec3 up = texture2D(normalMap, vMapUv).rgb * 2. - 1.;
      float grain = fbm(vWorld.xz * 1.7);
      diffuseColor.rgb *= .80 + .42 * grain;
      float greenness = clamp((diffuseColor.g - diffuseColor.r * .92) * 9., 0., 1.);
      diffuseColor.rgb = mix(diffuseColor.rgb, diffuseColor.rgb * vec3(1.9, 1.05, .45), greenness * uAutumn);
      float cover = smoothstep(.55, .86, up.y + (grain - .5) * .35) * smoothstep(.2, 1.4, vWorld.y) * uSnow * cold(vWorld);
      diffuseColor.rgb = mix(diffuseColor.rgb, vec3(.80, .84, .90), cover * .88);
      float ripple = noise(vWorld.xz * vec2(.9, 1.3) + vec2(uTime * .5, -uTime * .35));
      vec3 river = mix(vec3(.035, .085, .10), vec3(.13, .22, .24), ripple);
      river = mix(river, vec3(.62, .72, .80), uSnow * .8 * cold(vWorld));
      diffuseColor.rgb = mix(diffuseColor.rgb, river, smoothstep(.35, .7, mask.b));`,
    emissive: `
      float flick = .75 + .25 * sin(uTime * 1.7 + vWorld.x * .3) * noise(vWorld.xz * .4 + uTime * .3);
      totalEmissiveRadiance += vec3(1.7, .42, .08) * smoothstep(.2, .7, mask.r) * flick * (1. + uNight * 1.6);`,
  });
  const mesh = new T.Mesh(shape, material);
  mesh.receiveShadow = true; mesh.castShadow = true;
  return mesh;
}

function buildSea() {
  const depth = new Float32Array(COLS * ROWS);
  for (let j = 0; j < ROWS; j++) depth.set(heights.subarray(j * COLS, (j + 1) * COLS), (ROWS - 1 - j) * COLS);
  const half = new T.DataTexture(depth, COLS, ROWS, T.RedFormat, T.FloatType);
  half.needsUpdate = true;
  const material = new T.ShaderMaterial({
    uniforms: { ...shared, uDepth: { value: half }, uPage: { value: PAGE }, uWave: { value: settings.dalga ? 1 : 0 } },
    vertexShader: "varying vec3 vWorld; void main(){ vec4 p = modelMatrix * vec4(position, 1.); vWorld = p.xyz; gl_Position = projectionMatrix * viewMatrix * p; }",
    fragmentShader: `
      uniform sampler2D uDepth; uniform float uTime, uNight, uSnow, uWave; uniform vec3 uSun, uSunColor, uSky, uPage; varying vec3 vWorld;
      ${NOISE}
      float bed(vec2 at){ // elle doğrusal örnekleme: float doku süzgeci her aygıtta yok
        vec2 size = vec2(${COLS}., ${ROWS}.), p = at * (size - 1.), i = floor(p), f = p - i;
        vec2 a = (i + .5) / size, s = 1. / size;
        return mix(mix(texture2D(uDepth, a).r, texture2D(uDepth, a + vec2(s.x, 0.)).r, f.x),
                   mix(texture2D(uDepth, a + vec2(0., s.y)).r, texture2D(uDepth, a + s).r, f.x), f.y); }
      void main(){
        vec2 at = vec2(vWorld.x / ${W}. + .5, .5 - vWorld.z / ${H}.);
        float border = min(min(at.x, at.y), min(1. - at.x, 1. - at.y));
        float d = mix(7.7, clamp(-bed(clamp(at, 0., 1.)), 0., 7.7), smoothstep(0., .035, border));
        float away = -24. * log(max(1. - max(d - .25, 0.) / 7.5, .002)); // kıyıya uzaklık
        float t = uTime * uWave; vec2 p = vWorld.xz;
        float far = clamp(length(cameraPosition - vWorld) / 900., 0., 1.);
        vec2 e = vec2(.6, 0.);
        #define SWELL(q) (fbm((q) * .055 + vec2(t * .10, t * .06)) * 7. + fbm((q) * .30 - vec2(t * .22, t * .13)) * 1.5)
        float s0 = SWELL(p);
        vec3 n = normalize(vec3((s0 - SWELL(p + e.xy)) * mix(1., .35, far), 1.4, (s0 - SWELL(p + e.yx)) * mix(1., .35, far)));
        vec3 eye = normalize(cameraPosition - vWorld);
        vec3 shelf = vec3(.050, .118, .122), deep = vec3(.010, .020, .028);
        vec3 water = mix(deep, shelf, exp(-away / 22.)) * (.65 + .7 * fbm(p * .02 + 4.));
        float sun = max(dot(n, uSun), 0.);
        vec3 light = water * (uSky * 1.5 + uSunColor * sun * .75);
        float fresnel = pow(1. - max(dot(n, eye), 0.), 4.);
        light += uSky * fresnel * .22;
        light += uSunColor * pow(max(dot(reflect(-uSun, n), eye), 0.), 90.) * mix(.55, .2, far);
        // kıyıya vuran köpük ve harita çizgisi gibi halkalar
        float wob = away + (fbm(p * .05) - .5) * 7.;
        float ring = 0.;
        ring += exp(-pow((wob - 7. - sin(t * .55) * 1.1) / .8, 2.)) * .40 + exp(-pow((wob - 15. - sin(t * .5 + 1.) * 1.3) / .8, 2.)) * .24 + exp(-pow((wob - 26.) / .8, 2.)) * .14;
        float foam = smoothstep(2.6 + sin(t * .8 + p.x * .05) * .7, .2, away) * (.55 + .45 * noise(p * 1.4 + t * .2));
        light += vec3(.85, .667, .357) * ring * .34 * (uSunColor * .4 + uSky + .10);
        light = mix(light, vec3(.62, .60, .52) * (uSunColor * .35 + uSky * 1.2), foam * .65);
        float ice = uSnow * smoothstep(210., 20., vWorld.z + 500.) * (smoothstep(16., 4., away) + smoothstep(.50, .53, fbm(p * .13)) * smoothstep(70., 12., away));
        light = mix(light, vec3(.55, .62, .70) * (uSunColor * .4 + uSky), clamp(ice, 0., 1.) * .8);
        float edge = smoothstep(1.05, 2.3, length(vWorld.xz / vec2(880., 680.)));
        gl_FragColor = vec4(light, 1.);
        #include <tonemapping_fragment>
        gl_FragColor.rgb = mix(gl_FragColor.rgb, uPage, edge);
        #include <colorspace_fragment>
      }`,
  });
  const mesh = new T.Mesh(new T.PlaneGeometry(9000, 9000).rotateX(-Math.PI / 2), material);
  return mesh;
}

// ---- ağaçlar

const tint = (shape, hex) => {
  const c = new T.Color(hex), n = shape.attributes.position.count, a = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) a.set([c.r, c.g, c.b], i * 3);
  shape.setAttribute("color", new T.BufferAttribute(a, 3));
  shape.deleteAttribute("uv");
  return shape.index ? shape.toNonIndexed() : shape;
};
function crown(seed) { // tek ağacın tacı: birkaç yamuk küre
  const parts = [];
  let s = seed;
  const random = () => (s = (s * 16807) % 2147483647) / 2147483647;
  for (const [x, y, z, r] of [[0, 0.66, 0, 0.62], [0.42, 0.5, 0.18, 0.44], [-0.4, 0.54, 0.2, 0.42], [0.06, 0.46, -0.44, 0.42]]) {
    const ball = new T.IcosahedronGeometry(r, 1), p = ball.attributes.position, seen = {};
    for (let i = 0; i < p.count; i++) {
      const key = [p.getX(i), p.getY(i), p.getZ(i)].map((v) => v.toFixed(3)).join();
      const k = (seen[key] ??= 0.82 + random() * 0.34);
      p.setXYZ(i, p.getX(i) * k + x, p.getY(i) * k * 0.62 + y, p.getZ(i) * k + z);
    }
    parts.push(tint(ball, "#ffffff"));
  }
  parts.push(tint(new T.CylinderGeometry(0.09, 0.14, 0.5, 5).translate(0, 0.2, 0), "#7a5a40"));
  const all = T.mergeGeometries(parts);
  all.computeVertexNormals();
  return all;
}
function pine() {
  const parts = [[0.98, 0.44, 0.38], [0.74, 0.42, 0.62], [0.46, 0.38, 0.86]].map(([r, h, y]) => tint(new T.ConeGeometry(r, h, 7).translate(0, y, 0), "#ffffff"));
  parts.push(tint(new T.CylinderGeometry(0.1, 0.15, 0.3, 5).translate(0, 0.1, 0), "#6a5040"));
  const all = T.mergeGeometries(parts);
  all.computeVertexNormals();
  return all;
}
const forests = [];
function buildTrees(list, group) {
  const material = patch(new T.MeshLambertMaterial({ vertexColors: true }), {
    vertex: `
      #ifdef USE_INSTANCING
        float phase = instanceMatrix[3].x * .11 + instanceMatrix[3].z * .07;
        transformed.x += sin(uTime * 1.3 + phase) * .07 * uWind * position.y * position.y;
        transformed.z += cos(uTime * 1.05 + phase * 1.4) * .05 * uWind * position.y * position.y;
      #endif`,
    color: `
      float patchy = noise(vWorld.xz * .13);
      diffuseColor.rgb *= .75 + .5 * noise(vWorld.xz * 2.1 + vWorld.y);
      diffuseColor.rgb = mix(diffuseColor.rgb, mix(vec3(.42, .15, .03), vec3(.50, .30, .06), patchy) * (.6 + dot(diffuseColor.rgb, vec3(1.6))), uAutumn * .85);
      diffuseColor.rgb = mix(diffuseColor.rgb, vec3(.78, .82, .88), uSnow * cold(vWorld) * smoothstep(.1, .75, vNormalUp + patchy * .3) * .85);`,
    vertexHead: "varying float vNormalUp;", head: "varying float vNormalUp;",
  });
  const compile = material.onBeforeCompile;
  material.onBeforeCompile = (shader) => {
    compile(shader);
    shader.vertexShader = shader.vertexShader.replace("vWorld = (modelMatrix", "vNormalUp = normal.y;\n        vWorld = (modelMatrix");
  };
  const at = new T.Matrix4(), turn = new T.Quaternion(), up = new T.Vector3(0, 1, 0), color = new T.Color();
  const order = list.map((t, i) => [t, (i * 7919) % 1000]).sort((a, b) => a[1] - b[1]).map((t) => t[0]);
  for (const [kind, shape] of [[1, crown(7)], [0, pine()]]) {
    const some = order.filter((t) => t[5] === kind);
    const mesh = new T.InstancedMesh(shape, material, some.length);
    some.forEach(([x, y, r, tall, base, , tone], i) => {
      const s = 0.88 + ((i * 31) % 17) / 60;
      const lifted = base - heightAt(x, y) > 12 ? base : Math.max(heightAt(x, y), 0.1); // Lethariel'in kat kat taçları
      at.compose(new T.Vector3(x - W / 2, lifted - 0.2, y - H / 2), turn.setFromAxisAngle(up, i * 2.4), new T.Vector3(r * 1.08 * s, tall * s, r * 1.08 * s));
      mesh.setMatrixAt(i, at);
      mesh.setColorAt(i, color.set("#" + tone).multiplyScalar(1.15));
    });
    mesh.castShadow = true; mesh.receiveShadow = true;
    mesh.userData.full = some.length;
    forests.push(mesh); group.add(mesh);
  }
  thin();
}
function thin() {
  for (const mesh of forests) mesh.count = Math.round(mesh.userData.full * level.trees * settings.agac / 100);
}

// ---- yapılar

function gable() { // beşik çatı: taban 2×2, yükseklik 1
  const shape = new T.BufferGeometry();
  const a = [-1, 0, -1], b = [1, 0, -1], c = [1, 0, 1], d = [-1, 0, 1], e = [-1, 1, 0], f = [1, 1, 0];
  shape.setAttribute("position", new T.Float32BufferAttribute([d, c, f, d, f, e, b, a, e, b, e, f, c, b, f, a, d, e].flat(), 3));
  shape.computeVertexNormals();
  return shape;
}
function buildHouses(list, group) {
  const wallLook = patch(new T.MeshLambertMaterial(), {
    vertexHead: "attribute float bare; varying vec3 vLocal; varying vec3 vSize; varying float vSeed; varying float vBare;",
    vertex: `
      #ifdef USE_INSTANCING
        vSize = vec3(length(instanceMatrix[0].xyz), length(instanceMatrix[1].xyz), length(instanceMatrix[2].xyz));
        vLocal = position * vSize; vBare = bare; vSeed = instanceMatrix[3].x * 1.7 + instanceMatrix[3].z;
      #endif`,
    head: "varying vec3 vLocal; varying vec3 vSize; varying float vSeed; varying float vBare;",
    color: `
      float along = abs(vLocal.x) > vSize.x * .98 ? vLocal.z : vLocal.x;
      vec2 cell = vec2(along / 1.25 + 40.5, vLocal.y / 2.3);
      vec2 g = fract(cell);
      float pane = step(.33, g.x) * step(g.x, .67) * step(.38, g.y) * step(g.y, .80) * step(.6, vLocal.y) * step(1.8, vSize.y) * (1. - vBare);
      diffuseColor.rgb *= .82 + .3 * noise(vLocal.xy * 3. + vLocal.z * 2.);
      diffuseColor.rgb *= 1. - pane * .62;`,
    emissive: `
      float awake = step(.45, hash(floor(cell) + floor(vSeed)));
      totalEmissiveRadiance += vec3(1.9, .92, .30) * pane * awake * (.16 + uNight * .62);`,
  });
  const roofLook = patch(new T.MeshLambertMaterial({ side: T.DoubleSide }), {
    color: `
      diffuseColor.rgb *= .8 + .35 * noise(vWorld.xz * 3.2) ;
      diffuseColor.rgb = mix(diffuseColor.rgb, vec3(.80, .84, .90), uSnow * cold(vWorld) * .85);`,
  });
  const box = () => new T.BoxGeometry(2, 1, 2).translate(0, 0.5, 0);
  const drum = () => new T.CylinderGeometry(1, 1, 1, 14).translate(0, 0.5, 0);
  const roofs = {
    0: gable(), 1: new T.BoxGeometry(2.12, 1, 2.12).translate(0, 0.5, 0), 2: new T.ConeGeometry(1.16, 1, 14).translate(0, 0.5, 0),
    3: new T.SphereGeometry(1, 16, 8, 0, Math.PI * 2, 0, Math.PI / 2), 4: jagged(),
  };
  const at = new T.Matrix4(), turn = new T.Quaternion(), up = new T.Vector3(0, 1, 0), color = new T.Color();
  for (const kind of [0, 1, 2, 3, 4]) {
    const some = list.filter((b) => b[8] === kind);
    const walls = new T.InstancedMesh(kind < 2 ? box() : drum(), wallLook, some.length);
    const tops = new T.InstancedMesh(roofs[kind], roofLook, some.length);
    const bare = new Float32Array(some.length); // penceresiz: sütun, köprü, kemer, kaburga
    walls.geometry.setAttribute("bare", new T.InstancedBufferAttribute(bare, 1));
    some.forEach(([x, y, a, b, full, roof, angle, base, , tone, roofTone], i) => {
      const lintel = kind < 2 && b < 1.5 && a > b * 3 && full > 12, rib = kind === 3 && b === 1.9 && roof === 1;
      const wall = lintel ? (b < 1 ? 1.1 : 3.2) : rib ? Math.min(full, 5) : full, broken = kind === 4 ? 0.8 : 1;
      // yamaca gömülmesin: taban en yüksek köşeye kalkar, duvar aşağıya uzar
      let ground = Math.max(Math.min(base, heightAt(x, y)), 0), low = ground;
      if (base > 0 && kind !== 3 && !lintel) for (const [i1, j1] of [[a, b], [-a, b], [a, -b], [-a, -b]]) {
        const near = Math.max(heightAt(x + i1, y + j1), 0);
        ground = Math.max(ground, Math.min(near, base + 5)); low = Math.min(low, near);
      }
      const sunk = Math.min(ground - low, 8) + 1.2, foot = ground - sunk + full - wall;
      bare[i] = lintel || rib || Math.min(a, b) < 1.75 && kind === 1 ? 1 : 0;
      turn.setFromAxisAngle(up, -angle);
      const spot = new T.Vector3(x - W / 2, foot, y - H / 2);
      walls.setMatrixAt(i, at.compose(spot, turn, new T.Vector3(a, wall * broken + sunk, kind > 1 ? a : b)));
      walls.setColorAt(i, color.set("#" + tone));
      spot.y = foot + wall * broken + sunk;
      const tall = kind === 1 ? 0.35 : kind === 4 ? wall * 0.2 : Math.max(roof, 0.2);
      const eave = kind === 0 ? 1.14 : 1;
      tops.setMatrixAt(i, at.compose(spot, turn, new T.Vector3(a * eave, tall, (kind > 1 ? a : b) * eave)));
      tops.setColorAt(i, color.set("#" + (kind === 4 ? tone : roofTone)));
    });
    for (const mesh of [walls, tops]) { mesh.castShadow = true; mesh.receiveShadow = true; mesh.frustumCulled = false; group.add(mesh); }
  }
}
function jagged() { // kırık kule ağzı
  const shape = new T.CylinderGeometry(1, 1, 1, 18, 1, true).translate(0, 0.5, 0), p = shape.attributes.position;
  for (let i = 0; i < p.count; i++) if (p.getY(i) > 0.5) p.setY(i, 0.25 + 0.75 * Math.abs(Math.sin((i % 18) * 2.7)));
  shape.computeVertexNormals();
  return shape;
}

// ---- yollar, ışıklar, adlar

function buildRoads(lines, group, stops) {
  const dots = [];
  for (const line of lines) {
    let left = 0;
    for (let i = 1; i < line.length; i++) {
      const [ax, ay] = line[i - 1], [bx, by] = line[i], long = Math.hypot(bx - ax, by - ay);
      for (; left < long; left += 4.2) {
        const x = ax + (bx - ax) * left / long, y = ay + (by - ay) * left / long;
        if (heightAt(x, y) > 0.2 && stops.every((s) => Math.hypot(s.x - x, s.y - y) > (s.onem === 1 ? 26 : 13))) dots.push(place(x, y, 0.55));
      }
      left -= long;
    }
  }
  const look = new T.MeshBasicMaterial({ color: "#1d130b", transparent: true, opacity: 0.8, depthWrite: false });
  const mesh = new T.InstancedMesh(new T.CircleGeometry(0.62, 8).rotateX(-Math.PI / 2), look, dots.length);
  const at = new T.Matrix4();
  dots.forEach((spot, i) => mesh.setMatrixAt(i, at.setPosition(spot)));
  mesh.frustumCulled = false;
  group.add(mesh);
}
function buildShips(list, group) {
  const wood = new T.MeshLambertMaterial({ color: "#6b4a30" }), cloth = new T.MeshLambertMaterial({ color: "#d9c39a", side: T.DoubleSide });
  const hull = new T.CylinderGeometry(2.3, 1.1, 3, 10).scale(3.4, 1, 1).translate(0, 0.9, 0);
  const sail = new T.CylinderGeometry(5, 5, 1, 8, 1, true, -0.75, 1.5).rotateY(Math.PI / 2).translate(-4.4, 0, 0);
  for (const [x, y, size, way] of list) {
    const ship = new T.Group();
    ship.add(new T.Mesh(hull, wood));
    for (const [at, tall] of [[-3.2, 10], [2.4, 13]]) {
      const mast = new T.Mesh(new T.CylinderGeometry(0.18, 0.25, tall, 5).translate(at, tall / 2 + 2, 0), wood);
      const canvas = new T.Mesh(sail, cloth);
      canvas.scale.y = tall * 0.62; canvas.position.set(at, tall * 0.6 + 2, 0);
      ship.add(mast, canvas);
    }
    ship.position.set(x - W / 2, 0, y - H / 2); ship.scale.setScalar(size * 0.8); ship.rotation.y = way < 0 ? Math.PI - 0.35 : 0.35;
    ship.traverse((part) => { part.castShadow = true; });
    group.add(ship);
  }
}
function buildLamps(list, group) {
  const spots = list.flatMap(([x, y, z]) => [x - W / 2, Math.max(z, 1.4), y - H / 2]);
  const shape = new T.BufferGeometry();
  shape.setAttribute("position", new T.Float32BufferAttribute(spots, 3));
  shape.setAttribute("power", new T.Float32BufferAttribute(list.map((l) => l[3]), 1));
  const look = new T.ShaderMaterial({
    uniforms: { ...shared, uScale: { value: 1 } }, transparent: true, depthWrite: false, blending: T.AdditiveBlending,
    vertexShader: "attribute float power; varying float v; uniform float uScale, uTime; void main(){ v = power * (.88 + .12 * sin(uTime * 3. + position.x * 5.)); vec4 p = modelViewMatrix * vec4(position, 1.); p.z += 2.; gl_Position = projectionMatrix * p; gl_PointSize = clamp(uScale * 15. * power / -p.z, 2., 90.); }",
    fragmentShader: "varying float v; uniform float uNight; void main(){ float d = length(gl_PointCoord - .5) * 2.; float g = pow(max(1. - d, 0.), 2.4); gl_FragColor = vec4(vec3(1., .56, .2) * g * v * (.10 + uNight * .85), 1.); }",
  });
  const points = new T.Points(shape, look);
  points.frustumCulled = false;
  group.add(points);
  return look;
}
// Deniz adı suya serilir: kemer boyunca kıvrılan bir şerit. (Toprak adları harita.js'te, hep izleyene dönük.)
function layName(text, arc, size) {
  const canvas = document.createElement("canvas"), pen = canvas.getContext("2d");
  const style = () => { pen.font = "italic 500 120px 'Cormorant Garamond', serif"; pen.letterSpacing = "14px"; };
  style();
  canvas.width = Math.ceil(pen.measureText(text).width) + 60; canvas.height = 190;
  style(); pen.textBaseline = "middle"; pen.fillStyle = "#E3CF9F"; pen.fillText(text, 30, 100);
  const map = new T.CanvasTexture(canvas);
  map.colorSpace = T.SRGBColorSpace; map.anisotropy = 8;
  const [a, b, c] = arc, at = (t) => [0, 1].map((k) => (1 - t) ** 2 * a[k] + 2 * t * (1 - t) * (2 * b[k] - (a[k] + c[k]) / 2) + t * t * c[k]);
  const steps = 64, table = [0];
  for (let i = 1; i <= 200; i++) { const p = at((i - 1) / 200), q = at(i / 200); table.push(table[i - 1] + Math.hypot(q[0] - p[0], q[1] - p[1])); }
  const total = table[200], wide = Math.min((canvas.width / canvas.height) * size * 1.55, total), tall = wide * canvas.height / canvas.width;
  const spots = [], uvs = [], index = [];
  for (let i = 0; i <= steps; i++) {
    const s = (total - wide) / 2 + wide * i / steps, k = Math.min(Math.max(table.findIndex((v) => v >= s), 1), 200);
    const t = (k - 1 + (s - table[k - 1]) / (table[k] - table[k - 1] || 1)) / 200, [x, y] = at(t), [x2, y2] = at(Math.min(t + 0.01, 1)), [x1, y1] = at(Math.max(t - 0.01, 0));
    const long = Math.hypot(x2 - x1, y2 - y1), nx = -(y2 - y1) / long, ny = (x2 - x1) / long;
    for (let j = 0; j <= 4; j++) {
      const off = (j / 4 - 0.5) * tall, px = x + nx * off, py = y + ny * off;
      const spot = new T.Vector3(px - W / 2, 0.5, py - H / 2);
      spots.push(...spot.toArray()); uvs.push(i / steps, 1 - j / 4);
      if (i < steps && j < 4) { const n = i * 5 + j; index.push(n, n + 1, n + 5, n + 5, n + 1, n + 6); }
    }
  }
  const shape = new T.BufferGeometry();
  shape.setAttribute("position", new T.Float32BufferAttribute(spots, 3));
  shape.setAttribute("uv", new T.Float32BufferAttribute(uvs, 2));
  shape.setIndex(index);
  const mesh = new T.Mesh(shape, new T.MeshBasicMaterial({ map, transparent: true, depthWrite: false, toneMapped: false, side: T.DoubleSide }));
  mesh.renderOrder = 5;
  return mesh;
}

// ---------------------------------------------------------------- ışık ve zaman

const sun = new T.DirectionalLight("#fff", 3), sky = new T.HemisphereLight("#fff", "#554433", 1);
function lightFor(hour) { // 0–24
  const angle = ((hour - 6) / 12) * Math.PI, high = Math.sin(angle), day = T.MathUtils.smoothstep(high, -0.12, 0.28);
  const dir = high > -0.08 ? new T.Vector3(Math.cos(angle) * 0.9, Math.max(high, 0.12) * 0.95, 0.42) : new T.Vector3(-0.5, 0.75, 0.45); // gece Ael'in ışığı
  shared.uSun.value.copy(dir.normalize());
  const low = 1 - T.MathUtils.smoothstep(high, 0.05, 0.6);
  const warm = new T.Color("#ffe3b8").lerp(new T.Color("#ff9a4d"), low), moon = new T.Color("#8fa9d8");
  sun.color.copy(moon).lerp(warm, day);
  sun.intensity = T.MathUtils.lerp(1.5, 3.7, day);
  sky.color.set("#33456b").lerp(new T.Color("#b9c4d6"), day);
  sky.groundColor.set("#0f0d12").lerp(new T.Color("#5a4632"), day);
  sky.intensity = T.MathUtils.lerp(1.25, 1.05, day);
  shared.uNight.value = 1 - day;
  shared.uSunColor.value.copy(sun.color).multiplyScalar(sun.intensity / 3);
  shared.uSky.value.copy(sky.color).multiplyScalar(sky.intensity * 0.55);
}

export { T, W, H, $, DEFAULTS, settings, calm, level, quality, shared, loadHeights, json, texture, heightAt, place, buildGround, buildSea,
  buildTrees, thin, buildHouses, buildRoads, buildShips, buildLamps, layName, sun, sky, lightFor, PAGE };
export const setHeights = (h) => { heights = h; };
