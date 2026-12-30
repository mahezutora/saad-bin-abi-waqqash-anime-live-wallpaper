import * as THREE from 'three';
import { hijri, light, moonAngle } from './sky-clock.js';

/* ---------------------------------------------------------------- settings
   URL options:  ?fps=30     frame limit (default 60)
                 ?mouse=0    ignore the pointer, idle drift only
                 ?record=1   save one full loop as .webm (picture only, no text)
                 ?text=0     hide name, story and clock
                 ?time=21.5  preview an hour (0-24)     ?hijri=14  preview a moon
   Click the rider: next pose.  Click elsewhere: gust of wind.  Key T: preview dawn/day/dusk/night. */
const Q = new URLSearchParams(location.search);
const CFG = {
  loop: 24,                 // seconds; every motion repeats exactly after this
  maxPixelRatio: 1.5,
  fps: Math.max(1, Number(Q.get('fps')) || 60),
  mouse: Q.get('mouse') !== '0' && Q.get('record') !== '1',
  camX: 0.075, camY: 0.03,  // pointer range, virtual camera metres
  driftX: 0.022, driftY: 0.008,
  damping: 2.6,             // higher = snappier
  zoom: 1.05,               // overscan that hides the layer edges
  focusX: 0.42,             // part of the picture kept visible on narrow screens
  dust: 170,
  sunrise: 5.75, sunset: 18,// local hours; adjust to your city
  hijriOffset: 0,           // -1 / +1 if the local calendar differs
  raiseSeconds: 6.5, aimSeconds: 2.6,
};
const W = 2576, H = 1449;   // picture units shared by all layers and shaders

const canvas = document.getElementById('stage');
const msg = document.getElementById('msg');
const life = new AbortController();             // removes every listener at once
const on = (target, type, fn, opt = {}) => target.addEventListener(type, fn, { signal: life.signal, ...opt });

const renderer = new THREE.WebGLRenderer({ canvas, antialias: false, alpha: false, powerPreference: 'low-power' });
renderer.setClearColor(0x2b2723);
const scene = new THREE.Scene();
const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 10);
camera.position.z = 5;
const world = new THREE.Group();
scene.add(world);

/* ----------------------------------------------------------------- shaders */
const shared = {
  uPhase: { value: 0 }, uCam: { value: new THREE.Vector2() }, uPx: { value: 1 }, uTime: { value: 0 },
  uDay: { value: 0 }, uNight: { value: 0 }, uGust: { value: 0 }, uFull: { value: 0 },
  uMoon: { value: new THREE.Vector4(1500, 200, Math.PI, 0) },   // x, y, phase angle, tilt
  uFlash: { value: 0 }, uFly: { value: -1 },                    // release flash, seconds since release
  uMoonMap: { value: null }, uBack: { value: null }, uAmb: { value: null }, uRes: { value: new THREE.Vector2(1, 1) },   // blurred scenery: light for the rider
  uIdle: { value: null }, uRaise: { value: null }, uAimed: { value: null }, uShows: { value: new THREE.Vector3(1, 0, 0) },
  uShadow: { value: new THREE.Vector2() },                      // hoof shadows for raise / aim
};

const COMMON = /* glsl */`
  uniform float uPhase, uGust, uTime;          // phase: 0..2pi over one loop
  uniform vec2 uCam;
  const vec2 SIZE = vec2(${W}., ${H}.);
  const float F = 3577.8, HORIZON = 700., PIVOT = .0625;   // focal length (px), horizon row, half of the rider's 1/depth
  vec2 toPicture(vec2 uv) { return vec2(uv.x, 1. - uv.y) * SIZE; }
  vec4 place(vec2 p, float inv) {              // picture point + inverse depth (1/m) -> screen
    p += vec2(-uCam.x, uCam.y) * F * (inv - PIVOT);
    return projectionMatrix * modelViewMatrix * vec4(p.x - SIZE.x * .5, SIZE.y * .5 - p.y, 0., 1.);
  }`;

const VERTEX = {
  sky: `varying vec2 vUv; void main() { vUv = uv; gl_Position = place(toPicture(uv), 0.); }`,
  far: `varying vec2 vUv; void main() { vUv = uv; vec2 p = toPicture(uv); gl_Position = place(p, max(p.y - HORIZON, 0.) / (17.36 * F)); }`,
  fg: `varying vec2 vUv; uniform sampler2D uDepth;
    void main() { vUv = uv; gl_Position = place(toPicture(uv), mix(1./14., 1./6., texture2D(uDepth, uv).r)); }`,
  hero: `varying vec2 vUv; uniform sampler2D uDepth, uMask;
    float flick(float t, float c) { float d = (t - c) * 90.; return exp(-d * d); }
    void main() {
      vUv = uv; vec2 p = toPicture(uv), o = vec2(0.); vec3 m = texture2D(uMask, uv).rgb; float inv = mix(1./14., 1./6., texture2D(uDepth, uv).r);
      // cape and scarf: waves travelling away from the shoulder
      float a = 6.2832 * (735. - p.x) / 250. + p.y / 70., t = uPhase * 9.;
      vec2 WAVE = vec2(4. * sin(t - a - 1.2), 14. * sin(t - a) + 4. * sin(uPhase * 14. - a * 1.7)) * (1. + uGust * .9) + uGust * vec2(-10., -16.);
      o += m.r * WAVE;
      // tail
      a = p.y / 95.; o += m.g * vec2(-26. * uGust + 13. * sin(uPhase * 6. - a) + 4. * sin(uPhase * 11. - a * 2.), 2. * cos(uPhase * 6. - a));
      // horse: slow nod around the withers, ear flicks
      vec2 d = p - vec2(1090., 640.); float n = .015 * sin(uPhase * 3. + .6) + .006 * sin(uPhase * 5.); o += m.b * n * vec2(-d.y, d.x);
      float ear = (1. - smoothstep(350., 404., p.y)) * smoothstep(1255., 1275., p.x) * (1. - smoothstep(1315., 1330., p.x)), lt = uPhase / 6.2832;
      o.x -= 11. * ear * (flick(lt, .30) + flick(lt, .325) + flick(lt, .78));
      // rider: breathing
      float b = sin(uPhase * 6.), w = (1. - smoothstep(470., 650., p.y)) * smoothstep(752., 850., p.x) * (1. - smoothstep(985., 1190., p.x));
      vec2 c = (p - vec2(880., 430.)) / 90.; o += b * vec2(exp(-dot(c, c)) * (p.x - 880.) * .018, -3.4 * w);
      gl_Position = place(p + o, inv);
    }`,
  // other poses: rigid at ground depth, moving around the standing hooves
  pose: `varying vec2 vUv; uniform sampler2D uMask; uniform vec2 uPivot; uniform float uAim, uKick;
    void main() {
      vUv = uv; vec2 p = toPicture(uv), o = vec2(0.); vec3 m = texture2D(uMask, uv).rgb;
      float a = 6.2832 * (740. - p.x) / 260. + p.y / 80., t = uTime * mix(3.4, 6., uAim), g = 1. + uGust * .7;
      o += m.r * g * vec2(5. * sin(t - a - 1.2), 15. * sin(t - a) + 5. * sin(t * 1.6 - a * 1.7));
      o += m.g * g * vec2(6. * sin(t * .8 + p.x / 60.), 13. * sin(t * .8 + p.x / 75.));
      vec2 d = p - uPivot; float n = m.b * .012 * sin(uTime * 1.7); o += n * vec2(-(p.y - 700.), p.x - 1050.);
      float r = mix(uKick * .20 + .013 * sin(uTime * 1.5), uKick * .05 + .004 * sin(uTime * 3.), uAim);      // rearing up / settling in
      o += vec2(-d.y, d.x) * r + uAim * vec2(-150. * uKick, 3. * sin(uTime * 2.2));
      gl_Position = place(p + o, .128);
    }`,
  flat: `varying vec2 vUv; void main() { vUv = uv; gl_Position = place(toPicture(uv), .1); }`,
  screen: `varying vec2 vUv; void main() { vUv = uv; gl_Position = place(toPicture(uv), PIVOT); }`,
  arrow: `varying vec2 vUv; varying float vFly; uniform float uFly;
    void main() { vUv = uv; vFly = min(uFly * 6., 1.); float x = uFly * 4300.; gl_Position = place(toPicture(uv) + vec2(x, x * .068 + uFly * uFly * 160.), .128); }`,
};

