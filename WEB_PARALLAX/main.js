import * as THREE from 'three';
import { hijri, light, moonAngle } from './sky-clock.js';

/* One finished painting per mood, brought to life: water that runs along its own brush strokes, cloth, rain, spray, embers, debris in front of the lens.
   URL options:  ?fps=30   ?mouse=0   ?text=0   ?time=21.5 (hour)   ?hijri=14 (moon)   ?scene=NAME
   Click the rider: loose the arrow.  Click elsewhere: a surge of water.  Key T: next mood. */
const Q = new URLSearchParams(location.search);
const CFG = {
  loop: 20,                       // seconds; everything repeats exactly, so a recording loops
  maxPixelRatio: 1.5, fps: Math.max(1, Number(Q.get('fps')) || 60), mouse: Q.get('mouse') !== '0',
  zoom: 1.045, focusX: .53, sunrise: 5.75, sunset: 18, hijriOffset: 0,
};
/* tint: colour of the effects; rain, ember: amounts; moon: the sky shows the live moon; air: bloom, vignette, lightning, glints on the water */
const SCENES = {
  night: { tint: [.30, .62, 1.], rain: 1, ember: .7, moon: 1, air: [1, .62, 1, 1] },
  day: { tint: [.45, .80, 1.], rain: 0, ember: 0, moon: 0, air: [.30, .34, .22, .55] },
  dusk: { tint: [1., .62, .30], rain: 0, ember: 1, moon: 0, air: [.55, .50, .35, .6] },
};
const moodAt = (hour) => (hour >= CFG.sunrise + 1 && hour < CFG.sunset - 1.25 ? 'day' : hour >= CFG.sunrise - .5 && hour < CFG.sunset + .5 ? 'dusk' : 'night');
const W = 1344, H = 768;          // picture units
const canvas = document.getElementById('stage'), msg = document.getElementById('msg'), life = new AbortController();
const on = (t, type, fn, opt = {}) => t.addEventListener(type, fn, { signal: life.signal, ...opt });
const renderer = new THREE.WebGLRenderer({ canvas, antialias: false, alpha: false, powerPreference: 'high-performance' });
renderer.autoClear = false;

/* ----------------------------------------------------------------- shaders */
const U = {
  uT: { value: 0 }, uPaint: { value: null }, uFlow: { value: null }, uMask: { value: null }, uMoonMap: { value: null },
  uView: { value: new THREE.Vector4(1, 1, .5, .5) }, uCam: { value: new THREE.Vector2() }, uPx: { value: 1 }, uTint: { value: new THREE.Vector3(.3, .62, 1) },
  uMoon: { value: new THREE.Vector4(836, 218, Math.PI, .45) }, uFull: { value: 1 }, uMoonOn: { value: 1 }, uRain: { value: 1 }, uEmber: { value: 1 },
  uSurge: { value: 0 }, uShot: { value: -1 }, uCharge: { value: 0 }, uFlash: { value: 0 }, uBolt: { value: 0 }, uClock: { value: 0 }, uAir: { value: new THREE.Vector4(1, .62, 1, 1) },
};
const LIB = /* glsl */`
  precision highp float;
  uniform float uT, uPx, uFull, uMoonOn, uRain, uEmber, uSurge, uShot, uCharge, uFlash, uBolt, uClock; uniform vec4 uView, uMoon, uAir; uniform vec2 uCam; uniform vec3 uTint;
  const vec2 SIZE = vec2(${W}., ${H}.); const float TAU = 6.2831853; const vec2 NOCK = vec2(690., 186.), TIP = vec2(893., 198.);
  float hash(vec2 p) { vec3 q = fract(vec3(p.xyx) * .1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
  float noise(vec2 p) { vec2 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f); return mix(mix(hash(i), hash(i + vec2(1., 0.)), f.x), mix(hash(i + vec2(0., 1.)), hash(i + 1.), f.x), f.y); }
  float luma(vec3 c) { return dot(c, vec3(.299, .587, .114)); }
  vec2 uvOf(vec2 p) { return vec2(p.x, SIZE.y - p.y) / SIZE; }
  vec2 picOf(vec2 uv) { return vec2(uv.x, 1. - uv.y) * SIZE; }`;
const QUAD = 'varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0., 1.); }';
const PAINT = LIB + /* glsl */`
  varying vec2 vUv; uniform sampler2D uPaint, uFlow, uMask, uMoonMap;
  vec3 stream(vec2 uv, vec2 dir, float wet, float len) {          // two copies slide along the strokes and hand over to each other
    vec2 p = picOf(uv); float o = noise(p / 60.) * 1.3; vec3 c = vec3(0.); float s = 0., e = 0.;
    for (int i = 0; i < 2; i++) {
      float ph = fract(uT * 11. + o + float(i) * .5), w = 1. - abs(2. * ph - 1.); vec2 d = dir * (ph - .5) * len / SIZE; d.y = -d.y; vec2 q = uv - d;
      float hit = max(texture2D(uMask, q).g, 1. - smoothstep(.02, .3, texture2D(uFlow, q).b)); q = uv - d * (1. - hit);
      vec3 k = texture2D(uPaint, q).rgb; c += k * w; s += w; e += w * smoothstep(.62, .95, noise(picOf(q) / vec2(4.2) + 3.) * .55 + luma(k) * .62);
    }
    c /= s; float L = luma(c); c = mix(vec3(L), c, 1.08); c += (c - .32) * .16 * wet;                          // win back the contrast lost in blending
    return c + uTint * e / s * wet * (.20 + .35 * uSurge) * uAir.w * smoothstep(.12, .5, L);
  }
  vec3 moon(vec2 p, vec3 sky) {
    vec2 m = (p - uMoon.xy) / 138.; float r = length(m), a = uMoon.z; vec3 dir = normalize(vec3(sin(a) * cos(uMoon.w), sin(a) * sin(uMoon.w), -cos(a))); float power = .4 + .6 * uFull;
    vec3 c = sky + vec3(.34, .54, .86) * exp(-max(r - 1., 0.) * 3.2) * .26 * power * step(1., r) + vec3(.34, .54, .86) * .10 * exp(-r * .9) * power;
    if (r < 1.02) { float z = sqrt(max(.0004, 1. - r * r)); vec2 g = m * (1.45 - .45 * z); vec4 k = texture2D(uMoonMap, g / 3.2 + .5); vec3 n = normalize(vec3(m, z) - vec3(k.xy, 0.) * .055 * smoothstep(0., .5, z)); float lit = smoothstep(-.06, .34, dot(n, dir));
      vec3 face = mix(vec3(.68, .79, .93), vec3(.95, .97, .98), k.w) * (.97 + .45 * clamp(k.z, -.25, .15)) * mix(.78, 1.03, pow(z, .55));
      float veil = smoothstep(.40, .78, noise(vec2(p.x / 90. + sin(uT * TAU) * .5, p.y / 13.)) * .6 + noise(vec2(p.x / 34. + cos(uT * TAU) * .5, p.y / 6.)) * .4) * smoothstep(-.1, 1., m.y) * .45;
      c = mix(c, mix(mix(sky * .9 + vec3(.012, .02, .04) * z, face * .88, lit), sky + vec3(.16, .25, .38) * power, veil), smoothstep(1.006, .992, r)); }
    return c;
  }
  float rain(vec2 p, float cell, float len, float rows, float seed) {                   // one sheet of falling streaks
    p.x += p.y * .16; vec2 g = vec2(p.x / cell, p.y / len - uT * rows); float col = floor(g.x), h = hash(vec2(col, seed)); g.y += h * 17.; float row = mod(floor(g.y), rows), k = hash(vec2(col + seed * 7., row));
    vec2 f = fract(g); return step(.62, k) * smoothstep(.5, .0, abs(f.x - .5 + (h - .5) * .5) * cell / 1.1) * smoothstep(0., .75, f.y) * smoothstep(1., .85, f.y) * (.4 + .6 * k);
  }
  void main() {
    vec2 uv = (vUv - .5) * uView.xy + uView.zw; vec3 far = textureLod(uMask, uv, 4.).rgb; float wetFar = textureLod(uFlow, uv, 4.).b;
    float depth = .12 + .42 * far.g + .40 * wetFar * (1. - far.g) + .35 * smoothstep(.35, .0, uv.y); uv += uCam * (depth - .45);
    uv += vec2(sin(uClock * 47.), cos(uClock * 39.)) * uFlash * .0035;
    vec2 p = picOf(uv); vec4 m = vec4(textureLod(uMask, uv, 1.5).rgb, 1.); float sway = textureLod(uMask, uv, 2.5).r;
    float a = TAU * (uT * 13. + p.x / 150.) - p.y / 46.; vec2 off = sway * vec2(1.6 * sin(a - 1.1), 5.2 * sin(a) + 2.1 * sin(TAU * uT * 21. + p.x / 31.)) * (1. + uSurge * .7);
    off += m.g * (1. - sway) * vec2(.5 * sin(TAU * uT * 5.), 1.5 * sin(TAU * uT * 10.) * smoothstep(760., 120., p.y));             // the gallop, felt rather than seen
    vec2 at = uv - vec2(off.x, -off.y) / SIZE; vec3 fl = texture2D(uFlow, at).rgb; float wet = fl.b * (1. - smoothstep(.3, .7, m.g)); vec2 dir = normalize(fl.rg * 2. - 1. + 1e-4);
    vec3 c = wet > .03 ? mix(texture2D(uPaint, at).rgb, stream(at, dir, wet, 74. * smoothstep(0., .9, wet) * (1. + .5 * uSurge)), smoothstep(.03, .35, wet)) : texture2D(uPaint, at).rgb;
    float open = m.b * uMoonOn; if (open > .01) c = mix(c, moon(p, c), open);
    float power = uMoonOn * (.4 + .6 * uFull); c += vec3(.20, .36, .62) * .10 * power * exp(-length(p - uMoon.xy) / 260.) * (1. - m.g * .8);
    // lightning: sky, water and outlines answer
    c += uBolt * uAir.z * (m.b * vec3(.22, .30, .44) * (.5 + noise(p / 90.)) + c * vec3(.55, .68, .9) * (.5 + .4 * wet));
    // weather
    float back = rain(p, 7., 60., 60., 1.) * .16 + rain(p * .8 + 90., 9., 90., 48., 2.) * .15, front = rain(p * .45 + 30., 12., 110., 34., 3.) * .13;
    c += (back * (1. - m.g) * (.4 + .6 * m.b) + front) * vec3(.62, .78, 1.) * uRain * (1. + 2.5 * uBolt);
    // the drawn bow gathers light, then lets go
    vec2 ax = normalize(TIP - NOCK), q = p - TIP; float along = dot(q, ax), side = dot(q, vec2(-ax.y, ax.x));
    float shaft = exp(-abs(side) / 3.) * smoothstep(-215., -190., along) * smoothstep(8., -4., along); c += uTint * uCharge * (shaft * 1.3 + 1.6 * exp(-length(q) / (10. + 14. * uCharge)));
    if (uShot >= 0.) {
      float head = uShot * 2900., fade = exp(-uShot * 3.4), t = along / max(head, 1.), w = mix(3., 46., pow(clamp(1. - t, 0., 1.), .6)) * (1. + uShot * 1.5);
      if (along > -10. && along < head + 20.) { float n = noise(vec2(along / 42. - uShot * 40., side / 9.)), n2 = noise(vec2(along / 15. - uShot * 70., side / 4. + 7.)), s = sin(along / 26. - uShot * 38.) * w * .6;
        float body = smoothstep(1., .0, abs(side) / w + n * .55 - .1), curl = smoothstep(.34, .0, abs(side - s) / w) + smoothstep(.34, .0, abs(side + s) / w); c += (uTint * body * 1.1 + (uTint * .6 + .5) * curl * (.5 + n2) + vec3(1.) * exp(-abs(side) / 2.6) * 1.1) * fade * smoothstep(-10., 30., along); }
      float ring = length(q * vec2(1.9, 1.)) - uShot * 620.; c += (uTint + .25) * exp(-abs(ring) / (6. + uShot * 46.)) * fade * .8;
    }
    gl_FragColor = vec4(max(c, 0.), 1.);
  }`;