const FRAG_COMMON = /* glsl */`
  uniform float uPhase, uDay, uNight, uFull, uTime; uniform vec4 uMoon; uniform vec3 uShows;
  const vec2 SIZE = vec2(${W}., ${H}.);
  vec2 toPictureF(vec2 uv) { return vec2(uv.x, 1. - uv.y) * SIZE; }
  float luma(vec3 c) { return dot(c, vec3(.299, .587, .114)); }
  float hash(vec2 p) { vec3 q = fract(vec3(p.xyx) * .1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
  float noise(vec2 p, float per) { vec2 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f); vec2 a = vec2(mod(i.x, per), i.y), b = vec2(mod(i.x + 1., per), i.y);
    return mix(mix(hash(a), hash(b), f.x), mix(hash(a + vec2(0., 1.)), hash(b + vec2(0., 1.)), f.x), f.y); }
  float crater(vec2 q, float f, float seed) {                      // bowls with raised rims
    vec2 g = q * f, id = floor(g); float h = 0.;
    for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) { vec2 c = id + vec2(float(x), float(y)); float k = hash(c + seed); if (k < .42) continue;
      float d = length(g - c - .2 - .6 * vec2(hash(c + seed + 9.1), hash(c + seed + 4.7))) / mix(.16, .46, (k - .42) / .58); h += -.75 * (1. - smoothstep(.25, .95, d)) + .5 * exp(-pow((d - 1.) * 5., 2.)); }
    return h / f; }
  float relief(vec2 q) { return crater(q, 2.3, 3.) * .8 + crater(q, 5.1, 17.) * .8 + crater(q, 11., 31.) * .7 + (noise(q * 14. + 40., 512.) - .5) * .025; }
  float sunGlow(vec2 p) { vec2 d = (p - vec2(2500., 500.)) / vec2(1050., 330.); return exp(-dot(d, d)); }
  // golden-hour picture -> noon or moonlight.  The moon is the only key light at night: near it things are bright, away from it they sink into indigo
  float moonPower() { return .45 + .55 * uFull; }
  vec3 gradeAt(vec3 c, vec2 p) {
    float L = luma(c); vec3 gold = mix(vec3(L), c, 1.08) * vec3(1.02, .94, .96);
    vec3 noon = mix(vec3(L), c, .95) * vec3(1.04, 1.13, 1.30); noon = 1. - exp(-noon * 1.25); noon = mix(noon, noon * noon * (3. - 2. * noon), .55) * 1.10;
    float near = exp(-length((p - uMoon.xy) / vec2(1000., 900.))), n = pow(L, 1.35);
    vec3 moonlit = mix(vec3(.020, .026, .075), mix(vec3(.17, .29, .50), vec3(.40, .60, .80), near), n) * (.50 + 1.25 * near * moonPower() + .25 * uFull) + (c - L) * vec3(.17, .13, .18);
    return mix(mix(gold, noon, uDay), max(moonlit, 0.), uNight);
  }
  vec3 grade(vec3 c) { return gradeAt(c, vec2(1000., 900.)); }
  vec3 poseLight() { return vec3(1., .40, .10) * uShows.y + vec3(.16, .50, 1.) * uShows.z; }\n`;