const MOON = LIB + /* glsl */`
  varying vec2 vUv;
  float crater(vec2 q, float f, float seed) { vec2 g = q * f, id = floor(g); float h = 0.; for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) { vec2 c = id + vec2(float(x), float(y)); float k = hash(c + seed); if (k < .42) continue;
      float d = length(g - c - .2 - .6 * vec2(hash(c + seed + 9.1), hash(c + seed + 4.7))) / mix(.16, .46, (k - .42) / .58); h += -.75 * (1. - smoothstep(.25, .95, d)) + .5 * exp(-pow((d - 1.) * 5., 2.)); } return h / f; }
  float relief(vec2 q) { return crater(q, 2.3, 3.) * .8 + crater(q, 5.1, 17.) * .8 + crater(q, 11., 31.) * .7 + (noise(q * 14. + 40.) - .5) * .025; }
  void main() { vec2 q = (vUv - .5) * 3.2; float e = .014, h = relief(q), sea = smoothstep(.38, .64, noise(q * 1.5 + 5.3) * .62 + noise(q * 3.4 + 2.1) * .28 + noise(q * 9. + 8.) * .10); gl_FragColor = vec4((relief(q + vec2(e, 0.)) - h) / e, (relief(q + vec2(0., e)) - h) / e, h, sea); }`;