const FRAGMENT = {
  // moon surface, painted once into a texture: slope x, slope y, height, dark seas
  moonBake: `varying vec2 vUv; void main() { vec2 q = (vUv - .5) * 3.2; float e = .014, h = relief(q);
      float sea = smoothstep(.40, .62, noise(q * 1.5 + 5.3, 64.) * .62 + noise(q * 3.4 + 2.1, 64.) * .28 + noise(q * 9. + 8., 64.) * .10);
      gl_FragColor = vec4((relief(q + vec2(e, 0.)) - h) / e, (relief(q + vec2(0., e)) - h) / e, h, sea); }`,
  sky: `varying vec2 vUv; uniform sampler2D uMap, uMoonMap;
    void main() {
      vec2 q = toPictureF(vUv), p = q; float w = 1. - smoothstep(330., 610., p.y), s = p.x / 330. + p.y / 210.;
      p += w * vec2(15. * sin(uPhase + s), 6. * cos(uPhase * 2. + s * 1.3)); vec3 c = texture2D(uMap, vec2(p.x, SIZE.y - p.y) / SIZE).rgb;
      float sun = exp(-length((p - vec2(2480., 470.)) / vec2(900., 380.)) * 1.6); c *= 1. + sun * (.05 * sin(uPhase * 2.) + .03 * sin(uPhase * 5. + 1.));
      float L = luma(c), low = smoothstep(380., 700., p.y);
      vec3 noon = mix(vec3(.13, .37, .74), vec3(.96, .98, 1.), smoothstep(.28, .76, L + low * .06)); noon = mix(noon, vec3(.58, .78, .94), low * .60); noon = mix(noon, c * 1.1, .10);
      c = mix(vec3(L), c, 1.12) * vec3(1.02, .93, .97);
      if (uNight < .001) { gl_FragColor = vec4(mix(c, noon, uDay), 1.); return; }
      float md = length(q - uMoon.xy), cloud = smoothstep(.36, .80, L) * (1. - .75 * sunGlow(p)), pow1 = moonPower(), h01 = clamp(q.y / 700., 0., 1.);
      vec3 night = mix(vec3(.010, .026, .062), vec3(.040, .120, .225), h01 * h01) + vec3(.05, .035, .11) * smoothstep(.55, 1., h01);
      night += vec3(.13, .30, .52) * exp(-md / 420.) * .62 * pow1 + vec3(.07, .15, .31) * exp(-md / 1000.) * .55 * pow1;      // air glowing around the moon
      vec3 lit = mix(vec3(.050, .070, .170), vec3(.68, .80, 1.), exp(-max(md - 230., 0.) / 420.) * pow1); night = mix(night, lit * (.45 + .75 * L), cloud * .80);
      // stars
      vec2 g = q / 15., id = floor(g), f = fract(g) - .5; float h = hash(id + 3.), star = step(.955, h) * smoothstep(.20, .0, length(f - (vec2(hash(id + 7.), hash(id + 11.)) - .5) * .5));
      night += star * (.35 + .65 * hash(id)) * (.7 + .3 * sin(uPhase * (4. + floor(h * 400.) - 380.) + h * 900.)) * (1. - smoothstep(.36, .56, L)) * (1. - smoothstep(420., 640., q.y)) * vec3(.80, .88, 1.) * (1. - .45 * uFull);
      // moon: a large painted globe standing in the same air and behind the same clouds as everything else
      vec2 m = (q - uMoon.xy) / 262.; float r = length(m), a = uMoon.z; vec3 dir = normalize(vec3(sin(a) * cos(uMoon.w), sin(a) * sin(uMoon.w), -cos(a)));
      float body = smoothstep(1.004, .994, r), veil = cloud * smoothstep(-.75, .95, m.y + .35 * sin(p.x / 210.)) * .80;
      float drift = uPhase / 6.2832, wisp = noise(vec2(q.x / 322. - drift * 8., q.y / 34.), 8.) * .6 + noise(vec2(q.x / 161. - drift * 8., q.y / 15. + 5.), 16.) * .4;   // thin clouds sliding past
      veil = max(veil, smoothstep(.50, .78, wisp) * smoothstep(-.15, .75, m.y) * .72);
      if (r < 1.02) {
        float z = sqrt(max(.0004, 1. - r * r)); vec2 g2 = m * (1.45 - .45 * z); vec4 k = texture2D(uMoonMap, g2 / 3.2 + .5);
        vec3 n = normalize(vec3(m, z) - vec3(k.xy, 0.) * .055 * smoothstep(0., .5, z)); float lit1 = smoothstep(-.06, .34, dot(n, dir));
        vec3 face = mix(vec3(.50, .62, .82), vec3(1.04, 1., .90), k.w) * (.97 + .45 * clamp(k.z, -.25, .15)) * mix(.80, 1.04, pow(z, .55));
        vec3 ball = mix(night * .92 + vec3(.020, .030, .065) * z, face * .80, lit1); night = mix(night, mix(ball, lit * (.55 + .6 * L), veil), body);
      }
      vec2 side = r > 0. ? m / r : m; float toward = mix(.5 + .5 * dot(side, normalize(dir.xy + 1e-4)), 1., uFull), out1 = max(r - 1., 0.);
      night += (1. - body) * vec3(.50, .68, 1.) * .40 * exp(-out1 * 7.) * toward * pow1;
      gl_FragColor = vec4(mix(mix(c, noon, uDay), night, uNight), 1.); }`,
  far: `varying vec2 vUv; uniform sampler2D uMap, uLights;
    void main() {
      vec4 c = texture2D(uMap, vUv, .7); vec2 p = toPictureF(vUv); float t = uPhase / 6.2832; c.a = mix(c.a, smoothstep(.45, 1., c.a), max(uDay, uNight));                     // mist rolling through the valley
      float n = noise(vec2(p.x / 330. - t * 8., p.y / 85.), 8.) * .6 + noise(vec2(p.x / 140. - t * 16., p.y / 45. + 7.), 16.) * .4;
      float band = smoothstep(720., 900., p.y) * (1. - .45 * smoothstep(1150., 1400., p.y));
      float fog = smoothstep(.36, .85, n) * band; c.rgb = gradeAt(c.rgb, p) * (1. - uNight * .45 * sunGlow(p));
      vec3 air = mix(mix(vec3(.93, .62, .47), vec3(.70, .82, .93), uDay), mix(vec3(.075, .105, .27), vec3(.22, .32, .62), exp(-length((p - vec2(uMoon.x, 760.)) / vec2(900., 420.))) * moonPower()), uNight);
      c.rgb = mix(c.rgb, air, clamp((1. - smoothstep(640., 1020., p.y)) * .62 + fog * .42, 0., .85));           // distance fades into the colour of the sky
      vec3 l = texture2D(uLights, vUv).rgb; float fl = .82 + .18 * sin(uPhase * (20. + floor(l.g * 30.)) + l.g * 60.);
      c.rgb += uNight * fl * (l.r * vec3(1., .74, .38) + l.b * vec3(.62, .30, .09)) * (1. - .45 * smoothstep(.5, .9, n) * band);
      gl_FragColor = vec4(c.rgb * c.a, c.a); }`,
  fg: `varying vec2 vUv; uniform sampler2D uMap, uIdle, uRaise, uAimed; uniform vec2 uShadow;
    float blob(vec2 p, vec2 c, vec2 r) { vec2 d = (p - c) / r; return exp(-dot(d, d)); }
    void main() { vec4 c = texture2D(uMap, vUv); vec2 p = toPictureF(vUv);
      float s = uShadow.x * max(max(blob(p, vec2(530., 1330.), vec2(75., 15.)), blob(p, vec2(765., 1284.), vec2(75., 14.))), .62 * blob(p, vec2(640., 1318.), vec2(400., 34.)));
      s = max(s, uShadow.y * max(max(blob(p, vec2(728., 1327.), vec2(80., 15.)), blob(p, vec2(845., 1306.), vec2(70., 13.))), .66 * blob(p, vec2(760., 1335.), vec2(470., 36.))));
      if (p.y > 1240.) {                                                       // the rider's own shape, thrown on the ground away from the light
        float y0 = 1306., k = mix(mix(2.6, 7., uDay), 3.2, uNight), lean = mix(mix(2.6, .5, uDay), (uMoon.x - 860.) / 420., uNight), d = p.y - y0; vec2 q = vec2(p.x + d * lean, y0 - 26. - max(d, -30.) * k); q = vec2(q.x, SIZE.y - q.y) / SIZE;
        float thrown = textureLod(uIdle, q, 3.5).a * uShows.x + textureLod(uRaise, q, 3.5).a * uShows.y + textureLod(uAimed, q, 3.5).a * uShows.z;
        float feet = uShows.x * max(max(blob(p, vec2(547., 1294.), vec2(80., 14.)), blob(p, vec2(728., 1272.), vec2(75., 13.))), max(blob(p, vec2(1020., 1345.), vec2(85., 15.)), blob(p, vec2(1130., 1317.), vec2(80., 14.))));
        s = max(max(s, feet), min(thrown, 1.) * smoothstep(1262., 1310., p.y) * .85);
      }
      c.rgb = gradeAt(c.rgb, p) * (1. - .74 * s * mix(vec3(1.), vec3(1., .93, .80), uNight));
      vec2 fl = (p - vec2(800., 1300.)) / vec2(720., 210.); c.rgb += poseLight() * exp(-dot(fl, fl)) * (.10 + .75 * luma(texture2D(uMap, vUv).rgb)) * mix(.75, .35, uDay) * (1. - .6 * s); gl_FragColor = vec4(c.rgb * c.a, c.a); }`,
  hero: `varying vec2 vUv; uniform sampler2D uMap; uniform float uShow; uniform sampler2D uBack, uAmb; uniform vec2 uRes;
    float solid(vec2 q, float lod) { return textureLod(uMap, q, lod).a; }
    void main() { vec4 c = texture2D(uMap, vUv); if (c.a < .004) discard; vec2 p = toPictureF(vUv);
      if (uShow < 1.) {                                                                                      // soft wipe, like blown sand
        float n = noise(vec2(p.x / 210. + p.y / 420., p.y / 120.), 512.) * .45 + (1. - p.y / SIZE.y) * .55, e = smoothstep(n - .38, n + .38, uShow * 1.76 - .38);
        c.rgb = mix(c.rgb, vec3(.80, .63, .44), e * (1. - e) * 1.1); c.a *= e;
      }
      // the rider is lit by the picture he stands in: key light from sun or moon, fill from the blurred scenery behind him
      vec3 raw = c.rgb; float lum = luma(raw); vec2 scr = gl_FragCoord.xy / uRes; vec3 amb = texture2D(uAmb, scr).rgb, back = texture2D(uBack, scr).rgb;
      vec2 e = 30. / SIZE; float r = solid(vUv + vec2(e.x, 0.), 4.6), l = solid(vUv - vec2(e.x, 0.), 4.6), u = solid(vUv + vec2(0., e.y), 4.6), d = solid(vUv - vec2(0., e.y), 4.6);
      vec2 n = vec2(l - r, u - d), L = normalize(mix(mix(vec2(2480., 420.) - p, vec2(900., -1100.), uDay), uMoon.xy - p, uNight));
      float side = dot(n, L), form = smoothstep(-.32, .42, side), edge = 1. - smoothstep(.50, 1., (r + l + u + d) * .25);
      vec3 gold = mix(vec3(lum), raw, 1.05) * mix(vec3(.60, .48, .60), vec3(1.12, .92, .76), form * .75 + .12);
      vec3 noon = raw * mix(vec3(.80, .86, 1.02), vec3(1.14, 1.10, 1.04), form * .7 + .2);
      vec3 cool = mix(vec3(lum), raw, 1.) * mix(vec3(.23, .27, .43), vec3(.70, .80, 1.), form * .8 + .10 * uFull) + vec3(.010, .014, .040);
      c.rgb = mix(mix(gold, noon, uDay), cool * (.72 + .5 * moonPower()), uNight);
      vec3 hue = amb / max(luma(amb), .02); c.rgb *= mix(vec3(1.), clamp(hue, .4, 1.8), .22);
      float rim = 1. - solid(vUv + vec2(L.x, -L.y) * 5. / SIZE, 1.), soft = 1. - solid(vUv + vec2(L.x, -L.y) * 26. / SIZE, 3.4);
      vec3 key = mix(mix(vec3(1.25, .66, .28), vec3(.9, .9, .82) * .55, uDay), vec3(.66, .84, 1.20) * (.35 + .75 * moonPower()), uNight);
      c.rgb += key * (rim * .85 + soft * soft * .11) * (1. - .55 * smoothstep(.5, .9, lum)); c.rgb = mix(c.rgb, max(c.rgb, min(back, vec3(.62, .66, .74))), edge * edge * .34);
      c.rgb = mix(c.rgb, amb * 1.15, smoothstep(1020., 1400., p.y) * .16);                                   // feet stand in the same haze
      c.rgb += poseLight() * edge * (.07 + .60 * lum) * uShow; gl_FragColor = vec4(c.rgb * c.a, c.a); }`,
  // painted slash (water or fire) swept around the rider; black paper becomes transparent
  slash: `varying vec2 vUv; uniform sampler2D uMap; uniform float uShow, uSweep, uSpin; uniform vec4 uRect;
    void main() { vec2 p = toPictureF(vUv), d = (p - uRect.xy) / uRect.zw; float c = cos(uSpin), s = sin(uSpin); vec2 q = mat2(c, s, -s, c) * d;
      if (max(abs(q.x), abs(q.y)) > .5) discard;
      q += .010 * vec2(sin(uTime * 3. + q.y * 22.), cos(uTime * 2.6 + q.x * 19.)); vec3 k = texture2D(uMap, vec2(q.x + .5, .5 - q.y)).rgb; float a = max(k.r, max(k.g, k.b)); a = smoothstep(.10, .42, a);
      float turn = fract(atan(-q.y, -q.x) / 6.2832 + .5 + .16), wipe = smoothstep(turn - .10, turn, uSweep * 1.15) * (1. - smoothstep(turn - .05, turn + .25, (uSweep - 1.) * 1.3));
      float tear = smoothstep(.0, .25, uShow * 1.3 - noise(p / 38., 512.) * .8); a *= wipe * tear * smoothstep(.5, .44, max(abs(q.x), abs(q.y)));
      gl_FragColor = vec4(k * a * mix(1.05, .90, uNight), a * .92); }`,
  // glowing wisps that stream up from the outline of the pose
  aura: `varying vec2 vUv; uniform sampler2D uMap; uniform float uShow, uCold;
    void main() { vec2 p = toPictureF(vUv); if (p.x < 40. || p.x > 1640.) discard; float t = uTime, f = 0., glow = 0.;
      float n = noise(vec2(p.x / 58. + sin(p.y / 90. - t * 2.) * .6, p.y / 210. + t * 2.6), 512.), v = noise(vec2(p.x / 24. + 7. + sin(p.y / 50. - t * 3.) * .4, p.y / 110. + t * 4.2), 512.);
      for (int i = 1; i < 8; i++) { float k = float(i) / 7.; vec2 q = vUv + vec2((n - .5) * .030 * k + .010 * k, -k * .085); float a = textureLod(uMap, q, 3.6 + 1.6 * k).a; f = max(f, a * (1. - k * .9)); glow += a; }
      float wisp = smoothstep(.34, .95, f + .30 - n * .55 - v * .25), line = smoothstep(.10, .0, abs(f - .30 - n * .35)) * .55; glow *= 1. / 7.;
      vec3 hot = mix(vec3(.95, .16, .03), vec3(1.25, .72, .22), wisp), cold = mix(vec3(.04, .22, .85), vec3(.42, .86, 1.25), wisp);
      vec3 c = mix(hot, cold, uCold) * (wisp * .75 + line * .5 + glow * glow * .22) * uShow; gl_FragColor = vec4(c, clamp(wisp * .35 * uShow, 0., 1.)); }`,
  // low mist in front of the hooves; it takes its colour from the scene
  mist: `varying vec2 vUv; uniform sampler2D uAmb; uniform vec2 uRes;
    void main() { vec2 p = toPictureF(vUv); if (p.y < 1000.) discard; float t = uPhase / 6.2832; vec3 amb = texture2D(uAmb, gl_FragCoord.xy / uRes).rgb;
      float n = noise(vec2(p.x / 322. - t * 8., p.y / 70.), 8.) * .6 + noise(vec2(p.x / 161. - t * 16., p.y / 38. + 9.), 16.) * .4, a = smoothstep(.34, .82, n) * smoothstep(1080., 1330., p.y) * mix(.50, .22, uDay);
      vec3 c = amb * 1.25 + mix(vec3(.10, .05, .03), vec3(.03, .05, .11), uNight) + poseLight() * .22 * exp(-pow((p.x - 800.) / 620., 2.)); gl_FragColor = vec4(c * a, a); }`,
  // burning wake of the arrow
  wake: `varying vec2 vUv; uniform float uFly;
    void main() { if (uFly < 0.) discard; vec2 p = toPictureF(vUv); float head = 1290. + uFly * 4300., x = p.x - 1290., y = p.y - (365. + x * .068 + pow(max(x, 0.) / 4300., 2.) * 160.);
      float u = (head - p.x) / 1500.; if (u < -.02 || x < -40.) discard; float n = noise(vec2(p.x / 90. + uFly * 26., p.y / 26.), 512.), n2 = noise(vec2(p.x / 34. + uFly * 50., p.y / 12. + 4.), 512.);
      float wide = mix(10., 95., pow(clamp(u, 0., 1.), .6)), spiral = sin(p.x / 62. - uFly * 34.) * wide * .55, d = min(abs(y) / wide, abs(y - spiral) / (wide * .38)), f = 1.15 - d - n * .7 - n2 * .35 - uFly * .55 - clamp(u, 0., 1.) * .25;
      float a = smoothstep(0., .05, f - .5 * (1. - smoothstep(-40., 150., x))) * smoothstep(-.02, .0, u); if (a < .01) discard; vec3 c = f < .16 ? vec3(.06, .22, .66) : f < .34 ? vec3(.14, .52, .95) : f < .55 ? vec3(.52, .86, 1.) : vec3(1.); gl_FragColor = vec4(c * a, a); }`,
  // speed lines and the white frame at the moment of release
  impact: `varying vec2 vUv; uniform float uFlash, uLines; uniform vec2 uFocus;
    void main() { if (uFlash + uLines < .01) discard; vec2 p = toPictureF(vUv), d = p - uFocus; float r = length(d) / 1500., k = atan(d.y, d.x) / 6.2832 + .5, seed = floor(uTime * 18.);
      float a = 0.; for (int i = 0; i < 2; i++) { float m = i == 0 ? 90. : 210., id = floor(k * m), h = hash(vec2(id, seed + float(i) * 31.)), w = abs(fract(k * m) - .5); a = max(a, step(.62, h) * smoothstep(.5 * h, .1, w) * smoothstep(.42 + .4 * h, .95 + .3 * h, r)); }
      a *= uLines; float white = uFlash * uFlash; gl_FragColor = vec4(vec3(1.) * max(a * .8, white), max(a * .8, white)); }`,
  arrow: `varying vec2 vUv; varying float vFly; uniform sampler2D uMap; uniform float uShow;
    void main() { vec4 s = vec4(0.); for (int i = 0; i < 12; i++) { vec4 c = texture2D(uMap, vUv + vFly * float(i) * vec2(.0022, -.0022 * .068 * SIZE.x / SIZE.y)); s += vec4(c.rgb * c.a, c.a); }
      s /= mix(12., 5., vFly); vec3 c = grade(s.rgb / max(s.a, .001)); float a = min(s.a, 1.) * smoothstep(.75, 1., uShow); gl_FragColor = vec4(c * a, a); }`,
};

/* ------------------------------------------------------------------ layers */
const loader = new THREE.TextureLoader();
async function texture(file, isMap = false) {
  const t = await loader.loadAsync(`./assets/${file}`);
  t.colorSpace = THREE.NoColorSpace;            // pictures pass through untouched, blended in display space
  t.generateMipmaps = !isMap;
  t.minFilter = isMap ? THREE.LinearFilter : THREE.LinearMipmapLinearFilter;
  t.anisotropy = isMap ? 1 : Math.min(4, renderer.capabilities.getMaxAnisotropy());
  return t;
}
function layer(name, order, [sx, sy], vertex, fragment, uniforms) {
  const material = new THREE.ShaderMaterial({
    uniforms: { ...shared, ...Object.fromEntries(Object.entries(uniforms).map(([k, value]) => [k, { value }])) },
    vertexShader: COMMON + VERTEX[vertex], fragmentShader: FRAG_COMMON + FRAGMENT[fragment],
    transparent: order > 0, premultipliedAlpha: true, depthTest: false, depthWrite: false,
  });
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(1, 1, sx, sy), material);
  mesh.name = name; mesh.renderOrder = order; mesh.frustumCulled = false;
  world.add(mesh);
  return mesh;
}
/** The relief is costly and never changes, so it is drawn a single time. */
function bakeMoon() {
  const rt = new THREE.WebGLRenderTarget(768, 768, { type: THREE.HalfFloatType, depthBuffer: false, generateMipmaps: true, minFilter: THREE.LinearMipmapLinearFilter });
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), new THREE.ShaderMaterial({ uniforms: shared, depthTest: false,
    vertexShader: 'varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0., 1.); }', fragmentShader: FRAG_COMMON + FRAGMENT.moonBake }));
  const s = new THREE.Scene(), map = shared.uMoonMap; mesh.frustumCulled = false; s.add(mesh); map.value = null;
  renderer.setRenderTarget(rt); renderer.render(s, camera); renderer.setRenderTarget(null); mesh.geometry.dispose(); mesh.material.dispose(); map.value = rt.texture; return rt;
}
function dust() {
  const n = CFG.dust, pos = new Float32Array(n * 3), rnd = new Float32Array(n * 4);
  for (let i = 0; i < n; i++) {
    pos.set([Math.random(), Math.random(), 0], i * 3);
    rnd.set([Math.random(), Math.random(), Math.random(), 1 + Math.floor(Math.random() * 3)], i * 4);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  g.setAttribute('aRnd', new THREE.BufferAttribute(rnd, 4));
  const points = new THREE.Points(g, new THREE.ShaderMaterial({
    uniforms: { ...shared, uGustShift: gustShift }, transparent: true, premultipliedAlpha: true, depthTest: false, depthWrite: false,
    vertexShader: COMMON + /* glsl */`attribute vec4 aRnd; uniform float uPx, uGustShift; varying float vA, vWarm;
      void main() {                            // blown left like the cape; a whole number of crossings per loop
        float near = aRnd.x * aRnd.x, x = fract(position.x - aRnd.w * uPhase / 6.2832 - uGustShift * (.4 + aRnd.z)), ph = aRnd.y * 6.2832;
        vec2 p = vec2(mix(-80., SIZE.x + 80., x), mix(560., SIZE.y + 30., pow(position.y, .7)) + 26. * sin(uPhase * 3. + ph) + 9. * sin(uPhase * 8. + ph * 2.));
        gl_Position = place(p, mix(.06, .22, near)); gl_PointSize = max(1., mix(2.2, 9., near * near) * uPx);
        vA = (1. + uGust) * mix(.5, .16, near) * smoothstep(0., .08, x) * smoothstep(1., .92, x) * (.65 + .35 * sin(uPhase * 5. + ph)); vWarm = aRnd.z;
      }`,
    fragmentShader: FRAG_COMMON + `varying float vA, vWarm; void main() { float a = vA * smoothstep(.5, .08, length(gl_PointCoord - .5)) * (1. - .35 * uNight); vec3 c = grade(mix(vec3(.93, .78, .58), vec3(1., .87, .66), vWarm)); float ember = step(.55, vWarm) * (.35 + .65 * uNight); c = mix(c, vec3(1.25, .52, .14), ember); a *= 1. + ember; gl_FragColor = vec4(c * a, a * mix(.8, .25, ember)); }`,
  }));
  points.name = 'dust'; points.renderOrder = 4; points.frustumCulled = false;
  world.add(points);
}

// sand thrown up around the hooves when the pose changes
const BURST = 420, burst = { value: 9 }, burstPower = { value: 1 }, gustShift = { value: 0 };
function sand() {
  const g = new THREE.BufferGeometry(), a = new Float32Array(BURST * 3), b = new Float32Array(BURST * 4);
  for (let i = 0; i < BURST * 3; i++) a[i] = Math.random();
  for (let i = 0; i < BURST * 4; i++) b[i] = Math.random();
  g.setAttribute('position', new THREE.BufferAttribute(a, 3)); g.setAttribute('aRnd', new THREE.BufferAttribute(b, 4));
  const m = new THREE.Points(g, new THREE.ShaderMaterial({
    uniforms: { ...shared, uBurst: burst, uPower: burstPower }, transparent: true, premultipliedAlpha: true, depthTest: false, depthWrite: false,
    vertexShader: COMMON + /* glsl */`attribute vec4 aRnd; uniform float uPx, uBurst, uPower; varying float vA;
      void main() {
        float life = 1.1 + 1.5 * aRnd.x, t = max(uBurst - aRnd.y * .18, 0.), k = t / life, big = aRnd.z * aRnd.z, ease = 1. - exp(-t * 5.);
        vec2 p = vec2(mix(430., 1230., position.x), 1325. - 40. * position.y * position.y);
        p += vec2((position.z - .62) * 620. * uPower, -(60. + 520. * aRnd.w * aRnd.w * uPower) * (1. - .35 * big)) * ease + vec2(-90. * t, 130. * t * t * (1. - big));
        gl_Position = place(p, .13); gl_PointSize = mix(3., 240., big * big) * uPx * (.55 + .9 * ease);
        vA = step(.0001, t) * step(k, 1.) * (1. - k) * (1. - k) * mix(.95, .30, sqrt(big)) * min(uPower, 1.);
        if (vA <= .0) gl_Position = vec4(2., 2., 2., 1.);
      }`,
    fragmentShader: FRAG_COMMON + `varying float vA; void main() { float d = length(gl_PointCoord - .5) * 2., a = vA * exp(-d * d * 3.2) * smoothstep(1., .7, d); gl_FragColor = vec4(grade(vec3(.80, .62, .43)) * a, a); }`,
  }));
  m.name = 'sand'; m.renderOrder = 6; m.frustumCulled = false; world.add(m);
}

/* ----------------------------------------------------------- compositing
   scenery -> blur (fill light for the rider) -> rider and effects -> bloom -> one grade for the whole frame */
const post = (() => {
  const target = (type = THREE.HalfFloatType) => new THREE.WebGLRenderTarget(4, 4, { type, depthBuffer: false });
  const main = target(), b8 = [target(), target()], b32 = [target(), target()], g4 = [target(), target()], g16 = [target(), target()];
  const cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1), quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2)), stage = new THREE.Scene(); quad.frustumCulled = false; stage.add(quad);
  const make = (fragmentShader, uniforms) => new THREE.ShaderMaterial({ uniforms, fragmentShader, depthTest: false, depthWrite: false, vertexShader: 'varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0., 1.); }' });
  const down = make(`varying vec2 vUv; uniform sampler2D uTex; uniform vec2 uStep; uniform float uCut;
    void main() { vec3 c = vec3(0.); for (int y = 0; y < 4; y++) for (int x = 0; x < 4; x++) { vec3 k = min(texture2D(uTex, vUv + (vec2(float(x), float(y)) - 1.5) * uStep).rgb, 2.); float m = max(k.r, max(k.g, k.b)); c += uCut > 0. ? k * smoothstep(uCut, uCut + .35, m) : k; } gl_FragColor = vec4(c / 16., 1.); }`,
  { uTex: { value: null }, uStep: { value: new THREE.Vector2() }, uCut: { value: 0 } });
  const blur = make(`varying vec2 vUv; uniform sampler2D uTex; uniform vec2 uStep;
    void main() { vec3 c = texture2D(uTex, vUv).rgb * .1964; c += (texture2D(uTex, vUv + uStep * 1.4118).rgb + texture2D(uTex, vUv - uStep * 1.4118).rgb) * .2969; c += (texture2D(uTex, vUv + uStep * 3.2941).rgb + texture2D(uTex, vUv - uStep * 3.2941).rgb) * .0945; c += (texture2D(uTex, vUv + uStep * 5.1765).rgb + texture2D(uTex, vUv - uStep * 5.1765).rgb) * .0104; gl_FragColor = vec4(c, 1.); }`,
  { uTex: { value: null }, uStep: { value: new THREE.Vector2() } });
  const final = make(`varying vec2 vUv; uniform sampler2D uTex, uNear, uWide; uniform vec2 uLight; uniform float uDay, uNight, uTime, uFlash, uAspect;
    float hash(vec2 p) { vec3 q = fract(vec3(p.xyx) * .1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
    void main() {
      vec2 d = vUv - .5, split = d * uFlash * .010; vec3 c = texture2D(uTex, vUv).rgb; if (uFlash > .01) { c.r = texture2D(uTex, vUv + split).r; c.b = texture2D(uTex, vUv - split).b; }
      vec3 rays = vec3(0.); vec2 q = vUv, s = (uLight - vUv) / 14.; float w = 1.; for (int i = 0; i < 12; i++) { q += s; rays += texture2D(uWide, q).rgb * w; w *= .90; }
      c += texture2D(uNear, vUv).rgb * mix(mix(.15, .10, uDay), .20, uNight) + texture2D(uWide, vUv).rgb * mix(mix(.12, .07, uDay), .20, uNight) + rays * mix(mix(.010, .005, uDay), .017, uNight);
      float L = dot(c, vec3(.299, .587, .114)); c = mix(vec3(L), c, 1.14);
      vec3 lo = mix(mix(vec3(.030, -.006, .040), vec3(-.004, .006, .030), uDay), vec3(-.002, .006, .020), uNight), hi = mix(mix(vec3(.05, .012, -.05), vec3(.015, .008, -.01), uDay), vec3(-.012, .010, .020), uNight);
      c += lo * (1. - smoothstep(0., .45, L)) + hi * smoothstep(.45, 1., L);                                  // same shadow and highlight tint on every layer
      c = mix(c, .78 + .24 * (1. - exp(-(c - .78) / .24)), step(.78, c));
      vec2 v = d * vec2(1., .92); c *= 1. - mix(.72, .24, uDay) * smoothstep(.10, .62, dot(v, v) * 1.35);
      gl_FragColor = vec4(c + (hash(gl_FragCoord.xy + floor(uTime * 24.) * 7.) - .5) * .022, 1.); }`,
  { uTex: { value: main.texture }, uNear: { value: g4[0].texture }, uWide: { value: g16[0].texture }, uLight: { value: new THREE.Vector2(.5, .5) }, uDay: shared.uDay, uNight: shared.uNight, uTime: shared.uTime, uFlash: shared.uFlash, uAspect: { value: 1 } });
  const pass = (material, from, to, sx, sy) => { quad.material = material; if (material !== final) { material.uniforms.uTex.value = from.texture; material.uniforms.uStep.value.set(sx, sy); } renderer.setRenderTarget(to); renderer.render(stage, cam); };
  const reduce = (from, pair, cut = 0) => { down.uniforms.uCut.value = cut; const k = from.width / pair[0].width / 4; pass(down, from, pair[0], k / from.width, k / from.height); };
  const soften = (pair, times = 1) => { for (let i = 0; i < times; i++) { pass(blur, pair[0], pair[1], 1 / pair[0].width, 0); pass(blur, pair[1], pair[0], 0, 1 / pair[0].height); } };
  shared.uBack.value = b8[0].texture; shared.uAmb.value = b32[0].texture;
  return {
    size(w, h) { main.setSize(w, h); for (const [p, k] of [[b8, 8], [b32, 32], [g4, 4], [g16, 16]]) for (const t of p) t.setSize(Math.ceil(w / k), Math.ceil(h / k)); shared.uRes.value.set(w, h); },
    render() {
      const sc = world.scale.x, m = shared.uMoon.value, n = shared.uNight.value, x = n > .5 ? m.x : 2480, y = n > .5 ? m.y : 470;
      final.uniforms.uLight.value.set(((x - W / 2) * sc + world.position.x) / innerWidth + .5, .5 - (y - H / 2) * sc / innerHeight);
      camera.layers.set(1); renderer.autoClear = true; renderer.setRenderTarget(main); renderer.render(scene, camera);
      reduce(main, b8); soften(b8); reduce(b8[0], b32); soften(b32, 2);
      camera.layers.set(0); renderer.autoClear = false; renderer.setRenderTarget(main); renderer.render(scene, camera); renderer.autoClear = true;
      reduce(main, g4, .60 + .28 * shared.uDay.value); reduce(g4[0], g16); soften(g4); soften(g16, 2); pass(final, null, null);
    },
    dispose() { for (const t of [main, ...b8, ...b32, ...g4, ...g16]) t.dispose(); for (const m of [down, blur, final]) m.dispose(); quad.geometry.dispose(); },
  };
})();