/* --------------------------------------------------------------- particles */
const stage = new THREE.Scene(), cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1), overlay = new THREE.Scene();
const quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2)); quad.frustumCulled = false; stage.add(quad);
const paint = new THREE.ShaderMaterial({ uniforms: U, vertexShader: QUAD, fragmentShader: PAINT, depthTest: false, depthWrite: false });
const PLACE = /* glsl */`vec4 screen(vec2 p, float depth) { vec2 uv = uvOf(p) - uCam * (depth - .45); return vec4((uv - uView.zw) / uView.xy * 2., 0., 1.); }`;
const seeded = (n) => () => ((n = Math.imul(n ^ (n >>> 15), 2246822519) + 0x9e3779b9 | 0), ((n ^ (n >>> 13)) >>> 0) / 4294967296);
/** Points with a home, a heading and four random numbers; the vertex shader does the rest. */
function points(name, list, order, vertex, fragment, blending = THREE.NormalBlending) {
  const g = new THREE.BufferGeometry(), a = new Float32Array(list.length * 3), b = new Float32Array(list.length * 4), c = new Float32Array(list.length * 2);
  list.forEach((o, i) => { a.set([o.x, o.y, 0], i * 3); b.set(o.r, i * 4); c.set([o.dx || 0, o.dy || 0], i * 2); });
  g.setAttribute('position', new THREE.BufferAttribute(a, 3)); g.setAttribute('aR', new THREE.BufferAttribute(b, 4)); g.setAttribute('aDir', new THREE.BufferAttribute(c, 2));
  const old = overlay.getObjectByName(name); if (old) { old.geometry.dispose(); old.material.dispose(); overlay.remove(old); }
  const m = new THREE.Points(g, new THREE.ShaderMaterial({ uniforms: U, transparent: true, premultipliedAlpha: true, depthTest: false, depthWrite: false, blending,
    vertexShader: LIB + PLACE + `attribute vec4 aR; attribute vec2 aDir; varying float vA, vK; varying vec4 vR; void main() { vR = aR; vA = 0.; vK = 0.; vec2 p = position.xy; float size = 1., depth = .5; ${vertex} gl_Position = vA > .002 ? screen(p, depth) : vec4(2., 2., 2., 1.); gl_PointSize = size * uPx; }`,
    fragmentShader: LIB + `varying float vA, vK; varying vec4 vR; void main() { vec2 d = gl_PointCoord - .5; float r = length(d) * 2., a = 0.; vec3 c = vec3(1.); ${fragment} gl_FragColor = vec4(c * a, a); }` }));
  m.name = name; m.renderOrder = order; m.frustumCulled = false; overlay.add(m);
}
function spray(flow, w, h) {
  const R = seeded(11), r4 = () => [R(), R(), R(), R()], drops = [], jets = [], embers = [], chips = [], lens = [];
  for (let i = 0; i < 60000 && drops.length < 900; i++) { const x = R() * w | 0, y = R() * h | 0, k = (y * w + x) * 4; if (flow[k + 2] < 90 || R() < .35) continue; drops.push({ x: x / w * W, y: y / h * H, dx: flow[k] / 127.5 - 1, dy: flow[k + 1] / 127.5 - 1, r: r4() }); }
  for (const [x, y] of [[548, 664], [606, 660], [716, 652], [818, 656]]) for (let i = 0; i < 90; i++) jets.push({ x: x + (R() - .5) * 34, y, dx: -Math.cos(R() * 2.4 + .3) - .5, dy: -(.35 + R()), r: r4() });
  for (let i = 0; i < 150; i++) embers.push({ x: R() * W * 1.1, y: 470 + R() * 330, r: r4() });
  for (let i = 0; i < 26; i++) chips.push({ x: R(), y: R(), r: r4() });
  for (let i = 0; i < 46; i++) lens.push({ x: R(), y: .15 + R() * .85, r: r4() });
  points('drops', drops, 2, `float k = fract(uT * (12. + floor(aR.x * 14.)) + aR.y); vec2 n = vec2(-aDir.y, aDir.x) * (aR.z - .5); float far = mix(40., 150., aR.w) * (1. + uSurge);
    p += (aDir * .8 + n * 1.3) * far * k + vec2(0., 70. * k * k - 16. * k); size = mix(1.2, 5.5, aR.z * aR.z * aR.z) * (1. - .4 * k); vA = sin(3.1416 * k) * mix(.95, .6, aR.z); depth = .62;`,
  `a = smoothstep(1., .55, r) * vA; c = mix(uTint * .9 + .25, vec3(1.), smoothstep(.6, .1, length(d + vec2(.12, .14)) * 2.)); if (vR.z > .8) a *= mix(.45, 1., smoothstep(.45, .95, r) + smoothstep(.3, .0, length(d + .14) * 2.));`);
  points('jets', jets, 3, `float k = fract(uT * (20. + floor(aR.x * 16.)) + aR.y); float s = mix(40., 175., aR.z) * (1. + .6 * uSurge); p += aDir * s * k + vec2(-60. * k, 190. * k * k); size = mix(1.5, 7., aR.w * aR.w) * (1. - .5 * k); vA = (1. - k) * smoothstep(0., .06, k); depth = .6;`,
  `a = smoothstep(1., .5, r) * vA; c = mix(uTint * .6 + .45, vec3(1.), .6);`);
  points('embers', embers, 4, `float n = 2. + floor(aR.x * 5.), k = fract(uT * n + aR.y); p += vec2(-150. * k * (.4 + aR.z) + 16. * sin(TAU * (k * 2. + aR.w)), -330. * k * (.4 + aR.w)); size = mix(1.4, 4.2, aR.z * aR.z); vA = uEmber * sin(3.1416 * k) * (.55 + .45 * sin(TAU * (uT * (40. + floor(aR.w * 40.)) + aR.x))); depth = mix(.2, .9, aR.z);`,
  `float g = exp(-r * r * 5.); a = g * vA; c = mix(vec3(1.4, .34, .05), vec3(1.6, .95, .45), g);`, THREE.AdditiveBlending);
  points('chips', chips, 5, `float k = fract(uT * (4. + floor(aR.x * 6.)) + aR.y); p = vec2(mix(W0 + 140., -140., k), mix(330., 800., position.y) + 60. * sin(TAU * (k + aR.z)) - 60. * k); size = mix(16., 92., aR.w * aR.w); vA = .85 * smoothstep(0., .1, k) * smoothstep(1., .9, k); vK = TAU * (k * (1. + floor(aR.z * 3.)) + aR.x); depth = 1.25;`.replace('W0', `${W}.`),
  `float s = sin(vK), o = cos(vK); d = mat2(o, s, -s, o) * d; float soft = mix(.05, .22, vR.w), e = max(abs(d.x) * 1.5 + abs(d.y) * .55, abs(d.y) * (1. + vR.z)) + .10 * noise(d * 9. + vR.xy * 50.); a = smoothstep(.36, .36 - soft, e) * vA; c = mix(vec3(.012, .017, .028), uTint * .16, smoothstep(.1, -.3, d.y + d.x));`);
  points('lens', lens, 6, `float k = fract(uT * (3. + floor(aR.x * 5.)) + aR.y); p = vec2(mix(W0 + 90., -90., k) , mix(120., 790., position.y) + 34. * sin(TAU * (k + aR.z))); size = mix(5., 34., aR.w * aR.w * aR.w); vA = mix(.62, .20, aR.w) * smoothstep(0., .1, k) * smoothstep(1., .9, k); depth = 1.1;`.replace('W0', `${W}.`),
  `a = smoothstep(1., .82, r) * vA * mix(.55, 1., smoothstep(.55, .95, r)); c = mix(uTint, vec3(1.), .55) * 1.15;`, THREE.AdditiveBlending);
}

/* ------------------------------------------------------------- compositing */
const post = (() => {
  const target = () => new THREE.WebGLRenderTarget(4, 4, { type: THREE.HalfFloatType, depthBuffer: false }), main = target(), g4 = [target(), target()], g16 = [target(), target()];
  const make = (fragmentShader, uniforms) => new THREE.ShaderMaterial({ uniforms, fragmentShader, vertexShader: QUAD, depthTest: false, depthWrite: false }), tex = (v = null) => ({ value: v }), vec = () => ({ value: new THREE.Vector2() });
  const down = make(`varying vec2 vUv; uniform sampler2D uTex; uniform vec2 uStep; uniform float uCut; void main() { vec3 c = vec3(0.); for (int y = 0; y < 4; y++) for (int x = 0; x < 4; x++) { vec3 k = min(texture2D(uTex, vUv + (vec2(float(x), float(y)) - 1.5) * uStep).rgb, 2.); c += uCut > 0. ? k * smoothstep(uCut, uCut + .4, max(k.r, max(k.g, k.b))) : k; } gl_FragColor = vec4(c / 16., 1.); }`, { uTex: tex(), uStep: vec(), uCut: { value: 0 } });
  const blur = make(`varying vec2 vUv; uniform sampler2D uTex; uniform vec2 uStep; void main() { vec3 c = texture2D(uTex, vUv).rgb * .1964; c += (texture2D(uTex, vUv + uStep * 1.4118).rgb + texture2D(uTex, vUv - uStep * 1.4118).rgb) * .2969; c += (texture2D(uTex, vUv + uStep * 3.2941).rgb + texture2D(uTex, vUv - uStep * 3.2941).rgb) * .0945; c += (texture2D(uTex, vUv + uStep * 5.1765).rgb + texture2D(uTex, vUv - uStep * 5.1765).rgb) * .0104; gl_FragColor = vec4(c, 1.); }`, { uTex: tex(), uStep: vec() });
  const final = make(LIB + `varying vec2 vUv; uniform sampler2D uTex, uNear, uWide; void main() { vec2 d = vUv - .5; vec3 c = texture2D(uTex, vUv).rgb; if (uFlash > .01) { c.r = texture2D(uTex, vUv + d * uFlash * .014).r; c.b = texture2D(uTex, vUv - d * uFlash * .014).b; }
      c += (texture2D(uNear, vUv).rgb * .26 + texture2D(uWide, vUv).rgb * .30) * uAir.x; c += uFlash * uFlash * (.4 + .6 * uAir.z) * (uTint * .5 + .5) * .35;
      float L = luma(c); c = mix(vec3(L), c, 1.10); c = mix(c, c * c * (3. - 2. * min(c, 1.)), .35 * step(c.x, 1.)); c = mix(c, .80 + .22 * (1. - exp(-(c - .80) / .22)), step(.80, c)); c *= 1. - uAir.y * smoothstep(.12, .66, dot(d, d) * 1.4);
      gl_FragColor = vec4(c + (hash(gl_FragCoord.xy + floor(uClock * 24.) * 7.) - .5) * .02, 1.); }`, { ...U, uTex: tex(main.texture), uNear: tex(g4[0].texture), uWide: tex(g16[0].texture) });
  const pass = (m, from, to, x, y) => { quad.material = m; if (from) { m.uniforms.uTex.value = from.texture; m.uniforms.uStep.value.set(x, y); } renderer.setRenderTarget(to); renderer.render(stage, cam); };
  const soften = (p, n) => { while (n--) { pass(blur, p[0], p[1], 1 / p[0].width, 0); pass(blur, p[1], p[0], 0, 1 / p[0].height); } };
  return {
    pass, size(w, h) { main.setSize(w, h); for (const t of g4) t.setSize(Math.ceil(w / 4), Math.ceil(h / 4)); for (const t of g16) t.setSize(Math.ceil(w / 16), Math.ceil(h / 16)); },
    render() { pass(paint, null, main); renderer.render(overlay, cam); down.uniforms.uCut.value = .62; pass(down, main, g4[0], 1 / main.width, 1 / main.height); down.uniforms.uCut.value = 0; pass(down, g4[0], g16[0], 1 / g4[0].width, 1 / g4[0].height); soften(g4, 1); soften(g16, 2); pass(final, null, null); },
    dispose() { for (const t of [main, ...g4, ...g16]) t.dispose(); for (const m of [down, blur, final]) m.dispose(); },
  };
})();
let moonMap = null;
function bakeMoon() {
  moonMap?.dispose(); moonMap = new THREE.WebGLRenderTarget(768, 768, { type: THREE.HalfFloatType, depthBuffer: false, generateMipmaps: true, minFilter: THREE.LinearMipmapLinearFilter });
  const { uMoonMap, ...rest } = U, m = new THREE.ShaderMaterial({ uniforms: rest, vertexShader: QUAD, fragmentShader: MOON, depthTest: false }); post.pass(m, null, moonMap); m.dispose(); uMoonMap.value = moonMap.texture;
}