/* ------------------------------------------------------------------- poses */
const poses = {}, act = { now: 'idle', t: 0, next: 'raise', fired: false, shake: 0, gust: 0 };
/** Small alpha map so that clicks can tell the rider from the landscape. */
function hitMap(image) {
  const c = document.createElement('canvas'); c.width = 184; c.height = 104;
  const x = c.getContext('2d', { willReadFrequently: true }); x.drawImage(image, 0, 0, 184, 104);
  const a = x.getImageData(0, 0, 184, 104).data, m = new Uint8Array(184 * 104);
  for (let i = 0; i < m.length; i++) m[i] = a[i * 4 + 3] > 60 ? 1 : 0;
  return m;
}
function onRider(clientX, clientY) {
  const s = world.scale.x, u = (clientX - innerWidth / 2 - world.position.x) / s / W + .5, v = (clientY - innerHeight / 2) / s / H + .5;
  const map = poses[act.now]?.hit; if (!map) return false;
  const i = Math.round(u * 184), j = Math.round(v * 104);
  for (let a = -2; a <= 2; a++) for (let b = -2; b <= 2; b++) if (i + a >= 0 && i + a < 184 && j + b >= 0 && j + b < 104 && map[(j + b) * 184 + i + a]) return true;
  return false;
}
function setPose(name) {
  if (!poses[name] || act.now === name) return;
  act.now = name; act.t = 0; act.fired = false; act.shake = 1; burst.value = 0; burstPower.value = name === 'idle' ? .75 : 1.15;
  if (name !== 'idle') { poses[name].kick = 1; poses[name].time = 0; act.next = name === 'raise' ? 'aim' : 'raise'; act.flash = .85; story.pin(name); }
}
function fire() { if (!act.fired) { act.fired = true; act.t = 0; act.shake = 1.3; act.flash = 1; } }
function click(x, y) {
  if (poses.aim && onRider(x, y)) {
    if (act.now === 'aim') { if (act.t > .8) fire(); } else setPose(act.now === 'idle' ? act.next : 'aim');
  } else act.gust = 1;
}
function updatePoses(dt) {
  act.t += dt; burst.value = Math.min(9, burst.value + dt); shared.uTime.value = (shared.uTime.value + dt) % 3600;
  act.shake *= Math.exp(-3.5 * dt); act.gust = Math.max(0, act.gust - dt / 2.6);
  const g = Math.sin(Math.PI * Math.sqrt(act.gust)); shared.uGust.value = act.gust > 0 ? g * g : 0; gustShift.value = (gustShift.value + shared.uGust.value * dt * .35) % 50;
  if (act.now === 'raise' && act.t > CFG.raiseSeconds) setPose('idle');
  if (act.now === 'aim') { if (!act.fired && act.t > CFG.aimSeconds) fire(); else if (act.fired && act.t > 1.1) setPose('idle'); }
  const swap = act.now === 'idle' ? .45 : .2;                        // a quick cut under the flash; calmer on the way back
  for (const [name, p] of Object.entries(poses)) {
    p.show = THREE.MathUtils.clamp(p.show + (act.now === name ? dt : -dt) / swap, 0, 1); p.mesh.visible = p.show > 0; p.mesh.material.uniforms.uShow.value = p.show;
    if (p.kick !== undefined) { p.kick *= Math.exp(-3.6 * dt); p.mesh.material.uniforms.uKick.value = p.kick; }
  }
  act.flash = Math.max(0, (act.flash || 0) - dt * 5.5); shared.uFlash.value = act.flash; shared.uFly.value = act.now === 'aim' && act.fired ? act.t : -1;
  if (fx) {
    const { raise, aim } = poses, on = (m, k, extra) => { m.visible = k > .001; const u = m.material.uniforms; u.uShow.value = k; for (const n in extra) u[n].value = extra[n]; };
    const rt = act.now === 'raise' ? act.t : 9, at = act.now === 'aim' ? act.t + (act.fired ? 9 : 0) : 9;
    on(fx.auraHot, raise.show ** 2); on(fx.auraCold, aim.show ** 2 * .95);
    const ease = (t) => 1 - Math.exp(-t * 3.4);
    on(fx.fire, raise.show, { uSweep: rt < 9 ? ease(rt) : 1, uSpin: .12 * Math.sin(shared.uTime.value * .7) - .5 * Math.exp(-rt * 2) });
    on(fx.water, aim.show, { uSweep: act.fired ? 1 + Math.min(1, act.t * 1.6) : ease(Math.min(at, 9)), uSpin: -.10 * Math.sin(shared.uTime.value * .8) + .5 * Math.exp(-at * 2) });
    fx.wake.visible = shared.uFly.value >= 0; const lines = Math.max(act.now !== 'idle' ? Math.exp(-act.t * 2.2) : 0, act.now === 'aim' ? .35 : 0);
    fx.impact.visible = act.flash + lines > .01; fx.impact.material.uniforms.uLines.value = lines; fx.impact.material.uniforms.uFocus.value.set(act.now === 'aim' ? 1000 : 760, act.now === 'aim' ? 420 : 560);
  }
  if (poses.aim) {
    const a = poses.aim.arrow; a.material.uniforms.uShow.value = poses.aim.show; if (act.now === 'aim') a.material.uniforms.uFly.value = act.fired ? act.t : 0;
    a.visible = poses.aim.show > 0 && a.material.uniforms.uFly.value < .6; shared.uShadow.value.set(poses.raise.show, poses.aim.show); shared.uShows.value.set(poses.idle.show, poses.raise.show, poses.aim.show);
  }
}
let fx = null;
async function loadPoses(idle) {
  const names = ['pose_raise', 'mask_raise', 'pose_aim', 'mask_aim', 'arrow', 'fx_fire', 'fx_water'];
  const [raise, mRaise, aim, mAim, arrow, fireMap, waterMap] = await Promise.all(names.map((n) => texture(`${n}.png`, n.startsWith('mask'))));
  if (life.signal.aborted) { [raise, mRaise, aim, mAim, arrow, fireMap, waterMap].forEach((t) => t.dispose()); return; }
  const make = (name, map, mask, aimed, x, y) => {
    const mesh = layer(name, 3, [160, 90], 'pose', 'hero', { uMap: map, uMask: mask, uPivot: new THREE.Vector2(x, y), uAim: aimed, uKick: 0, uShow: 0 });
    mesh.visible = false; renderer.initTexture(map); renderer.initTexture(mask);      // upload now, no stutter on the first click
    return { mesh, show: 0, kick: 0, hit: hitMap(map.image) };
  };
  shared.uRaise.value = raise; shared.uAimed.value = aim;
  poses.raise = make('raise', raise, mRaise, 0, 650, 1315);
  const a = make('aim', aim, mAim, 1, 790, 1320);
  a.arrow = layer('arrow', 4, [1, 1], 'arrow', 'arrow', { uMap: arrow, uFly: 0, uShow: 0 }); a.arrow.visible = false; renderer.initTexture(arrow);
  const slash = (name, map, rect) => layer(name, 2.6, [1, 1], 'flat', 'slash', { uMap: map, uShow: 0, uSweep: 0, uSpin: 0, uRect: new THREE.Vector4(...rect) });
  const aura = (name, map, cold) => layer(name, 2.8, [1, 1], 'flat', 'aura', { uMap: map, uShow: 0, uCold: cold });
  fx = { fire: slash('fire', fireMap, [720, 700, 1560, 1400]), water: slash('water', waterMap, [800, 700, 1640, 1400]), auraHot: aura('auraHot', raise, 0), auraCold: aura('auraCold', aim, 1),
    wake: layer('wake', 5, [1, 1], 'flat', 'wake', {}), impact: layer('impact', 8, [1, 1], 'screen', 'impact', { uLines: 0, uFocus: new THREE.Vector2(900, 500) }) };
  for (const m of Object.values(fx)) m.visible = false; renderer.initTexture(fireMap); renderer.initTexture(waterMap);
  poses.aim = a; poses.idle.hit = hitMap(idle.image); renderer.compile(scene, camera);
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
  const el = document.getElementById('fact'); let i = -1, left = 0, swap = 0, wanted = 0;
  const show = (n, hold) => { wanted = n; left = hold; swap = .6; el.classList.add('off'); };
  return {
    pin: (pose) => show(pose === 'aim' ? 2 : 4, 12),
    update(dt) {
      left -= dt; if (left <= 0) show((i + 1) % facts.length, 12);
      if (swap > 0 && (swap -= dt) <= 0) { i = wanted; const b = document.createElement('b'); b.textContent = facts[i][0]; el.replaceChildren(b, facts[i][1].replace(/-/g, '\u2060-\u2060')); el.classList.remove('off'); }
    },
  };
})();
const sky = { hour: Q.has('time') ? Number(Q.get('time')) || 0 : null, preview: -1, wait: 0, target: null, first: true };
const clockTime = document.querySelector('#clock strong'), clockDate = document.querySelector('#clock span');
const gregorian = new Intl.DateTimeFormat('id-ID', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
function updateSky(dt) {
  sky.wait -= dt;
  if (sky.wait <= 0) {
    sky.wait = 1; const now = new Date(); if (sky.hour !== null) now.setHours(Math.floor(sky.hour), Math.round(sky.hour % 1 * 60), 0);
    const h = now.getHours() + now.getMinutes() / 60, date = hijri(now, CFG.sunset, CFG.hijriOffset), l = light(h, CFG.sunrise, CFG.sunset), day = Number(Q.get('hijri')) || date.day, a = moonAngle(day), k = l.moonPath;
    sky.target = { ...l, full: (1 - Math.cos(a)) / 2 }; shared.uMoon.value.set(1400 - 90 * k, 330 + 30 * (2 * k - 1) ** 2, a, a < Math.PI ? .45 : -.45);
    const t = `${String(now.getHours()).padStart(2, '0')}.${String(now.getMinutes()).padStart(2, '0')}`; if (clockTime.textContent !== t) clockTime.textContent = t;
    const d = `${date.text} · ${gregorian.format(now)}`; if (clockDate.textContent !== d) clockDate.textContent = d;
  }
  const e = sky.first ? 1 : 1 - Math.exp(-1.4 * dt); sky.first = false;
  for (const [u, v] of [['uDay', sky.target.day], ['uNight', sky.target.night], ['uFull', sky.target.full]]) shared[u].value += (v - shared[u].value) * e;
}

/* ------------------------------------------------------------------ sizing */
let sized = '';
function resize() {
  const w = Math.max(1, window.innerWidth), h = Math.max(1, window.innerHeight), dpr = Math.min(window.devicePixelRatio || 1, CFG.maxPixelRatio);
  if (sized === (sized = `${w}x${h}@${dpr}`)) return;
  renderer.setPixelRatio(dpr); renderer.setSize(w, h, false); post.size(Math.floor(w * dpr), Math.floor(h * dpr));
  camera.left = -w / 2; camera.right = w / 2; camera.top = h / 2; camera.bottom = -h / 2; camera.updateProjectionMatrix();
  const s = Math.max(w / W, h / H) * CFG.zoom, slack = Math.max(0, (W * s / CFG.zoom - w) / 2);   // cover, keeping the rider in view
  world.scale.set(s, s, 1); world.position.x = THREE.MathUtils.clamp((.5 - CFG.focusX) * W * s, -slack, slack);
  shared.uPx.value = s * dpr;
}

/* -------------------------------------------------------------------- loop */
const target = new THREE.Vector2(), pointer = new THREE.Vector2();
let raf = 0, last = 0, clock = 0, moon = null;
function draw(time, px = pointer.x, py = pointer.y) {
  const a = time / CFG.loop % 1 * Math.PI * 2;
  shared.uPhase.value = a;
  const q = act.shake * .012, w = shared.uTime.value * 34;
  shared.uCam.value.set(px * CFG.camX + CFG.driftX * Math.sin(a) + q * Math.sin(w), py * CFG.camY + CFG.driftY * Math.sin(a * 2) + q * Math.cos(w * 1.3));
  post.render();
}
function frame(now) {
  raf = requestAnimationFrame(frame);
  const dt = (now - last) / 1000;
  if (dt < 1 / CFG.fps - .002) return;
  last = now;
  const step = Math.min(dt, .1);                // no jump after a stall
  clock = (clock + step) % CFG.loop;
  pointer.lerp(target, 1 - Math.exp(-CFG.damping * step));
  updatePoses(step); updateSky(step); story.update(step);
  draw(clock);
}
const start = () => { if (!raf && !document.hidden && !life.signal.aborted) { last = performance.now(); raf = requestAnimationFrame(frame); } };
const stop = () => { cancelAnimationFrame(raf); raf = 0; };

function dispose() {
  stop(); life.abort();
  world.traverse((o) => {
    o.geometry?.dispose();
    if (o.material) { for (const u of Object.values(o.material.uniforms)) if (u.value?.isTexture) u.value.dispose(); o.material.dispose(); }
  });
  moon?.dispose(); post.dispose(); renderer.dispose();
}

function record() {
  const type = ['video/webm;codecs=vp9', 'video/webm'].find((t) => MediaRecorder.isTypeSupported(t));
  const rec = new MediaRecorder(canvas.captureStream(CFG.fps), { mimeType: type, videoBitsPerSecond: 40e6 }), parts = [];
  rec.ondataavailable = (e) => parts.push(e.data);
  rec.onstop = () => {
    const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob(parts, { type })); a.download = 'loop.webm'; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 10000);
  };
  rec.start(); setTimeout(() => rec.stop(), CFG.loop * 1000);
}