/* ------------------------------------------------------------------ scenes */
const loader = new THREE.TextureLoader(); let mood = null, rider = null, loading = null;
async function texture(file) { const t = await loader.loadAsync(`./scenes/${file}`); t.colorSpace = THREE.NoColorSpace; t.minFilter = THREE.LinearMipmapLinearFilter; t.anisotropy = 4; return t; }
function pixels(image, w, h) { const c = document.createElement('canvas'); c.width = w; c.height = h; const x = c.getContext('2d', { willReadFrequently: true }); x.drawImage(image, 0, 0, w, h); return x.getImageData(0, 0, w, h).data; }
async function setMood(name) {
  if (name === mood || name === loading) return; loading = name; const s = SCENES[name], set = await Promise.all([texture(`${name}.jpg`), U.uFlow.value ?? texture('water_flow.png'), U.uMask.value ?? texture('water_mask.png')]);
  if (loading !== name || life.signal.aborted) { set[0].dispose(); return; }
  if (mood) { canvas.classList.remove('ready'); await new Promise((r) => setTimeout(r, 900)); }
  for (const [k, t] of [['uPaint', set[0]], ['uFlow', set[1]], ['uMask', set[2]]]) { if (U[k].value !== t) U[k].value?.dispose(); U[k].value = t; }
  U.uTint.value.set(...s.tint); U.uRain.value = s.rain; U.uEmber.value = s.ember; U.uMoonOn.value = s.moon; U.uAir.value.set(...s.air); rider = pixels(set[2].image, 168, 96); spray(pixels(set[1].image, 336, 192), 336, 192); mood = name; loading = null; canvas.classList.add('ready');
}

/* ---------------------------------------------------------- time and story */
const story = (() => {
  const facts = [
    ['± 595 M', 'Lahir di Makkah, dari Bani Zuhrah, kabilah ibunda Nabi Muhammad.'],
    ['± 610 M', 'Memeluk Islam saat berusia sekitar 17 tahun, termasuk yang paling awal.'],
    ['623 M · 1 H', 'Melepaskan anak panah pertama di jalan Islam, dalam ekspedisi Ubaidah bin al-Harits.'],
    ['625 M · 3 H', 'Berdiri melindungi Nabi dengan panahnya dalam Perang Uhud.'],
    ['636 M', 'Memimpin pasukan Muslim menghadapi Persia Sasaniyah dalam Perang Qadisiyyah.'],
    ['± 638 M · 17 H', 'Mendirikan kota Kufah pada masa Khalifah Umar, dan menjadi gubernurnya.'],
    ['± 674 M · 55 H', 'Wafat di al-Aqiq dekat Madinah, dan dimakamkan di Baqi.'],
  ];
  const el = document.getElementById('fact'); let i = -1, left = 0, swap = 0, wanted = 0; const show = (n, hold) => { wanted = n; left = hold; swap = .6; el.classList.add('off'); };
  return { pin: () => { if (i !== 2) show(2, 12); }, update(dt) { left -= dt; if (left <= 0) show((i + 1) % facts.length, 12);
    if (swap > 0 && (swap -= dt) <= 0) { i = wanted; const b = document.createElement('b'); b.textContent = facts[i][0]; el.replaceChildren(b, facts[i][1].replace(/-/g, '\u2060-\u2060')); el.classList.remove('off'); } } };
})();
const sky = { hour: Q.has('time') ? Number(Q.get('time')) || 0 : null, pick: Q.get('scene'), wait: 0 };
const clockTime = document.querySelector('#clock strong'), clockDate = document.querySelector('#clock span'), gregorian = new Intl.DateTimeFormat('id-ID', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
function updateSky(dt) {
  sky.wait -= dt; if (sky.wait > 0) return; sky.wait = 1;
  const now = new Date(); if (sky.hour !== null) now.setHours(Math.floor(sky.hour), Math.round(sky.hour % 1 * 60), 0);
  const h = now.getHours() + now.getMinutes() / 60, date = hijri(now, CFG.sunset, CFG.hijriOffset), a = moonAngle(Number(Q.get('hijri')) || date.day);
  U.uMoon.value.z = a; U.uMoon.value.w = a < Math.PI ? .45 : -.45; U.uFull.value = (1 - Math.cos(a)) / 2; setMood(sky.pick && SCENES[sky.pick] ? sky.pick : moodAt(h)).catch(fail);
  const t = `${String(now.getHours()).padStart(2, '0')}.${String(now.getMinutes()).padStart(2, '0')}`; if (clockTime.textContent !== t) clockTime.textContent = t; const d = `${date.text} · ${gregorian.format(now)}`; if (clockDate.textContent !== d) clockDate.textContent = d;
}

/* ------------------------------------------------------------------ action */
const act = { shot: -1, charge: -1, surge: 0, bolt: 0, next: 7, flash: 0 };
function onRider(x, y) { if (!rider) return false; const v = U.uView.value, u = (x / innerWidth - .5) * v.x + v.z, w = 1 - ((.5 - y / innerHeight) * v.y + v.w), i = Math.round(u * 168), j = Math.round(w * 96); for (let a = -2; a <= 2; a++) for (let b = -2; b <= 2; b++) if (rider[((j + b) * 168 + i + a) * 4 + 1] > 120) return true; return false; }
function click(x, y) { if (onRider(x, y)) { if (act.charge < 0 && (act.shot < 0 || act.shot > .7)) { act.charge = 0; story.pin(); } } else act.surge = 1; }
function step(dt) {
  U.uClock.value = (U.uClock.value + dt) % 3600; act.surge = Math.max(0, act.surge - dt / 2.8);
  if (act.charge >= 0 && (act.charge += dt) > .62) { act.charge = -1; act.shot = 0; act.flash = 1; act.surge = 1; act.bolt = 1; }
  if (act.shot >= 0 && (act.shot += dt) > 2) act.shot = -1; act.flash *= Math.exp(-6 * dt); act.bolt *= Math.exp(-5 * dt);
  if (U.uRain.value > 0 && (act.next -= dt) <= 0) { act.next = 8 + Math.random() * 12; act.bolt = .5 + Math.random() * .4; act.again = .14; } if (act.again > 0 && (act.again -= dt) <= 0) act.bolt = Math.max(act.bolt, .7);
  const s = act.surge > 0 ? Math.sin(Math.PI * Math.sqrt(act.surge)) ** 2 : 0; U.uSurge.value = s; U.uShot.value = act.shot; U.uFlash.value = act.flash < .01 ? 0 : act.flash; U.uBolt.value = act.bolt < .004 ? 0 : act.bolt; const c = Math.max(0, act.charge) / .62; U.uCharge.value = c * c * (1 + .15 * Math.sin(U.uClock.value * 60));
  updateSky(dt); story.update(dt);
}

/* ------------------------------------------------------------ frame, sizes */
let sized = ''; const pointer = new THREE.Vector2(), aim = new THREE.Vector2();
function resize() {
  const w = Math.max(1, innerWidth), h = Math.max(1, innerHeight), dpr = Math.min(devicePixelRatio || 1, CFG.maxPixelRatio); if (sized === (sized = `${w}x${h}@${dpr}`)) return;
  renderer.setPixelRatio(dpr); renderer.setSize(w, h, false); post.size(Math.floor(w * dpr), Math.floor(h * dpr)); const s = Math.max(w / W, h / H) * CFG.zoom, vx = w / (W * s), vy = h / (H * s), slack = (1 / CFG.zoom - vx) / 2;
  U.uView.value.set(vx, vy, .5 + THREE.MathUtils.clamp(CFG.focusX - .5, -Math.max(0, slack), Math.max(0, slack)), .5); U.uPx.value = s * dpr;
}
let raf = 0, last = 0, clock = 0;
function draw(time, px = pointer.x, py = pointer.y) { if (!mood) return; const t = time / CFG.loop % 1, a = t * Math.PI * 2; U.uT.value = t; U.uCam.value.set(px * .016 + .007 * Math.sin(a), py * .010 + .004 * Math.sin(a * 2)); post.render(); }
function frame(now) { raf = requestAnimationFrame(frame); const dt = (now - last) / 1000; if (dt < 1 / CFG.fps - .002) return; last = now; const s = Math.min(dt, .1); clock = (clock + s) % CFG.loop; pointer.lerp(aim, 1 - Math.exp(-2.6 * s)); step(s); draw(clock); }
const start = () => { if (!raf && !document.hidden && !life.signal.aborted) { last = performance.now(); raf = requestAnimationFrame(frame); } }, stop = () => { cancelAnimationFrame(raf); raf = 0; };
const fail = (err) => { console.error(err); msg.textContent = `Gagal memuat wallpaper: ${err?.message || 'aset tidak ditemukan'}`; };
function dispose() { stop(); life.abort(); overlay.traverse((o) => { o.geometry?.dispose(); o.material?.dispose(); }); for (const k of ['uPaint', 'uFlow', 'uMask']) U[k].value?.dispose(); moonMap?.dispose(); post.dispose(); renderer.dispose(); }

/* -------------------------------------------------------------------- boot */
try {
  if (Q.get('text') === '0') document.body.classList.add('clean');
  bakeMoon(); resize(); on(window, 'resize', resize, { passive: true });
  if (CFG.mouse) { on(window, 'pointermove', (e) => aim.set(e.clientX / innerWidth * 2 - 1, 1 - e.clientY / innerHeight * 2), { passive: true }); on(document.documentElement, 'pointerleave', () => aim.set(0, 0)); }
  on(canvas, 'click', (e) => click(e.clientX, e.clientY)); on(canvas, 'pointermove', (e) => { canvas.style.cursor = onRider(e.clientX, e.clientY) ? 'pointer' : ''; }, { passive: true });
  on(document.querySelector('#story header'), 'click', () => document.getElementById('story').classList.toggle('open'));
  on(window, 'keydown', (e) => { if (e.key.toLowerCase() !== 't' || e.ctrlKey || e.metaKey || e.altKey) return; const n = [...Object.keys(SCENES), null], i = n.indexOf(sky.pick ?? null); sky.pick = i === n.length - 1 ? n[(n.indexOf(mood) + 1) % (n.length - 1)] : n[(i + 1) % n.length]; sky.wait = 0; });
  on(document, 'visibilitychange', () => (document.hidden ? stop() : start())); on(canvas, 'webglcontextlost', (e) => { e.preventDefault(); stop(); }); on(canvas, 'webglcontextrestored', () => { bakeMoon(); start(); }); on(window, 'pagehide', (e) => { if (!e.persisted) dispose(); });
  start(); window.parallax = { draw, start, stop, step, click, onRider, dispose, renderer, CFG, U, act, sky, ready: () => !!mood, mood: () => mood };
} catch (err) { fail(err); }