/* -------------------------------------------------------------------- boot */
try {
  if (Q.get('text') === '0' || Q.get('record') === '1') document.body.classList.add('clean');
  const [skyMap, far, hero, fg, depthHero, depthFg, mask, lights] = await Promise.all([
    texture('sky.png'), texture('far_kufa.png'), texture('hero_rider.png'), texture('fg_rocks.png'),
    texture('depth_hero.png', true), texture('depth_fg.png', true), texture('mask_cape.png', true), texture('city_lights.png', true)]);
  shared.uIdle.value = shared.uRaise.value = shared.uAimed.value = hero;
  layer('sky', 0, [1, 1], 'sky', 'sky', { uMap: skyMap }).layers.set(1);
  layer('far', 1, [1, 40], 'far', 'far', { uMap: far, uLights: lights }).layers.set(1);
  layer('fg', 2, [96, 54], 'fg', 'fg', { uMap: fg, uDepth: depthFg }).layers.set(1); layer('mist', 3.6, [1, 1], 'flat', 'mist', {});
  poses.idle = { show: 1, mesh: layer('hero', 3, [192, 108], 'hero', 'hero', { uMap: hero, uDepth: depthHero, uMask: mask, uShow: 1 }) };
  dust(); sand(); moon = bakeMoon();

  resize();
  on(window, 'resize', resize, { passive: true });
  if (CFG.mouse) {
    on(window, 'pointermove', (e) => target.set(e.clientX / window.innerWidth * 2 - 1, 1 - e.clientY / window.innerHeight * 2), { passive: true });
    on(document.documentElement, 'pointerleave', () => target.set(0, 0));
  }
  if (Q.get('record') !== '1') {
    on(canvas, 'click', (e) => click(e.clientX, e.clientY));
    on(canvas, 'pointermove', (e) => { canvas.style.cursor = poses.aim && onRider(e.clientX, e.clientY) ? 'pointer' : ''; }, { passive: true });
    on(document.querySelector('#story header'), 'click', () => document.getElementById('story').classList.toggle('open'));
    on(window, 'keydown', (e) => {
      if (e.key.toLowerCase() !== 't' || e.ctrlKey || e.metaKey || e.altKey) return;
      const hours = [sky.preview < 0 && sky.target.night > .5 ? 12 : 20.5, 5.7, 12, 17.7, null]; sky.preview = (sky.preview + 1) % hours.length; sky.hour = hours[sky.preview]; sky.wait = 0;
    });
  }
  on(document, 'visibilitychange', () => (document.hidden ? stop() : start()));
  on(canvas, 'webglcontextlost', (e) => { e.preventDefault(); stop(); });
  on(canvas, 'webglcontextrestored', () => { moon?.dispose(); moon = bakeMoon(); start(); });
  on(window, 'pagehide', (e) => { if (!e.persisted) dispose(); });

  updatePoses(0); updateSky(0); story.update(0);
  draw(0); canvas.classList.add('ready'); start();
  if (Q.get('record') !== '1') loadPoses(hero).catch((err) => console.warn('Pose tambahan gagal dimuat', err));
  if (Q.get('record') === '1') record();
  window.parallax = { draw, start, stop, dispose, renderer, CFG, act, poses, sky, shared, click, onRider,
    step: (dt) => { updatePoses(dt); updateSky(dt); story.update(dt); } };    // console / frame-export handle
} catch (err) {
  console.error(err);
  msg.textContent = `Gagal memuat wallpaper: ${err?.message || 'aset tidak ditemukan'}`;
}
