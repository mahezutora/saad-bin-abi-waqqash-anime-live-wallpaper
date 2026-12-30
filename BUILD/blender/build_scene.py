"""
build_scene.py - reproducible builder for the "desert archer" live-wallpaper base scene.

Run:
  blender --background --factory-startup --python-exit-code 1 --python build_scene.py
Options after "--":  --quick  (half-size previews)

Every run starts from an empty scene with a fixed seed, so it is idempotent.
World axes (Blender, metres): +X = image right, +Y = away from the camera, +Z = up.
Layout numbers come from the anchor reference (Gemini_Generated_Image.jpeg, 16:9).
"""
import bpy, json, math, os, random, sys
import numpy as np
from mathutils import Vector, noise
from mathutils.bvhtree import BVHTree

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.dirname(HERE)
REF = os.path.join(os.path.dirname(BUILD), "REFFERENSI")
EXP = os.path.join(BUILD, "exports")
TEX = os.path.join(EXP, "textures")
PREV = os.path.join(BUILD, "previews")
for d in (EXP, TEX, PREV):
    os.makedirs(d, exist_ok=True)
QUICK = "--quick" in sys.argv
ANCHOR = "Gemini_Generated_Image.jpeg"
FACE_REF = "Gemini_Generated_Image (9).jpeg"

SEED = 7
random.seed(SEED)
rng = np.random.default_rng(SEED)
FPS, LOOP = 30, 240                      # 8 s seamless loop
VALLEY_Z = -16.0
CAM = Vector((0.93, -8.0, 1.36))
HORSE_YAW = math.radians(-22)            # turned slightly towards the camera

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = 'METRIC'
scene.unit_settings.scale_length = 1.0
scene.render.fps = FPS
scene.frame_start, scene.frame_end = 0, LOOP

COLL = {}
for c in ("REF_EMPTIES", "HERO_SUBJECT", "ENV_FOREGROUND", "ENV_MIDGROUND",
          "ENV_BACKGROUND", "LIGHTING_CAM"):
    COLL[c] = bpy.data.collections.new(c)
    scene.collection.children.link(COLL[c])


# ------------------------------------------------------------------ math utils
def V(*a): return np.array(a, float)
def unit(v): return v / (np.linalg.norm(v) + 1e-12)
def sstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)
def cr(pts, n):
    """Catmull-Rom resample of an (N, k) array to n rows."""
    p = np.asarray(pts, float)
    q = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    out = []
    for t in np.linspace(0, len(p) - 1, n):
        i = min(int(t), len(p) - 2); f = t - i
        a, b, c, d = q[i:i + 4]
        out.append(.5 * (2*b + (c-a)*f + (2*a-5*b+4*c-d)*f*f + (3*b-a-3*c+d)*f**3))
    return np.array(out)
def yaw(p, a, o=(0, 0)):
    p = np.asarray(p, float); c, s = math.cos(a), math.sin(a); q = p.copy()
    x, y = p[..., 0] - o[0], p[..., 1] - o[1]
    q[..., 0], q[..., 1] = c*x - s*y + o[0], s*x + c*y + o[1]
    return q
def H(p): return yaw(p, HORSE_YAW)       # horse-local -> world


# -------------------------------------------------------------------- textures
def fbm(n, p=1.6, seed=0, lo=1, sx=1, sy=1):
    """Tileable spectral noise, normalised to 0..1."""
    r = np.random.default_rng(1000 + seed)
    f = np.fft.fft2(r.normal(size=(n, n)))
    k = np.sqrt((np.fft.fftfreq(n)[:, None]*n*sy)**2 + (np.fft.fftfreq(n)[None]*n*sx)**2)
    k[0, 0] = 1
    a = np.where(k < lo, 0, k**-p); a[0, 0] = 0
    x = np.real(np.fft.ifft2(f * a))
    return np.clip((x - x.mean()) / (x.std() * 5) + .5, 0, 1)
def rgb(h, *stops):
    xs = np.linspace(0, 1, len(stops)); s = np.array(stops, float)
    return np.stack([np.interp(h, xs, s[:, i]) for i in range(3)], -1)
def save_img(name, a, ext="jpg"):
    """a: HxWx3|4, sRGB 0..1, row 0 = bottom. Saved to exports/textures and reloaded."""
    h, w = a.shape[:2]
    assert max(w, h) <= 2048 and w & (w-1) == 0 and h & (h-1) == 0
    alpha = a.shape[2] == 4
    im = bpy.data.images.new("tmp", w, h, alpha=alpha)
    px = np.ones((h, w, 4), np.float32); px[..., :a.shape[2]] = np.clip(a, 0, 1)
    im.pixels.foreach_set(px.ravel())
    path = os.path.join(TEX, f"{name}.{ext}")
    im.filepath_raw = path
    im.file_format = 'JPEG' if ext == "jpg" else 'PNG'
    im.save(quality=90) if ext == "jpg" else im.save()
    bpy.data.images.remove(im)
    im = bpy.data.images.load(path); im.name = name
    return im
def nmap(name, h, s):
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * s
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * s
    n = np.stack([-dx, -dy, np.ones_like(h)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    im = save_img(name, n*.5 + .5); im.colorspace_settings.name = 'Non-Color'
    return im
def load_ref(fn):
    im = bpy.data.images.load(os.path.join(REF, fn)); w, h = im.size
    a = np.empty(w*h*4, np.float32); im.pixels.foreach_get(a)
    bpy.data.images.remove(im)
    return a.reshape(h, w, 4)[::-1, :, :3].copy()       # row 0 = top
def resize(a, w, h):
    H0, W0 = a.shape[:2]
    y = np.clip((np.arange(h) + .5)*H0/h - .5, 0, H0-1); x = np.clip((np.arange(w) + .5)*W0/w - .5, 0, W0-1)
    y0, x0 = y.astype(int), x.astype(int); y1, x1 = np.minimum(y0+1, H0-1), np.minimum(x0+1, W0-1)
    fy, fx = (y-y0)[:, None, None], (x-x0)[None, :, None]
    return (a[y0][:, x0]*(1-fx) + a[y0][:, x1]*fx)*(1-fy) + (a[y1][:, x0]*(1-fx) + a[y1][:, x1]*fx)*fy
def blur(a, s):
    r = int(s*3); k = np.exp(-.5*(np.arange(-r, r+1)/s)**2); k /= k.sum()
    for ax in (0, 1):
        pad = [(0, 0)]*a.ndim; pad[ax] = (r, r)
        a = np.apply_along_axis(lambda v: np.convolve(v, k, 'valid'), ax, np.pad(a, pad, mode='edge'))
    return a

T = {}
N = 1024
# ground
g1, g2, g3 = fbm(N, 1.5, 1), fbm(N, .8, 2, 12), fbm(N, 1.2, 3, 30)
h = .55*g1 + .30*g2 + .25*sstep(.60, .8, g3)
T['ground'] = save_img("T_ground_base", rgb(np.clip(h*1.25-.2, 0, 1), (.42, .31, .22), (.66, .51, .37), (.84, .70, .54)))
T['ground_n'] = nmap("T_ground_normal", h, 5)
# rock
r1, r2 = fbm(N, 1.7, 4), fbm(N, 1.3, 5, 3, 1, 3)
h = .5*r1 + .5*r2; crack = 1 - sstep(0, .02, np.abs(fbm(N, 1.9, 6, 3) - .5))
h = h - .15*crack
T['rock'] = save_img("T_rock_base", rgb(np.clip(h*1.5-.2, 0, 1), (.33, .25, .19), (.62, .49, .37), (.80, .68, .54)))
T['rock_n'] = nmap("T_rock_normal", h, 12)
# adobe
a1, a2 = fbm(N, 1.6, 7), fbm(N, .9, 8, 16)
rows = np.abs(np.sin(np.linspace(0, math.pi*16, N, endpoint=False)))[:, None]**.25
h = .6*a1 + .35*a2 + .10*rows
T['adobe'] = save_img("T_adobe_base", rgb(np.clip(h*1.3-.2, 0, 1), (.46, .32, .21), (.70, .52, .36), (.86, .69, .50)))
T['adobe_n'] = nmap("T_adobe_normal", h, 6)
# cloth (light grey, tinted per material)
gx = np.arange(N) * 2*math.pi*128/N
weave = .5 + .25*np.sin(gx)[None]*np.sign(np.sin(gx/2))[:, None] + .25*np.sin(gx)[:, None]*np.sign(np.cos(gx/2))[None]
c1 = fbm(N, 1.5, 9); c2 = fbm(N, 1.8, 10, 2)
T['cloth'] = save_img("T_cloth_base", np.repeat((.50 + .25*weave*c2 + .16*(c1-.1))[..., None], 3, -1))
T['cloth_n'] = nmap("T_cloth_normal", .05*weave + 1.0*c2, 7)
# leather
l1, l2 = fbm(N, 1.4, 11), fbm(N, .7, 12, 25)
T['leather'] = save_img("T_leather_base", np.repeat((.35 + .6*l1 + .18*(l2-.5))[..., None], 3, -1))
T['leather_n'] = nmap("T_leather_normal", .7*l2 + .5*l1, 3)
# mail: interlocked rows of rings
M = 512; yy, xx = np.mgrid[0:M, 0:M]; h = np.zeros((M, M)); cell = 32
for k in range(2):
    cx = (xx + k*cell/2) % cell - cell/2; cy = (yy + k*cell/2) % cell - cell/2
    d = np.abs(np.hypot(cx, cy) - cell*.40)
    h = np.maximum(h, np.sqrt(np.clip(1 - (d/3.6)**2, 0, 1)) * (.78 + .22*np.sin(np.arctan2(cy, cx) + k*math.pi)))
T['mail'] = save_img("T_mail_base", rgb(h, (.05, .045, .04), (.36, .34, .31), (.66, .63, .58)))
T['mail_n'] = nmap("T_mail_normal", h, 1.6)
# horse coat and hair
q = fbm(512, 1.7, 13); q2 = fbm(512, .9, 14, 8, 3, .5)
T['coat'] = save_img("T_horse_coat_base", rgb(.7*q + .3*q2, (.075, .058, .05), (.15, .115, .10), (.25, .185, .15)))
T['hair'] = save_img("T_hair_base", rgb(fbm(512, 1.0, 15, 4, 1, .06), (.02, .018, .018), (.075, .065, .06), (.19, .16, .145)))
# wood
w = fbm(512, 1.2, 16, 2, 1, .08)
T['wood'] = save_img("T_wood_base", rgb(w, (.20, .11, .06), (.42, .26, .15), (.62, .43, .27)))
# saddle blanket: border + lozenges
yy, xx = np.mgrid[0:512, 0:512] / 512.; e = np.minimum(np.minimum(xx, 1-xx), np.minimum(yy, 1-yy))
loz = (np.abs((xx*14) % 1 - .5) + np.abs((yy*14) % 1 - .5))
col = np.ones((512, 512, 3)) * V(.27, .15, .11)
band = (e > .035) & (e < .16)
col[band] = V(.40, .27, .18); col[band & (loz < .34)] = V(.66, .50, .33); col[band & (loz < .17)] = V(.30, .12, .09)
for lo_, hi_ in ((.03, .042), (.155, .168)): col[(e > lo_) & (e < hi_)] = V(.70, .56, .38)
T['blanket'] = save_img("T_blanket_base", col * (.75 + .5*fbm(512, 1.0, 17, 6))[..., None])
# palm frond (alpha)
yy, xx = np.mgrid[0:512, 0:256]; u = np.abs(xx/255 - .5)*2; v = yy/511.
s_ = (v*26 - u*3.2) % 1
leaf = (np.abs(s_ - .5) < .36*(1 - .75*u)) & (u < np.sin(math.pi*np.clip(v*.93 + .07, 0, 1))**.5)
al = np.where(leaf | (u < .045), 1., 0.)
fr = rgb(np.clip(.3 + .5*u + .3*(fbm(512, 1, 18)[:, :256]-.5), 0, 1), (.17, .20, .08), (.35, .38, .16), (.55, .54, .27))
T['frond'] = save_img("T_palm_frond", np.dstack([fr, al]), "png")
# haze (alpha)
hz = fbm(1024, 1.7, 19, 1, .6, 1.4)[:512]; v = np.linspace(0, 1, 512)[:, None]
xe = np.linspace(0, 1, 1024)[None]; edge = sstep(0, .12, xe)*sstep(0, .12, 1-xe)
al = np.clip(sstep(.28, .72, hz)*1.1, 0, 1) * sstep(0, .10, v) * (1-v)**1.6 * edge
T['haze'] = save_img("T_haze", np.dstack([np.ones((512, 1024, 3))*V(.92, .77, .58), al]), "png")

# sky from the anchor reference; the hero is removed and the hole filled
print("[build] sky + face from references")
ref = load_ref(ANCHOR)
S = ref.shape[1] / 2576.                                     # notes are in 2576-px units
sky = resize(ref[:int(700*S)], 1024, 256)
mask = np.zeros((256, 1024), bool)
sx_, sy_ = 1024/2576., 256/700.
for x0, y0, x1, y1 in ((800, 130, 975, 700), (610, 240, 1190, 700), (420, 390, 1190, 700), (1150, 320, 1440, 700),
                       (0, 612, 520, 700)):
    mask[int(y0*sy_):int(y1*sy_)+1, int(x0*sx_):int(x1*sx_)+1] = True
mask[int(668*sy_):] = True                                   # hills strip, replaced by haze
low = np.where(mask[..., None], 0, sky); wt = (~mask).astype(float)[..., None]
acc, aw = np.zeros_like(low), np.zeros_like(wt)
for s in (6, 16, 40, 90):                                    # normalised multi-scale fill
    b, bw = blur(low, s), blur(wt, s); k = (1-np.clip(aw, 0, 1))
    good = np.clip(bw*4, 0, 1)*k; acc += good*b/(bw+1e-6); aw += good
fill = acc / (aw + 1e-6)
src = sky[:, ::-1]; detail = src - blur(src, 14)             # cloud detail borrowed from the clear side
detail[mask[:, ::-1]] = 0
sm = sstep(0, .5, blur(mask.astype(float), 15))[..., None]     # grows past the mask, soft outside
det2 = np.roll(sky, -400, 1); det2 = det2 - blur(det2, 14)     # second source for the gap in the middle
bad = blur(np.where(mask[:, ::-1], 1., 0.), 8)[..., None]; bad = np.clip(bad*2, 0, 1)
detail = (detail*(1-bad) + det2*bad) * (1-sstep(.70, .84, np.linspace(0, 1, 256)))[:, None, None]   # hills and city must not leak in
low_mix = sky*(1-sm) + blur(fill, 9)*sm + detail*sm*.85
full = resize(ref[:int(700*S)], 2048, 512); up = resize(sm, 2048, 512)
sky2 = full*(1-up) + resize(low_mix, 2048, 512)*up
T['sky'] = save_img("T_sky", sky2[::-1])

# face crop from the frontal portrait
fr = load_ref(FACE_REF); k = fr.shape[1] / 1659.
FU, FV0, FV1, PPM = .075, -.135, .055, 6300.                 # half width, v range (m), portrait px per m
crop = fr[int((800-FV1*PPM)*k):int((800-FV0*PPM)*k), int((831-FU*PPM)*k):int((831+FU*PPM)*k)]
T['face'] = save_img("T_face_base", resize(crop, 1024, 1024)[::-1])


# ------------------------------------------------------------------- materials
def mat(name, base=None, tint=(1, 1, 1), rough=.8, metal=0., normal=None, nstr=1., emit=None, estr=1.,
        alpha=None, double=False, ext='REPEAT'):
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree; b = nt.nodes.get("Principled BSDF")
    b.inputs["Roughness"].default_value = rough; b.inputs["Metallic"].default_value = metal
    m.use_backface_culling = not double
    def tex(im):
        t = nt.nodes.new("ShaderNodeTexImage"); t.image = im; t.extension = ext; return t
    if base:
        t = tex(base)
        if tuple(tint) != (1, 1, 1):
            mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = 'RGBA'; mx.blend_type = 'MULTIPLY'
            mx.inputs[0].default_value = 1
            nt.links.new(t.outputs[0], mx.inputs[6]); mx.inputs[7].default_value = (*tint, 1)
            nt.links.new(mx.outputs[2], b.inputs["Base Color"])
        else:
            nt.links.new(t.outputs[0], b.inputs["Base Color"])
        if alpha == 'CLIP':
            th = nt.nodes.new("ShaderNodeMath"); th.operation = 'GREATER_THAN'; th.inputs[1].default_value = .2   # low cutoff keeps distant fronds alive in mipmaps
            nt.links.new(t.outputs[1], th.inputs[0]); nt.links.new(th.outputs[0], b.inputs["Alpha"])
    else:
        b.inputs["Base Color"].default_value = (*tint, 1)
    if normal:
        t = tex(normal); nm = nt.nodes.new("ShaderNodeNormalMap"); nm.inputs[0].default_value = nstr
        nt.links.new(t.outputs[0], nm.inputs[1]); nt.links.new(nm.outputs[0], b.inputs["Normal"])
    if emit:
        t = tex(emit); nt.links.new(t.outputs[0], b.inputs["Emission Color"])
        b.inputs["Emission Strength"].default_value = estr
        b.inputs["Base Color"].default_value = (0, 0, 0, 1); b.inputs["Specular IOR Level"].default_value = 0
        if alpha == 'BLEND':
            nt.links.new(t.outputs[1], b.inputs["Alpha"]); m.surface_render_method = 'BLENDED'
    return m

MT = dict(
    ground=mat("M_ground", T['ground'], rough=.95, normal=T['ground_n']),
    valley=mat("M_valley", T['ground'], (.95, .86, .72), rough=1),
    rock=mat("M_rock", T['rock'], rough=.9, normal=T['rock_n']),
    adobe=mat("M_adobe", T['adobe'], rough=.95, normal=T['adobe_n'], nstr=.7),
    dome=mat("M_dome_plaster", T['adobe'], (1, .97, .88), rough=.8),
    dark=mat("M_opening_dark", tint=(.035, .022, .015), rough=1),
    tile=mat("M_dome_tile_band", tint=(.12, .24, .27), rough=.5),
    hill_n=mat("M_hills_near", T['ground'], (.72, .52, .40), rough=1),
    hill_f=mat("M_hills_far", T['ground'], (.95, .78, .62), rough=1),
    frond=mat("M_palm_frond", T['frond'], rough=.8, alpha='CLIP', double=True),
    trunk=mat("M_palm_trunk", T['rock'], (.45, .34, .25), rough=1),
    shrub=mat("M_shrub", tint=(.115, .115, .045), rough=1, double=True),
    grass=mat("M_dry_grass", tint=(.36, .25, .11), rough=1, double=True),
    sky=mat("M_sky", emit=T['sky'], ext='MIRROR'),
    haze=mat("M_haze", emit=T['haze'], alpha='BLEND', double=True, ext='EXTEND'),
    coat=mat("M_horse_coat", T['coat'], (.62, .56, .56), rough=.46),
    hair=mat("M_horse_hair", T['hair'], rough=.5, double=True),
    hoof=mat("M_hoof", tint=(.075, .062, .050), rough=.6),
    eye=mat("M_eye", tint=(.012, .007, .004), rough=.08),
    nostril=mat("M_nostril", tint=(.008, .006, .006), rough=.7),
    face=mat("M_rider_face", T['face'], rough=.6, ext='EXTEND'),
    skin=mat("M_rider_skin", tint=(.36, .175, .095), rough=.6),
    black=mat("M_cloth_black", T['cloth'], (.075, .072, .072), rough=.95, normal=T['cloth_n'], double=True),
    tunic=mat("M_cloth_tunic", T['cloth'], (.27, .18, .125), rough=.95, normal=T['cloth_n'], double=True),
    pants=mat("M_cloth_trousers", T['cloth'], (.30, .25, .175), rough=.95, normal=T['cloth_n']),
    mail=mat("M_mail", T['mail'], rough=.42, metal=.75, normal=T['mail_n']),
    leather=mat("M_leather_brown", T['leather'], (.24, .105, .06), rough=.55, normal=T['leather_n'], double=True),
    leather_d=mat("M_leather_dark", T['leather'], (.13, .06, .038), rough=.5, normal=T['leather_n'], double=True),
    blanket=mat("M_saddle_blanket", T['blanket'], rough=.95, double=True, ext='EXTEND'),
    wood=mat("M_bow_wood", T['wood'], rough=.5),
    wrap=mat("M_bow_wrap", T['cloth'], (.55, .40, .24), rough=.85, normal=T['cloth_n']),
    string=mat("M_bow_string", tint=(.42, .34, .24), rough=.8),
    metal=mat("M_metal_aged", tint=(.36, .30, .22), rough=.42, metal=.85),
)


# ---------------------------------------------------------------- mesh builder
class Geo:
    """Tiny polygon soup with per-loop UVs."""
    def __init__(s): s.v, s.f, s.uv = [], [], []
    def add(s, v, f, uv=None):
        o = len(s.v); s.v.extend(map(tuple, v))
        for i, fc in enumerate(f):
            s.f.append([o+j for j in fc]); s.uv.append(uv[i] if uv else [(0, 0)]*len(fc))
        return s
    def grid(s, P, U=None, flip=False):
        """P: (r, c, 3) points; U: (r, c, 2) uvs."""
        r, c = P.shape[:2]
        if U is None: U = np.stack(np.meshgrid(np.linspace(0, 1, c), np.linspace(0, 1, r)), -1)
        f, uv = [], []
        for i in range(r-1):
            for j in range(c-1):
                q_ = [(i, j), (i, j+1), (i+1, j+1), (i+1, j)]
                if flip: q_.reverse()
                f.append([a*c+b for a, b in q_]); uv.append([tuple(U[a, b]) for a, b in q_])
        return s.add(P.reshape(-1, 3), f, uv)
    def tube(s, pts, rad, n=10, up=(0, 0, 1), cap=True, us=1., vs=None, phase=0.):
        """Swept ellipse. rad: scalar | per-point scalar | (a: sideways, b: along up)."""
        P = np.asarray(pts, float); m = len(P)
        R = np.asarray(rad, float)
        if R.ndim == 0: R = np.full((m, 2), float(R))
        elif R.ndim == 1: R = np.stack([R, R], -1)
        tan = np.gradient(P, axis=0); ups = np.broadcast_to(np.asarray(up, float), (m, 3)); v = []; prev = None
        L = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
        for i in range(m):
            t = unit(tan[i]); S_ = np.cross(ups[i], t)
            if np.linalg.norm(S_) < .15: S_ = prev if prev is not None else np.cross(V(1, .1, 0), t)
            S_ = unit(S_ - t*np.dot(S_, t)); N_ = np.cross(t, S_); prev = S_
            for j in range(n):
                a = 2*math.pi*j/n + phase
                v.append(P[i] + S_*math.cos(a)*R[i, 0] + N_*math.sin(a)*R[i, 1])
        vs = vs or 1.; f, uv = [], []
        for i in range(m-1):
            for j in range(n):
                k_ = (j+1) % n
                f.append([i*n+j, i*n+k_, (i+1)*n+k_, (i+1)*n+j])
                uv.append([(us*j/n, L[i]*vs), (us*(j+1)/n, L[i]*vs), (us*(j+1)/n, L[i+1]*vs), (us*j/n, L[i+1]*vs)])
        if cap:
            f.append(list(range(n))[::-1]); uv.append([(.5, .5)]*n)
            f.append([(m-1)*n+j for j in range(n)]); uv.append([(.5, .5)]*n)
        return s.add(v, f, uv)
    def ball(s, c, r, n=12, m=8, rot=None):
        c = np.asarray(c, float); r = np.ones(3)*r
        th = np.linspace(0, math.pi, m+1)[1:-1]
        v = [V(0, 0, 1)*r] + [V(math.sin(t)*math.cos(2*math.pi*j/n), math.sin(t)*math.sin(2*math.pi*j/n), math.cos(t))*r
                              for t in th for j in range(n)] + [V(0, 0, -1)*r]
        if rot is not None: v = [rot @ x for x in v]
        f = [[0, 1+j, 1+(j+1) % n] for j in range(n)]
        for i in range(m-2):
            f += [[1+i*n+j, 1+(i+1)*n+j, 1+(i+1)*n+(j+1) % n, 1+i*n+(j+1) % n] for j in range(n)]
        e_ = len(v)-1; b_ = 1+(m-2)*n
        f += [[e_, b_+(j+1) % n, b_+j] for j in range(n)]
        return s.add([x+c for x in v], f)
    def quad(s, a, b, c, d, uv=((0, 0), (1, 0), (1, 1), (0, 1))):
        return s.add([a, b, c, d], [[0, 1, 2, 3]], [list(uv)])

def mesh_of(g, name):
    me = bpy.data.meshes.new(name); me.from_pydata(g.v, [], g.f)
    uv = me.uv_layers.new(name="UVMap")
    uv.data.foreach_set("uv", np.array([c for f in g.uv for c in f], np.float32).ravel())
    me.validate(clean_customdata=False); me.update()
    return me
def box_uv(me, size):
    """Metric box projection - constant texel density for tiling textures."""
    if not me.uv_layers: me.uv_layers.new(name="UVMap")
    d = me.uv_layers[0].data; vs = me.vertices
    for p in me.polygons:
        n = [abs(x) for x in p.normal]; a = n.index(max(n))
        i, j = ((1, 2), (0, 2), (0, 1))[a]
        for li in p.loop_indices:
            co = vs[me.loops[li].vertex_index].co; d[li].uv = (co[i]/size, co[j]/size)
def obj(name, g, material, coll, smooth=True, box=None, voxel=None, relax=4, dec=None):
    me = g if isinstance(g, bpy.types.Mesh) else mesh_of(g, name)
    ob = bpy.data.objects.new(name, me); COLL[coll].objects.link(ob)
    if voxel:
        m = ob.modifiers.new("r", 'REMESH'); m.mode = 'VOXEL'; m.voxel_size = voxel
        m = ob.modifiers.new("s", 'SMOOTH'); m.factor = .5; m.iterations = relax
        if dec: m = ob.modifiers.new("d", 'DECIMATE'); m.ratio = dec
        dg = bpy.context.evaluated_depsgraph_get()
        new = bpy.data.meshes.new_from_object(ob.evaluated_get(dg)); ob.modifiers.clear()
        ob.data = new; bpy.data.meshes.remove(me); me = new; me.name = name
    if box: box_uv(me, box)
    me.materials.clear(); me.materials.append(material)
    me.polygons.foreach_set("use_smooth", [smooth]*len(me.polygons))
    return ob
HERO, FG, MG, BG = "HERO_SUBJECT", "ENV_FOREGROUND", "ENV_MIDGROUND", "ENV_BACKGROUND"


# ----------------------------------------------------------------------- horse
import time; T0 = time.time(); print("[build] horse", round(time.process_time(), 1))
TR = np.array([  # x, z centre, half width, half height
    (-.86, 1.24, .09, .13), (-.78, 1.25, .20, .24), (-.62, 1.23, .275, .32), (-.40, 1.18, .285, .34),
    (-.15, 1.13, .295, .335), (.10, 1.12, .285, .345), (.30, 1.17, .255, .385), (.48, 1.18, .235, .345),
    (.64, 1.18, .20, .27), (.76, 1.17, .11, .16)])
def trunk(x): return [np.interp(x, TR[:, 0], TR[:, i]) for i in (1, 2, 3)]
hg = Geo(); t = cr(TR, 26)
hg.tube(np.c_[t[:, 0], t[:, 0]*0, t[:, 1]], np.maximum(t[:, 2:], .02), 24)
NK = np.array([(.34, 1.24, .19, .31), (.52, 1.40, .150, .275), (.69, 1.60, .110, .215), (.82, 1.79, .085, .160), (.93, 1.935, .072, .115)])
t = cr(NK, 14); hg.tube(np.c_[t[:, 0], t[:, 0]*0, t[:, 1]], t[:, 2:], 18)
HD = np.array([  # head axis: x, z, half width, half depth
    (.885, 1.985, .055, .06), (.945, 1.915, .085, .118), (1.005, 1.825, .094, .138), (1.065, 1.735, .078, .112),
    (1.125, 1.645, .060, .084), (1.180, 1.560, .054, .070), (1.225, 1.490, .057, .066), (1.255, 1.440, .042, .046)])
t = cr(HD, 18); hg.tube(np.c_[t[:, 0], t[:, 0]*0, t[:, 1]], t[:, 2:], 18)
for sg in (-1, 1):
    hg.ball((.44, sg*.135, 1.16), (.17, .115, .27)); hg.ball((-.56, sg*.14, 1.17), (.22, .145, .27))
    hg.ball((.60, sg*.09, 1.12), (.12, .10, .13)); hg.ball((.99, sg*.062, 1.80), (.066, .036, .075))
    hg.ball((1.015, sg*.078, 1.862), (.033, .020, .024)); hg.ball((1.215, sg*.040, 1.515), (.030, .022, .032))
HOOVES = []
def leg(front, sg, dx):
    if front:
        p = [(.46, .13, 1.12, .125, .15), (.45, .145, .90, .085, .105), (.475, .14, .70, .058, .072), (.505, .137, .50, .054, .063),
             (.495, .135, .45, .042, .046), (.50, .135, .30, .030, .038), (.50, .135, .175, .043, .050), (.535, .135, .095, .035, .038), (.55, .135, .05, .045, .05)]
        k0, k1 = 1.0, .3
    else:
        p = [(-.56, .14, 1.12, .14, .20), (-.50, .155, .90, .115, .155), (-.575, .15, .72, .068, .092), (-.705, .14, .555, .049, .072),
             (-.72, .135, .48, .040, .050), (-.695, .135, .32, .032, .042), (-.685, .135, .175, .044, .052), (-.645, .135, .095, .036, .039), (-.63, .135, .05, .045, .05)]
        k0, k1 = .95, .3
    a = np.array(p); a[:, 0] += dx*(1 - sstep(.1, k0, a[:, 2])); a[:, 1] *= sg
    t = cr(a, 26); hg.tube(t[:, :3], t[:, 3:], 14, up=(1, 0, 0))
    f = a[-1]; HOOVES.append(V(f[0], f[1], 0))
leg(True, -1, .03); leg(True, 1, .16); leg(False, -1, -.05); leg(False, 1, .17)
for i in range(len(hg.v)): hg.v[i] = tuple(H(hg.v[i]))
horse = obj("HORSE_body", hg, MT['coat'], HERO, box=.9, voxel=.017, relax=3)
def carve(ob, lines):
    """Push the skin in (or out) along horse-local polylines, mirrored: cheap anatomy."""
    me = ob.data; n = len(me.vertices); p = np.empty(n*3, np.float32); me.vertices.foreach_get("co", p); p = p.reshape(-1, 3).astype(float)
    nr = np.empty(n*3, np.float32); me.vertices.foreach_get("normal", nr); nr = nr.reshape(-1, 3); q_ = yaw(p, -HORSE_YAW); q_[:, 1] = np.abs(q_[:, 1]); amt = np.zeros(n)
    for pts, dep_, wd_ in lines:
        c = cr(pts, 40); d = np.min(np.linalg.norm(q_[:, None]-c[None], axis=2), axis=1); amt += dep_*np.exp(-(d/wd_)**2)
    me.vertices.foreach_set("co", (p+nr*amt[:, None]).astype(np.float32).ravel()); me.update()
carve(horse, [
    ([(.40, .10, 1.52), (.52, .20, 1.36), (.62, .19, 1.20), (.60, .19, 1.05)], -.020, .035),    # front of the shoulder
    ([(.28, .24, 1.42), (.30, .27, 1.20), (.36, .25, 1.00), (.42, .20, .90)], -.017, .040),     # shoulder to barrel
    ([(.45, .24, 1.32), (.50, .24, 1.15), (.44, .22, .98)], .012, .050),                        # triceps
    ([(-.36, .27, 1.38), (-.33, .28, 1.15), (-.36, .24, .95)], -.018, .050),                    # flank
    ([(-.74, .20, 1.36), (-.66, .27, 1.15), (-.66, .24, .92), (-.64, .19, .76)], -.013, .030),  # hamstring line
    ([(-.50, .27, 1.38), (-.52, .28, 1.18), (-.48, .25, .98)], .012, .060),
    ([(.62, .11, 1.36), (.76, .09, 1.56), (.90, .08, 1.74)], -.013, .028),                      # jugular groove
    ([(.45, .15, 1.56), (.65, .11, 1.74), (.82, .08, 1.90)], .008, .040),                       # crest
    ([(1.03, .08, 1.81), (1.09, .07, 1.70), (1.15, .055, 1.61)], .007, .016),                   # facial crest
    ([(1.07, .07, 1.67), (1.14, .06, 1.58), (1.20, .055, 1.52)], -.006, .014),
    ([(1.13, .05, 1.52), (1.18, .055, 1.475), (1.24, .035, 1.435)], -.009, .008),               # mouth
    ([(.93, .09, 1.84), (.96, .09, 1.76), (1.01, .08, 1.70)], -.010, .018),                     # behind the jaw
    ([(.50, .16, .62), (.505, .16, .50), (.50, .16, .44)], .004, .020),
])
bvh = BVHTree.FromObject(horse, bpy.context.evaluated_depsgraph_get())
def snap(p, off):
    c, n, _, _ = bvh.find_nearest(Vector(p)); return np.array(c + n*off), np.array(n)
g = Geo()
for c in HOOVES:
    g.tube(H(np.array([c+V(.030, 0, 0), c+V(.028, 0, .012), c+V(.004, 0, .080), c+V(0, 0, .092)])), [.066, .068, .050, .040], 14, up=(1, 0, 0))
obj("HORSE_hooves", g, MT['hoof'], HERO, box=.3)
g = Geo()                                                               # ears
for sg in (-1, 1):
    b = V(.905, sg*.052, 1.985); tp = V(.945, sg*.078, 2.155)
    pts = np.array([b, b+(tp-b)*.3, b+(tp-b)*.7, tp]); g.tube(H(pts), [(.030, .022), (.036, .020), (.021, .012), (.003, .003)], 10, up=H((1, 0, 0)))
obj("HORSE_ears", g, MT['coat'], HERO, box=.5)
g, g2 = Geo(), Geo()
hd = unit(V(.31, 0, -.475))
for sg in (-1, 1):
    p, n = snap(H((1.026, sg*.10, 1.842)), -.010); g.ball(p, .0245, 14, 10)
    p, n = snap(H((1.235, sg*.06, 1.505)), -.004); g2.ball(p, (.013, .012, .019), 10, 6)
obj("HORSE_eyes", g, MT['eye'], HERO); obj("HORSE_nostrils", g2, MT['nostril'], HERO)

def lock(g, path, w, n=7, th=.35):
    """One tapered hair clump."""
    P = cr(path, n); s = np.linspace(0, 1, n); r = w*(np.sin(math.pi*np.clip(s*.8+.18, 0, 1))**.7)*(1-s**4*.96)
    g.tube(P, np.stack([r, r*th], -1), 5, up=(0, 1, .2), us=.25, vs=.8)
g = Geo()
for i in range(230):                                                    # mane falls on the near side
    s = rng.random(); base = cr(np.array([(.30, 1.575), (.50, 1.67), (.66, 1.80), (.79, 1.935), (.89, 2.02)]), 50)[int(s*49)]
    side = -1 if rng.random() < .8 else 1; L = rng.uniform(.17, .36)*(1-.25*s)
    p0 = V(base[0], rng.normal(0, .010), base[1]-.012); back = rng.uniform(.03, .13)
    p = [p0-V(0, 0, .02), p0+V(-.01, side*.03, .018)]
    for q_ in (.35, .7, 1.): p.append(p0+V(-back*q_, side*(.055+.055*q_+.02*rng.random()), -L*q_))
    p = [H(x) for x in p]
    for j in (2, 3, 4):
        c, nr = snap(p[j], .014)
        if np.dot(p[j]-c, nr) < 0: p[j] = c
    lock(g, p, rng.uniform(.010, .020))
for i in range(26):                                                     # forelock
    p0 = V(.93+rng.normal(0, .01), rng.normal(0, .025), 2.02)
    lock(g, [H(p0), H(p0+V(.05, rng.normal(0, .015), .0)), H(p0+V(.10, rng.normal(-.01, .03), -.075)), H(p0+V(.135, rng.normal(-.015, .035), -.15))], .009)
mane = obj("HORSE_mane", g, MT['hair'], HERO)
g = Geo()
for i in range(130):                                                    # tail, blown slightly back
    a = rng.uniform(0, 2*math.pi); r = math.sqrt(rng.random()); L = rng.uniform(.75, 1.05); ox, oy = math.cos(a)*r, math.sin(a)*r
    lock(g, [H((-.80+.02*ox, .030*oy, 1.40+.02*ox)), H((-.91+.03*ox, .045*oy, 1.36)), H((-.98+.06*ox, .075*oy, 1.12)),
             H((-1.02+.085*ox, .09*oy, .85)), H((-1.10+.10*ox-.10*L, .09*oy, 1.38-L))], rng.uniform(.012, .021), 9)
tail = obj("HORSE_tail", g, MT['hair'], HERO)


# ------------------------------------------------------------------------ tack
def shell(x0, x1, ang, off, nx=14, na=26, flare=0.):
    """Patch wrapped over the back; ang = degrees down each side from the spine."""
    P = np.zeros((na, nx, 3))
    for i, a in enumerate(np.radians(np.linspace(-ang, ang, na))):
        for j, x in enumerate(np.linspace(x0, x1, nx)):
            z, w_, h_ = trunk(x); d = V(0, math.sin(a), math.cos(a))
            hit = bvh.ray_cast(Vector(H((x, 0, z)) + H(d)*1.0), Vector(-H(d)))
            p = np.array(hit[0]) if hit[0] else H((x, d[1]*w_, z+d[2]*h_))
            P[i, j] = p + H(d)*(off + flare*max(0, abs(a)-1.2))
    return P
def slab(g, P, th):
    """Give a patch a visible rim thickness."""
    r, c = P.shape[:2]; du = np.gradient(P, axis=1); dv = np.gradient(P, axis=0); n = np.cross(du, dv)
    n /= np.linalg.norm(n, axis=-1, keepdims=True); mid = P[r//2, c//2] - H((0, 0, 1.1))
    if n[r//2, c//2, 2] < 0: n = -n
    Q = P + n*th; g.grid(Q); g.grid(P, flip=True)
    for A, B in ((P[0], Q[0]), (Q[-1], P[-1]), (Q[:, 0], P[:, 0]), (P[:, -1], Q[:, -1])): g.grid(np.stack([A, B]), np.zeros((2, len(A), 2))+.01)
def strap(g, pts, w, off=.010, n=30, th=.006, wrap=True):
    P = cr(pts, n); Q, W = [], []
    for i, p in enumerate(P):
        nr = None
        if wrap: p, nr = snap(p, off)
        Q.append(p); W.append(nr)
    Q = np.array(Q); tn = np.gradient(Q, axis=0); L = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=1))])
    A = np.zeros((n, 5, 3)); U = np.zeros((n, 5, 2))
    for i in range(n):
        nr = W[i] if wrap else unit(np.cross(tn[i], (0, 0, 1))); s = unit(np.cross(nr, tn[i]))
        for j, (a, b) in enumerate(((-1, 0), (-1, 1), (1, 1), (1, 0), (-1, 0))):
            A[i, j] = Q[i] + s*a*w/2 + nr*b*th; U[i, j] = (j*.06, L[i]*2)
    g.grid(A, U)
g = Geo(); slab(g, shell(-.40, .27, 100, .016, flare=.03), .014); obj("TACK_saddle_blanket", g, MT['blanket'], HERO)
g = Geo(); slab(g, shell(-.22, .22, 68, .036, 12, 20), .020)
top = 1.475
g.tube(H(cr([(.20, -.17, top-.03), (.235, -.09, top+.075), (.245, 0, top+.13), (.235, .09, top+.075), (.20, .17, top-.03)], 13)), [(.035, .035)]*13, 8)
g.tube(H(cr([(-.22, -.20, top-.05), (-.27, -.11, top+.06), (-.285, 0, top+.10), (-.27, .11, top+.06), (-.22, .20, top-.05)], 13)), [(.032, .04)]*13, 8)
g.tube(H([(.25, 0, top+.10), (.262, 0, top+.17), (.268, 0, top+.195)]), [.026, .032, .014], 10, up=(1, 0, 0))
obj("TACK_saddle", g, MT['leather_d'], HERO, box=.4)
g = Geo()
ringp = [(.13, math.sin(a)*.34, 1.12-math.cos(a)*.40) for a in np.linspace(-2.0, 2.0, 15)]
strap(g, [H(p) for p in ringp], .055, n=40)
for sg in (-1, 1):
    strap(g, [H(p) for p in ((.24, sg*.27, 1.36), (.40, sg*.30, 1.27), (.56, sg*.25, 1.17), (.70, sg*.14, 1.09), (.80, 0, 1.05))], .040, .012)
strap(g, [H(p) for p in ((.80, 0, 1.04), (.72, 0, .90), (.50, 0, .78), (.15, 0, .74))], .036)
obj("TACK_straps", g, MT['leather'], HERO)
g = Geo()
for x, w_, tilt in ((.70, .026, 0), (.215, .026, .06)):                 # noseband and browband rings
    c = cr(HD, 60)[int((1-x)*59) if x < .5 else int(x*59)] if False else cr(HD, 60)[int(x*59)]
    ax = unit(V(.31, 0, -.475)); nrm = V(.475, 0, .31)*(1/np.linalg.norm(V(.475, 0, .31)))
    ang = np.linspace(0, 2*math.pi, 17)
    strap(g, [H(V(c[0], 0, c[1]) + V(0, 1, 0)*math.cos(a)*(c[2]+.02) + (nrm+ax*tilt*8*0)*math.sin(a)*(c[3]+.02)) for a in ang], w_, .006, 40, .005)
for sg in (-1, 1):
    strap(g, [H(p) for p in ((.90, sg*.03, 2.03), (.945, sg*.10, 1.945), (1.00, sg*.11, 1.80), (1.09, sg*.08, 1.665), (1.165, sg*.07, 1.535))], .020, .006, 24, .005)
    strap(g, [H(p) for p in ((.93, sg*.09, 1.96), (.90, sg*.09, 1.84), (.95, sg*.06, 1.70), (.96, 0, 1.685))], .016, .006, 20, .004)
obj("TACK_bridle", g, MT['leather'], HERO)

BIT = {sg: snap(H((1.172, sg*.08, 1.520)), .012)[0] for sg in (-1, 1)}
g = Geo()
def ring(g, c, n, r, t_, k=16):
    n = unit(np.asarray(n, float)); a = unit(np.cross(n, (0, .3, 1))); b = np.cross(n, a); T_ = np.linspace(0, 2*math.pi, k+1)
    g.tube([c + r*(a*math.cos(x)+b*math.sin(x)) for x in T_], t_, 6, up=n, cap=False)
for sg in (-1, 1): ring(g, BIT[sg]+V(0, 0, -.012), H((0, 1, 0)), .026, .0045)
p, n = snap(H((.82, 0, 1.055)), .016); ro = np.array(Vector((0, 0, 1)).rotation_difference(Vector(n)).to_matrix())
g.ball(p, (.036, .036, .012), 16, 6, ro)


# ----------------------------------------------------------------------- rider
print("[build] rider")
F = unit(V(math.cos(math.radians(-46)), math.sin(math.radians(-46)), 0)); Rr = V(F[1], -F[0], 0); Up = V(0, 0, 1)
C0 = V(.0, .0, 0)
def B(r, f, z): return C0 + Rr*r + F*f + Up*z                             # body frame: right, forward, up
SHR, ELR, HAR = B(.205, 0, 2.065), V(-.245, -.300, 1.800), V(.035, -.440, 1.665)
SHL, ELL, HAL = B(-.205, 0, 2.065), V(.330, .110, 1.830), V(.355, -.115, 1.735)

g_t = Geo()                                                             # torso: mail shirt
TS = np.array([(1.50, .165, .135, 0), (1.62, .165, .125, 0), (1.72, .160, .118, .0), (1.86, .180, .132, .008), (1.98, .198, .138, .008),
               (2.07, .190, .112, 0), (2.13, .125, .085, 0), (2.18, .060, .060, .01)])
t = cr(TS, 22); g_t.tube([B(0, a[3], a[0]) for a in t], t[:, 1:3], 24, up=F)
obj("RIDER_mail_shirt", g_t, MT['mail'], HERO, box=.20, voxel=.014, relax=3)
g = Geo()                                                               # sleeves
for S_, E_, H_ in ((SHR, ELR, HAR), (SHL, ELL, HAL)):
    c = B(0, 0, 2.05); p = [S_+(c-S_)*.35, S_, S_+(E_-S_)*.5, E_, E_+(H_-E_)*.40]
    g.tube(cr(p, 14), cr(np.array([[.074], [.080], [.071], [.062], [.052]]), 14)[:, 0], 14)
    for k in np.linspace(.35, 1.0, 5): ring_c = S_+(E_-S_)*k; g.ball(ring_c + rng.normal(0, .008, 3), (.077-.012*k)*V(1.03, 1.03, .42), 12, 8)
obj("RIDER_tunic_sleeves", g, MT['tunic'], HERO, box=.35, voxel=.012, relax=3)
g = Geo(); gm = g                                                       # leather: vambraces, belts, baldric, mantle
for E_, H_ in ((ELR, HAR), (ELL, HAL)):
    d = H_-E_; g.tube([E_+d*.24, E_+d*.27, E_+d*.62, E_+d*.86, E_+d*.88], [.056, .061, .053, .043, .038], 16, us=1, vs=3)
def body_ring(z0, tilt, w, off, a0=0, a1=360, n=36):
    P = np.zeros((n, 2, 3))
    for i, a in enumerate(np.radians(np.linspace(a0, a1, n))):
        for j, dz in enumerate((-w/2, w/2)):
            z = z0 + dz + tilt*math.cos(a); rr = [np.interp(z, TS[:, 0], TS[:, k_]) for k_ in (1, 2, 3)]
            P[i, j] = B(math.cos(a)*(rr[0]+off), math.sin(a)*(rr[1]+off)+rr[2], z)
    return P
def band(g, P, th=.007):
    c = P.mean(axis=(0, 1)); o = P - c; o[..., 2] = 0; o /= np.linalg.norm(o, axis=-1, keepdims=True); Q = P + o*th
    n = len(P); U = np.zeros((n, 4, 2)); U[..., 1] = np.linspace(0, 2.5, n)[:, None]; U[..., 0] = np.linspace(0, .3, 4)
    g.grid(np.stack([P[:, 0], Q[:, 0], Q[:, 1], P[:, 1]], 1), U)
band(g, body_ring(1.715, 0, .085, .012)); band(g, body_ring(1.70, 0, .040, .020))
band(g, body_ring(1.915, .185, .048, .014, -10, 190), .008)             # baldric front
band(g, body_ring(1.915, .185, .048, .014, 170, 370), .008)
obj("RIDER_leather_gear", g, MT['leather'], HERO)
gb = Geo()                                                              # buckles join the metal object
for z, r_ in ((1.70, .020),): ring(gb, B(0, .118+.036, z), F, r_, .0035)
ring(gb, B(.055, .165, 1.95), F, .017, .0035)
g = Geo()                                                               # shoulder mantle
P = np.zeros((40, 5, 3))
for i, a in enumerate(np.linspace(0, 2*math.pi, 40)):
    for j, (r_, z) in enumerate(((.085, 2.165), (.140, 2.145), (.205, 2.105), (.255, 2.055), (.272, 2.015))):
        P[i, j] = B(math.cos(a)*r_*1.02, math.sin(a)*(r_*.62+.018), z - .02*abs(math.sin(a)))
g.grid(P, np.stack(np.meshgrid(np.linspace(0, .5, 5), np.linspace(0, 3, 40)), -1)); obj("RIDER_shoulder_mantle", g, MT['leather'], HERO)

g = Geo()                                                               # hands
def fist(g, c, axis, palm):
    axis, palm = unit(axis), unit(palm - axis*np.dot(palm, axis)); side = np.cross(axis, palm)
    g.ball(c - palm*.022, (.036, .036, .036), 12, 8)
    for i in range(4):
        o = c + axis*(.030-.020*i)
        g.tube(cr([o-palm*.030+side*.026, o+palm*.010+side*.034, o+palm*.034+side*.006, o+palm*.022-side*.020], 9), .0112, 8, up=axis)
    g.tube(cr([c-palm*.02-side*.024+axis*.02, c+palm*.014-side*.030+axis*.036, c+palm*.036-side*.008+axis*.036], 7), .012, 8, up=axis)
bowdir = unit(V(.24, .03, .16))
fist(g, HAR, bowdir, HAR-ELR + V(0, -.1, 0)); fist(g, HAL, V(.1, -.2, 1), HAL-ELL)
for E_, H_ in ((ELR, HAR), (ELL, HAL)): g.tube([E_+(H_-E_)*.7, E_+(H_-E_)*.96], [.034, .029], 12)
obj("RIDER_hands", g, MT['skin'], HERO, voxel=.0055, relax=2, dec=.45)

gp, gbt = Geo(), Geo(); STIR = {}
for sg in (-1, 1):                                                      # legs, boots
    hip, kn, an = H((-.02, sg*.13, 1.555)), H((.225, sg*.375, 1.330)), H((.085, sg*.395, .900))
    m_ = kn+(an-kn)*.38
    gp.tube(cr([hip, hip+(kn-hip)*.5+V(0, 0, .02), kn, m_, m_+(an-kn)*.05], 18), cr(np.array([(.115, .115), (.112, .118), (.092, .095), (.082, .082), (.055, .055)]), 18), 16)
    for q_ in (.45, .62, .8, .95): gp.ball(hip+(kn-hip)*q_, (.114-.016*q_)*V(1, 1, .45), 12, 8)
    gp.ball(kn+(an-kn)*.30, V(.092, .092, .055), 14, 8)
    toe = H((.265, sg*.425, .845)); heel = H((.045, sg*.395, .862))
    gbt.tube(cr([kn+(an-kn)*.36, kn+(an-kn)*.42, kn+(an-kn)*.7, an, an+V(0, 0, -.04)], 14), cr(np.array([[.082], [.080], [.066], [.052], [.048]]), 14)[:, 0], 16, up=H((1, 0, 0)))
    gbt.tube(cr([heel, heel+(toe-heel)*.35, heel+(toe-heel)*.7, toe], 10), cr(np.array([(.034, .036), (.044, .042), (.047, .032), (.022, .016)]), 10), 14)
    gbt.tube([kn+(an-kn)*.36, kn+(an-kn)*.44], [.088, .086], 16)
    STIR[sg] = heel+(toe-heel)*.60
obj("RIDER_trousers", gp, MT['pants'], HERO, box=.35, voxel=.014, relax=3)
obj("RIDER_boots", gbt, MT['leather_d'], HERO, box=.35, voxel=.011, relax=2)
g = Geo()
for sg in (-1, 1):                                                      # stirrups + leathers
    c = STIR[sg]; s_ = H((0, 1, 0)); topc = c+V(0, 0, .135)
    gb.tube(cr([topc, c-s_*.045+V(0, 0, .085), c-s_*.062+V(0, 0, .0), c-s_*.050-V(0, 0, .040), c+s_*.050-V(0, 0, .040), c+s_*.062, c+s_*.045+V(0, 0, .085), topc], 30), .0055, 6, up=H((1, 0, 0)))
    a = snap(H((.06, sg*.33, 1.26)), .065)[0]; strap(g, [a, (a+topc)/2+H((0, sg*.01, 0)), topc], .026, n=10, wrap=False)
obj("TACK_stirrup_leathers", g, MT['leather'], HERO)
gm2 = Geo()
P = np.zeros((44, 9, 3))                                                # tunic skirt: open at the front, spread over thighs
for i, a in enumerate(np.linspace(math.radians(-245), math.radians(65), 44)):
    for j, t_ in enumerate(np.linspace(0, 1, 9)):
        fold = .020*t_*math.sin(a*9)+.008*t_*math.sin(a*17+1)
        side = abs(math.cos(a)); r1 = .172 + (.10+.10*side)*t_**.7 + fold; r2 = .132 + (.11+.06*side)*t_**.7 + fold
        P[i, j] = B(math.cos(a)*r1, math.sin(a)*r2, 1.70 - (.16+.27*side**1.5)*t_)
for i in range(44):                                                     # push outside horse, saddle and legs
    for j in range(2, 9):
        c, nr = snap(P[i, j], .085)
        if np.dot(P[i, j]-c, nr) < 0: P[i, j] = c
gm2.grid(P, np.stack(np.meshgrid(np.linspace(0, 1.3, 9), np.linspace(0, 4, 44)), -1)); obj("RIDER_tunic_skirt", gm2, MT['tunic'], HERO)

# head: height-field face with the portrait projected straight on
HC = B(0, .035, 2.385)
HF = unit(V(math.cos(math.radians(-44)), math.sin(math.radians(-44)), -.03)); HL = V(-HF[1], HF[0], 0); HL = unit(HL)
def HP(l, f, z): return HC + HL*l + HF*f + Up*z
nu, nv = 41, 49; uu, vv = np.meshgrid(np.linspace(-FU, FU, nu), np.linspace(FV0, FV1, nv))
gs = lambda u0, v0, su, sv: np.exp(-((uu-u0)/su)**2 - ((vv-v0)/sv)**2)
dep = .098*np.sqrt(np.clip(1-(uu/.083)**2-((vv+.025)/.150)**2, .0, 1))
tip = sstep(.012, -.036, vv)*(1-sstep(-.040, -.052, vv)); dep += .027*tip*np.exp(-(uu/(.0085+.006*tip))**2)
for s in (-1, 1): dep += -.010*gs(s*.031, .001, .015, .010) + .0055*gs(s*.028, .017, .024, .008) + .004*gs(s*.042, -.028, .02, .018) + .005*gs(s*.012, -.042, .007, .007)
dep += .006*gs(0, -.066, .022, .007) - .003*gs(0, -.071, .02, .003) + .014*gs(0, -.100, .045, .028) + .006*gs(0, -.055, .035, .008)
P = np.array([[HP(uu[i, j], dep[i, j]-.004, vv[i, j]) for j in range(nu)] for i in range(nv)])
g = Geo(); g.grid(P); obj("RIDER_face", g, MT['face'], HERO)
g = Geo()                                                               # neck
g.tube([B(0, .0, 2.12), HP(0, .0, -.10), HP(0, -.01, .02)], [.062, .058, .062], 14, up=(1, 0, 0)); obj("RIDER_neck", g, MT['black'], HERO)
g = Geo()                                                               # turban: core + crossing wraps on an ellipsoid
TC, TA = V(0, -.012, .062), V(.106, .112, .100)
g.ball(HP(*TC), (.101, .101, .094), 24, 14)
for i in range(15):
    k = i/14.; sgn = 1 if i % 2 else -1; h0 = -.12+1.15*k**1.1; tl = sgn*(.34-.10*k)+.05*rng.normal(); tf = -.16+.10*rng.normal(); A = np.linspace(0, 2*math.pi, 41)
    d = np.stack([np.cos(A), np.sin(A), h0+tl*np.cos(A)-tf*np.sin(A)*(1-k)-.10*np.maximum(0, -np.sin(A))+.02*np.sin(3*A+i)], -1); d /= np.linalg.norm(d, axis=1, keepdims=True)
    d[-1] = d[0]; lp = TC+d*TA*(1.0+.012*rng.random()); wp = np.array([HP(*x) for x in lp]); nn = np.array([HL*a_[0]+HF*a_[1]+Up*a_[2] for a_ in d/TA*.1]); tn = np.gradient(wp, axis=0); tn[0] = tn[-1] = wp[1]-wp[-2]
    g.tube(wp, [(.0095, .024-.007*k)]*41, 8, up=np.cross(nn, tn), us=.15, vs=2.5, cap=False)
obj("RIDER_turban", g, MT['black'], HERO)
g = Geo()                                                               # hood, closing towards the scarf
P = np.zeros((56, 14, 3))
for j, t_ in enumerate(np.linspace(0, 1, 14)):
    op = 48-26*t_**1.5                                                  # half opening at the face, degrees
    for i, a in enumerate(np.radians(np.linspace(-270+op, 90-op, 56))):
        w_ = .0055*math.sin(a*9+t_*4)*(.3+t_)+.003*math.sin(a*19-t_*5); r_ = .094+.016*math.sin(math.pi*t_)+.020*t_**2
        P[i, j] = HP(math.cos(a)*(r_*.93+w_), math.sin(a)*(r_+w_)-.010+.010*max(0, math.sin(a))*(1-t_), .060-.235*t_)
g.grid(P, np.stack(np.meshgrid(np.linspace(0, 1.2, 14), np.linspace(0, 3, 56)), -1))
hood = obj("RIDER_hood", g, MT['black'], HERO)
g = Geo()                                                               # scarf: separate overlapping coils keep their creases
for i, (r_, z, th_, dp) in enumerate(((.088, 2.232, .020, .022), (.100, 2.215, .022, .036), (.116, 2.192, .024, .050), (.134, 2.168, .025, .062), (.152, 2.145, .025, .074), (.166, 2.120, .022, .080), (.110, 2.170, .028, .03))):
    A = np.linspace(0, 2*math.pi, 49); ph = i*1.7
    g.tube([B(math.cos(a)*r_*1.12, math.sin(a)*r_*.90+.016, z-dp*max(0, math.sin(a+.12*math.sin(ph)))**2+.011*math.sin(2*a+ph)+.004*math.sin(5*a+ph)) for a in A],
           [(th_*(1+.15*math.sin(3*a+ph)), th_*.72) for a in A], 10, us=.2, vs=2, cap=False)
obj("RIDER_scarf", g, MT['black'], HERO)

def cloth(name, top, end, ns, nt, folds, amp, droop, tatter, seed, lag=0.):
    r = np.random.default_rng(seed); s = np.linspace(0, 1, ns); t_ = np.linspace(0, 1, nt)
    A, E = cr(top, ns), cr(end, ns); P0 = np.zeros((ns, nt, 3)); ts = np.zeros((ns, nt)); nr = np.zeros((ns, nt, 3))
    cut = 1 - tatter*np.abs(np.array([noise.noise((x*19, seed, 0)) for x in s]))*1.6 - tatter*.5*r.random(ns)
    for i in range(ns):
        for j in range(nt):
            q_ = t_[j]*(cut[i] if j == nt-1 else (1+cut[i])/2 if j == nt-2 else 1); ts[i, j] = q_
            P0[i, j] = A[i]*(1-q_)+E[i]*q_ + V(0, 0, 1)*(droop[0]*math.sin(math.pi*q_) + droop[1]*math.sin(2*math.pi*q_))
    n = np.cross(np.gradient(P0, axis=0), np.gradient(P0, axis=1)); n /= np.linalg.norm(n, axis=-1, keepdims=True)+1e-9
    sg = s[:, None]
    P0 = P0 + n*(amp*ts**.8*(np.sin(sg*folds*2*math.pi+2.5*ts)+.4*np.sin(sg*folds*3.7*math.pi+1-3*ts)))[..., None]
    g = Geo(); g.grid(P0, np.stack(np.meshgrid(np.linspace(0, 2.5, nt), np.linspace(0, 2, ns)), -1)); ob = obj(name, g, MT['black'], HERO)
    w = (ts**1.4)[..., None]; ph = 2*math.pi*(ts*1.15+sg*.55)[..., None]
    wa = 1.6*amp
    return ob, (n*w*np.sin(ph)*wa+V(0, 0, 1)*w*np.sin(ph)*wa*.35).reshape(-1, 3), (n*w*np.cos(ph)*wa+V(0, 0, 1)*w*np.cos(ph)*wa*.35).reshape(-1, 3)
cape = cloth("RIDER_cape", [B(.225, .02, 2.075), B(.215, -.09, 2.085), B(.10, -.135, 2.12), B(-.06, -.135, 2.12), B(-.20, -.08, 2.08)],
             [V(-1.02, -.24, 1.80), V(-.90, -.10, 1.70), V(-.76, .02, 1.56), V(-.60, .12, 1.46), V(-.40, .22, 1.42)], 49, 30, 3.2, .040, (.03, .055), .10, 3)
tailc = cloth("RIDER_scarf_tail", [HP(-.07, -.10, -.045), HP(-.05, -.115, -.085), HP(-.02, -.12, -.125)],
              [V(-.56, .02, 2.300), V(-.55, .05, 2.245), V(-.50, .08, 2.185)], 13, 22, 1.2, .020, (.015, .035), .16, 5)

# bow (coordinates read off the anchor image) and reins
BW = np.array([(-.655, -.545, 1.372), (-.56, -.54, 1.425), (-.38, -.525, 1.440), (-.16, -.49, 1.485), (.035, -.455, 1.660), (.28, -.405, 1.785),
               (.455, -.37, 1.925), (.515, -.35, 2.065), (.575, -.34, 2.130), (.655, -.335, 2.165)])
t = cr(BW, 60); s = np.linspace(-1, 1, 60); g = Geo()
g.tube(t, np.stack([.0125-.0055*np.abs(s)**2, .0185-.010*np.abs(s)**2], -1), 10, up=(0, 1, 0), us=.4, vs=1.2); obj("PROP_bow", g, MT['wood'], HERO)
g = Geo()
for a, b in ((25, 34), (4, 8), (51, 55), (17, 19), (40, 42)): g.tube(t[a:b+1], [(.0165-.004*abs(s[(a+b)//2]), .0225-.009*abs(s[(a+b)//2]))]*(b-a+1), 10, up=(0, 1, 0), us=.4, vs=3)
obj("PROP_bow_wraps", g, MT['wrap'], HERO)
g = Geo(); g.tube([t[2], (t[2]+t[57])/2+V(-.015, -.05, .015), t[57]], .0022, 5); obj("PROP_bow_string", g, MT['string'], HERO)
g = Geo()
for sg in (-1, 1):
    a, b = HAL+V(0, 0, -.01), BIT[sg]+V(0, 0, -.02); m1 = a*.62+b*.38+V(0, 0, -.075); m2 = a*.28+b*.72+V(0, 0, -.075)
    o = H((0, sg*1., 0)); c1, c2 = m1+o*(.235), m2+o*(.150)
    strap(g, [a, c1, c2, b], .017, n=26, wrap=False, th=.005)
strap(g, [HAL+V(0, 0, .0), HAL+V(-.03, .01, -.09), HAL+V(-.05, .06, -.13), HAL+V(-.01, .06, -.06)], .015, n=14, wrap=False, th=.005)
obj("TACK_reins", g, MT['leather'], HERO)
for p in [t for t in cr([H(q_) for q_ in ((.30, -.29, 1.33), (.45, -.29, 1.24), (.62, -.21, 1.13), (.75, -.09, 1.07))], 6)]:
    c, n = snap(p, .020); gb.ball(c, .0075, 8, 5)
g_ = Geo()
for sg in (-1, 1): ring(g_, BIT[sg]+V(0, 0, -.012), H((0, 1, 0)), .026, .0045)
p, n = snap(H((.82, 0, 1.055)), .016); ro = np.array(Vector((0, 0, 1)).rotation_difference(Vector(n)).to_matrix())
g_.ball(p, (.036, .036, .012), 16, 6, ro); g_.add(gb.v, gb.f, gb.uv)
obj("HERO_metal_fittings", g_, MT['metal'], HERO)

# root + parenting
root = bpy.data.objects.new("HERO_root", None); root.empty_display_size = .5; COLL[HERO].objects.link(root)
for o in list(COLL[HERO].objects):
    if o is not root: o.parent = root


# ------------------------------------------------------------------ foreground
print("[build] environment", round(time.time()-T0, 1))
def nz(x, y, f, s=0.): return noise.fractal((x*f, y*f, s), 1., 2., 4)
def edge_y(x): return 2.6 - 3.4*sstep(.8, 4.6, x) + .5*sstep(-1, -5, x)*1. + .35*nz(x, 0, .7, 3)
def hill_z(x, y):
    e = y - edge_y(x); r = math.hypot(x*.7, y)
    z = .055*nz(x, y, .8, 1) + .016*nz(x, y, 4, 2); z *= .25+.75*sstep(.8, 2.2, r)
    z += .38*sstep(-2.4, -5.5, x)*sstep(-3, 1.5, y) - .30*sstep(1.5, 5, x)*sstep(-4, -1, y)
    if e > 0: z -= 1.9*e**1.25*(1+.35*nz(x, y, .5, 9)) + .25*abs(nz(x, y, 1.6, 5))*min(1, e)
    return max(z, VALLEY_Z-.5)
xs = np.linspace(-13, 13, 118); ys = np.concatenate([np.linspace(-7.6, 4.2, 74), np.linspace(4.6, 10.5, 14)])
P = np.array([[(x, y, hill_z(x, y)) for x in xs] for y in ys]); U = P[..., :2]/3.1
g = Geo(); g.grid(P, U); obj("FG_hilltop", g, MT['ground'], FG)

def rock(g, c, s, sub, seed, flat=.6):
    """Icosphere cut by random planes: chunky, low poly."""
    import bmesh
    bm = bmesh.new(); bmesh.ops.create_icosphere(bm, subdivisions=sub, radius=1); r = random.Random(seed)
    pl = [(unit(np.array([r.gauss(0, 1) for _ in range(3)])), r.uniform(.55, .85)) for _ in range(9)]
    vs = []
    for v in bm.verts:
        p = np.array(v.co)
        for n, d in pl:
            k = np.dot(p, n)-d
            if k > 0: p = p-n*k*.92
        p *= 1+.10*noise.noise((p[0]*2.5+seed, p[1]*2.5, p[2]*2.5)); vs.append(p)
    vs = yaw(np.array(vs)*np.array(s)*V(1, 1, flat), r.uniform(0, 6.3)) + np.asarray(c); g.add(vs, [[v.index for v in f.verts] for f in bm.faces]); bm.free()
g = Geo()
for i, (x, y, s) in enumerate(((-3.55, 1.5, .95), (-2.65, 1.95, .55), (-4.6, .7, .8), (-1.95, 2.35, .42), (-.15, 2.35, .62), (.45, 2.55, .40), (2.15, 1.35, .72), (2.75, 1.0, .5), (3.05, -.2, .42),
                               (3.5, -1.2, .50), (4.1, -1.9, .60), (-1.55, -1.75, .27), (-1.2, -2.05, .15), (2.2, -1.9, .20), (2.6, -2.3, .24), (3.2, -2.6, .30), (1.75, .9, .26), (-5.6, 2.2, 1.3), (5.2, -2.8, .7))):
    rock(g, (x, y, hill_z(x, y)+.08*s), (s*.62, s*.50, s*.52), 3, 50+i)
obj("FG_rocks", g, MT['rock'], FG, smooth=False, box=1.1)
g = Geo()
for i in range(1100):
    x, y = rng.uniform(-6, 6), rng.uniform(-5.2, 2.4)
    if y > edge_y(x) or (rng.random() < .5 and math.hypot(x, y) < .8): continue
    s = .014+.075*rng.random()**4; rock(g, (x, y, hill_z(x, y)+s*.15), (s, s*.8, s*.8), 1, 900+i)
obj("FG_pebbles", g, MT['rock'], FG, smooth=False, box=.5)
def tuft(g, x, y, r_, h_, n, z=None, w=.006, spread=1.):
    z0 = hill_z(x, y) if z is None else z
    for _ in range(n):
        a = rng.uniform(0, 6.283); lean = rng.uniform(.1, 1)*spread; hh = h_*rng.uniform(.5, 1)*(1-.35*lean); d = V(math.cos(a), math.sin(a), 0)
        p0 = V(x, y, z0-.01)+d*r_*.18*rng.random(); p1 = p0+d*r_*lean*.45+Up*hh*.6+rng.normal(0, .02, 3)*h_; p2 = p0+d*r_*lean+Up*hh+rng.normal(0, .05, 3)*h_; s = unit(np.cross(d, Up)+.4*rng.normal(size=3))*w
        g.add([p0-s, p0+s, p1+s*.8, p1-s*.8, p2], [[0, 1, 2, 3], [3, 2, 4]])
        for q_ in range(2):                                             # side twigs
            m_ = p1+(p2-p1)*rng.random(); e_ = m_+(d*rng.uniform(-.3, .6)+Up*.5+rng.normal(0, .5, 3))*h_*.28; g.add([m_-s*.7, m_+s*.7, e_], [[0, 1, 2]])
g, g2 = Geo(), Geo()
for x, y, r_, h_, n in ((-2.0, -2.7, .36, .42, 330), (-1.55, -2.95, .24, .28, 150), (2.95, -1.55, .30, .33, 260), (1.75, -3.2, .17, .15, 120), (-3.6, .6, .35, .32, 200), (3.9, -2.5, .3, .3, 160), (-4.3, -.8, .4, .4, 180)):
    tuft(g, x, y, r_, h_, n, w=.0055)
for x, y, r_, h_, n in ((-1.35, 1.6, .22, .25, 130), (-2.4, .9, .24, .22, 130), (-.8, 1.9, .15, .16, 70), (1.2, .8, .12, .12, 60), (1.5, -.9, .10, .10, 50), (-2.9, -.4, .14, .14, 60), (2.3, .3, .13, .13, 60)):
    tuft(g2, x, y, r_, h_, n, w=.0045, spread=.8)
obj("FG_shrubs", g, MT['shrub'], FG, smooth=False); obj("FG_dry_grass", g2, MT['grass'], FG, smooth=False)


# ------------------------------------------------------------------- midground
A_, BD = Geo(), Geo()                                                   # adobe / dark openings
def box(g, c, sx, sy, z0, z1, a, taper=0., top=True):
    k = 1-taper; b = [(-sx, -sy), (sx, -sy), (sx, sy), (-sx, sy)]
    v = [(*yaw(V(x, y), a), z0) for x, y in b]+[(*yaw(V(x*k, y*k), a), z1) for x, y in b]; v = [(p[0]+c[0], p[1]+c[1], p[2]) for p in v]
    f = [[0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]+([[4, 5, 6, 7]] if top else []); g.add(v, f)
def opening(c, a, sx, sy, face, u, z, w, h_, arch=False):
    """Dark quad just proud of a wall. face 0:-y 1:+x 3:-x in local space."""
    n = {0: (0, -1), 1: (1, 0), 3: (-1, 0)}[face]; t_ = {0: (1, 0), 1: (0, 1), 3: (0, -1)}[face]; d = (sy if face == 0 else sx)+.04
    pts = [(-w, 0), (w, 0), (w, h_)]+([(w*.72, h_+w*.7), (0, h_+w*1.25), (-w*.72, h_+w*.7)] if arch else [])+[(-w, h_)]
    v = []
    for q_, zz in pts: xy = yaw(V(n[0]*d+t_[0]*(u+q_), n[1]*d+t_[1]*(u+q_)), a); v.append((xy[0]+c[0], xy[1]+c[1], z+zz))
    BD.add(v, [list(range(len(v)))])
def merlons(p, q_, z, th_, step=.9):
    d = q_-p; L = np.linalg.norm(d); a = math.atan2(d[1], d[0]); n = max(1, int(L/step))
    for i in range(n): c = p+d*(i+.5)/n; box(A_, c, step*.29, th_, z, z+.48, a, .25)
def tower(c, s, h_, a):
    box(A_, c, s, s, VALLEY_Z-1, VALLEY_Z+h_, a, .10); s2 = s*.93; box(A_, c, s2, s2, VALLEY_Z+h_-.02, VALLEY_Z+h_+.2, a)
    cs = [np.asarray(c)+yaw(V(x*s2*.92, y*s2*.92), a) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    for i in range(4): merlons(cs[i], cs[(i+1) % 4], VALLEY_Z+h_+.2, .13, .75)
    for f in (0, 1, 3):
        for u in (-.35, .35): opening(c, a, s*.925, s*.925, f, u*s, VALLEY_Z+h_*.76, .12, .42, True)
def D2(X, D): return V(X, D+CAM.y)                                       # ground point given camera depth
POLY = [D2(15, 141), D2(68, 206), D2(52, 430), D2(-98, 430), D2(-72, 232)]
WALLH = 4.2
for i in range(5):
    p, q_ = POLY[i], POLY[(i+1) % 5]; d = q_-p; L = np.linalg.norm(d); a = math.atan2(d[1], d[0]); n = max(2, round(L/19))
    box(A_, (p+q_)/2, L/2, .8, VALLEY_Z-1, VALLEY_Z+WALLH, a, 0)
    if i in (0, 1, 4): nrm = unit(V(d[1], -d[0])); merlons(p+nrm*.65, q_+nrm*.65, VALLEY_Z+WALLH, .14, .9 if i != 1 else 1.4)
    for k in range(n):
        tower(p+d*k/n, 1.75 if k else 2.1, 6.1 if k else 6.9, a)
p, q_ = POLY[0], POLY[1]; d = unit(q_-p); a = math.atan2(d[1], d[0]); gc = p+d*41  # gatehouse
for s in (-1, 1): tower(gc+d*s*3.7, 1.8, 7.4, a)
box(A_, gc, 2.4, 2.1, VALLEY_Z-1, VALLEY_Z+5.7, a); merlons(gc-d*2.2+V(d[1], -d[0])*1.9, gc+d*2.2+V(d[1], -d[0])*1.9, VALLEY_Z+5.7, .14)
opening(gc, a, 2.4, 2.1, 0, 0, VALLEY_Z, 1.05, 2.5, True)

def inside(p, m=3.6):
    for i in range(5):
        a_, b_ = POLY[i], POLY[(i+1) % 5]; d = unit(b_-a_)
        if d[0]*(p[1]-a_[1])-d[1]*(p[0]-a_[0]) < m: return False
    return True
DOMES = [(D2(9.5, 300), 6.6, 4.6, 3.3), (D2(39, 262), 3.4, 3.2, 2.45), (D2(-30, 290), 2.4, 2.8, 1.6), (D2(50, 300), 2.3, 2.8, 1.5), (D2(28, 236), 2.1, 2.6, 1.35), (D2(31, 330), 2.2, 2.8, 1.5), (D2(60, 262), 2., 2.6, 1.3)]
def house(c, sx, sy, h_, a, detail):
    z = VALLEY_Z; box(A_, c, sx, sy, z-1, z+h_, a, .03, False); k = .97
    o = [(-sx*k, -sy*k), (sx*k, -sy*k), (sx*k, sy*k), (-sx*k, sy*k)]; w_ = .2; I = [(-sx*k+w_, -sy*k+w_), (sx*k-w_, -sy*k+w_), (sx*k-w_, sy*k-w_), (-sx*k+w_, sy*k-w_)]
    v = [(*(yaw(V(*p_), a)+c), z+h_) for p_ in o]+[(*(yaw(V(*p_), a)+c), z+h_) for p_ in I]+[(*(yaw(V(*p_), a)+c), z+h_-.32) for p_ in I]
    f = [[i, (i+1) % 4, 4+(i+1) % 4, 4+i] for i in range(4)]+[[4+i, 4+(i+1) % 4, 8+(i+1) % 4, 8+i] for i in range(4)]+[[8, 9, 10, 11]]; A_.add(v, f)
    for fc, s in ((0, sx), (1, sy), (3, sy)):
        n = max(1, int(s/.85)) if detail else 1+int(rng.random()*2)
        for i in range(n): opening(c, a, sx*.985, sy*.985, fc, (i+.5)/n*2*s*.8-s*.8, z+h_*.56, .13, .36, rng.random() < .4)
    if detail: opening(c, a, sx, sy, 0, rng.uniform(-.5, .5)*sx, z, .30, 1.05, True)
cnt = 0
for gy in np.arange(146, 428, 6.1):
    for gx in np.arange(-105, 75, 5.5):
        c = D2(gx+rng.uniform(-.9, .9), gy+rng.uniform(-1, 1))
        if not inside(c) or any(np.linalg.norm(c-dc) < r_*1.2+2.6 for dc, r_, _, _ in DOMES) or rng.random() < .10: continue
        sx, sy = rng.uniform(1.6, 2.6), rng.uniform(1.5, 2.5); h_ = rng.uniform(1.9, 3.5); a = .25+rng.normal(0, .12)
        house(c, sx, sy, h_, a, False); cnt += 1
        if rng.random() < .33: box(A_, c+yaw(V(sx*.35, sy*.3), a), sx*.5, sy*.5, VALLEY_Z+h_-.4, VALLEY_Z+h_+rng.uniform(.9, 1.5), a, .03)
VIL = []
for D in np.arange(70, 128, 5.2):                                       # village outside the gate
    for X in np.arange(10, 50, 5.2):
        x, y = X+rng.uniform(-1, 1), D+rng.uniform(-1, 1)
        if x < 13+(D-70)*.10 or y > 98+(x-13)*.9 or rng.random() < .16: continue
        VIL.append(D2(x, y)); house(D2(x, y), rng.uniform(1.6, 2.5), rng.uniform(1.5, 2.3), rng.uniform(1.9, 3.3), .30+rng.normal(0, .15), True)
dm, tb = Geo(), Geo()                                                   # domes
for c, s, h_, r_ in DOMES:
    a = .3; box(A_, c, s, s, VALLEY_Z-1, VALLEY_Z+h_, a, .01)
    for fc in (0, 3): opening(c, a, s, s, fc, 0, VALLEY_Z+.5, s*.24, h_*.45, True); [opening(c, a, s, s, fc, u*s, VALLEY_Z+.5, s*.13, h_*.35, True) for u in (-.62, .62)]
    zb = VALLEY_Z+h_; prof = [(1.02, 0), (1.02, .30)]
    tb.tube([(*c, zb+.30*r_), (*c, zb+.42*r_)], [r_*1.03]*2, 24, up=(1, 0, 0), cap=False)
    dm.tube([(*c, zb+q_*r_) for q_ in (0, .3, .42, .7, .95, 1.17, 1.33, 1.43, 1.47, 1.72)], [r_*k for k in (1.02, 1.02, 1.0, .985, .87, .66, .42, .20, .035, .006)], 24, up=(1, 0, 0), us=4, vs=.2)
obj("MG_city_adobe", A_, MT['adobe'], MG, smooth=False, box=5.); obj("MG_city_openings", BD, MT['dark'], MG, smooth=False)
obj("MG_domes", dm, MT['dome'], MG); obj("MG_dome_tile_bands", tb, MT['tile'], MG)
# valley floor
def valley_z(x, y): return VALLEY_Z + .5*nz(x, y, .02, 4)*sstep(60, 20, abs(y-60)) - .02
vx = np.linspace(-1, 1, 60); vx = np.sign(vx)*np.abs(vx)**1.7*900; vy = 2+np.linspace(0, 1, 50)**2.0*1000
g = Geo(); P = np.array([[(x, y, valley_z(x, y)) for x in vx] for y in vy]); g.grid(P, P[..., :2]/37.); obj("MG_valley_floor", g, MT['valley'], MG)
# palms
fg_, tg = Geo(), Geo()
def palm(x, y, h_, lod):
    z = VALLEY_Z; lean = rng.normal(0, .06, 2); topp = V(x+lean[0]*h_, y+lean[1]*h_, z+h_)
    tg.tube(cr([(x, y, z-.3), (x+lean[0]*h_*.3, y+lean[1]*h_*.3, z+h_*.5), topp], 4 if lod else 6), np.linspace(.17, .11, 4 if lod else 6), 5 if lod else 8, up=(1, 0, 0), vs=.4)
    n, m = (11, 4) if lod else (26, 7); L = rng.uniform(1.6, 2.15)
    for i in range(n):
        a = i*2.399+rng.normal(0, .15); el = 1.15-1.55*(i/n)+rng.normal(0, .1); d = V(math.cos(a), math.sin(a), 0); s = np.cross(d, Up); P = np.zeros((m, 3, 3))
        for j, t_ in enumerate(np.linspace(0, 1, m)):
            c = topp+(d*math.cos(el)*t_+Up*(math.sin(el)*t_-.75*t_*t_*(.6+.4*math.cos(el))))*L; w_ = .40
            P[j] = [c-s*w_-Up*.20*w_, c, c+s*w_-Up*.20*w_]
        fg_.grid(P, np.stack(np.meshgrid([0, .5, 1], np.linspace(0, 1, m)), -1))
for X, D in ((14, 84), (19, 96), (9, 101), (40, 76), (44, 73), (37, 71), (30, 88), (4, 112), (22, 108), (-1, 124), (10, 118), (-14, 128), (-28, 140), (-24, 118), (-38, 146), (-46, 138), (-33, 122), (56, 100), (60, 134), (66, 150), (-9, 110), (17, 122), (-52, 160), (58, 116), (70, 140)):
    palm(*D2(X, D), rng.uniform(2.7, 4.3), 0)
for i in range(34):
    c = D2(rng.uniform(8, 42), rng.uniform(66, 132))
    if not inside(c, -5) and all(np.linalg.norm(c-h_) > 2.9 for h_ in VIL): palm(*c, rng.uniform(3.0, 4.8), 0)
for i in range(60):
    c = D2(rng.uniform(-46, 16), rng.uniform(92, 150))
    if not inside(c, -5): palm(*c, rng.uniform(2.8, 4.6), 0)
for i in range(460):
    r_ = rng.random()
    if r_ < .45: X, D = rng.uniform(-170, -50), rng.uniform(150, 420)
    elif r_ < .80: X, D = rng.uniform(75, 170), rng.uniform(190, 460)
    else: X, D = rng.uniform(-120, 90), rng.uniform(150, 420)
    c = D2(X, D)
    if r_ >= .80 and (not inside(c, 2) or any(np.linalg.norm(c-dc) < q_+3 for dc, q_, _, _ in DOMES)): continue
    if r_ < .80 and inside(c, -7): continue
    palm(*c, rng.uniform(2.6, 4.2), 1)
obj("MG_palm_fronds", fg_, MT['frond'], MG); obj("MG_palm_trunks", tg, MT['trunk'], MG)


# ------------------------------------------------------------------ background
def ridge(name, D, base, amp, freq, seed, m, mesa=(), depth=160):
    n = 240; X = np.linspace(-2.2*D, 2.2*D, n); prof = np.array([base+amp*(noise.fractal((x*freq/D, seed, 0), 1., 2., 5)+.25) for x in X])
    for x0, w_, h_ in mesa: prof = np.maximum(prof, h_*(1-sstep(w_*.6, w_, np.abs(X-x0*D)))*(1+.06*np.array([noise.noise((x*.05, seed, 1)) for x in X])))
    s = [(0, 0), (.25, .22), (.5, .52), (.72, .72), (.80, .96), (1, 1.)]; P = np.zeros((len(s), n, 3))
    for i, (a, b) in enumerate(s):
        for j in range(n): P[i, j] = (X[j], D+CAM.y-depth*(1-a)*(.8+.5*noise.noise((X[j]*.02, seed+i*.4, 2))), VALLEY_Z-2+(max(prof[j], 1)+2)*b)
    g = Geo(); g.grid(P, P[..., [0, 2]]/45.); obj(name, g, m, BG)
ridge("BG_hills_near", 640, 10, 12, 7, 11., MT['hill_n'], ((-.355, .13, 31), (.40, .17, 27)))
ridge("BG_hills_far", 1000, 20, 18, 9, 23., MT['hill_f'], ())
SD = 1400.; f_px = 50/36*2576; w_ = 2576/f_px*SD; hh = 700/f_px*SD       # sky card keeps the reference perspective
x0, x1, y0, y1 = CAM.x-4.5*w_, CAM.x+4.5*w_, CAM.z-120, CAM.z+hh*2.6
uf = lambda x: (x-CAM.x)/w_+.5; vf = lambda z: (z-CAM.z)/hh
g = Geo(); n = 25; P = np.array([[(x, SD+CAM.y, z) for x in np.linspace(x0, x1, n)] for z in (y0, y1)]); U = np.array([[(uf(p[0]), max(vf(p[2]), .0)) for p in r_] for r_ in P])
P = np.array([P[0], [(p[0], p[1], CAM.z) for p in P[0]], P[1]]); U = np.array([U[0]*V(1, 0)+V(0, .002), U[0]*V(1, 0)+V(0, .002), U[1]])
g.grid(P, U); obj("BG_sky_card", g, MT['sky'], BG)
for i, (D, W, h_, x, o) in enumerate(((560, 1500, 42, 40, 0), (330, 800, 24, 20, .3), (215, 420, 15, -10, .6), (130, 260, 6.5, 5, .15), (62, 130, 7, -4, .5))):
    y = D+CAM.y; g = Geo(); u0 = 0.
    g.quad((x-W/2, y, VALLEY_Z-.2), (x+W/2, y, VALLEY_Z-.2), (x+W/2, y, VALLEY_Z+h_), (x-W/2, y, VALLEY_Z+h_), ((0, 0), (1, 0), (1, 1), (0, 1)) if i % 2 else ((1, 0), (0, 0), (0, 1), (1, 1)))
    obj(f"BG_haze_{i+1}", g, MT['haze'], BG if i < 2 else MG).visible_shadow = False


# ------------------------------------------------------------ lighting / camera
def light(name, kind, d, col, e, **kw):
    L = bpy.data.lights.new(name, kind); L.color = col; L.energy = e
    for k_, v_ in kw.items(): setattr(L, k_, v_)
    o = bpy.data.objects.new(name, L); o.rotation_euler = Vector(d).to_track_quat('-Z', 'Y').to_euler(); COLL["LIGHTING_CAM"].objects.link(o); return o
light("LIGHT_key_sun", 'SUN', (-.80, .52, -.42), (1, .82, .60), 3.6, angle=.03).location = (6, -4, 5)
light("LIGHT_rim_sun", 'SUN', (-.62, -.72, -.30), (1, .72, .42), 2.6, angle=.03).location = (6, 6, 4)
o = light("LIGHT_fill_sky", 'SUN', (.55, .65, -.55), (.62, .70, .86), .55, angle=.5); o.location = (-5, -6, 5); o.data.use_shadow = False
wd = bpy.data.worlds.new("World_ambient"); scene.world = wd; wd.use_nodes = True
wd.node_tree.nodes["Background"].inputs[0].default_value = (.50, .47, .46, 1); wd.node_tree.nodes["Background"].inputs[1].default_value = .55
def camera(name, loc, tgt=None, lens=50):
    c = bpy.data.cameras.new(name); c.lens = lens; c.sensor_width = 36; c.clip_start, c.clip_end = .1, 3000
    o = bpy.data.objects.new(name, c); o.location = loc
    o.rotation_euler = (Vector(tgt)-Vector(loc)).to_track_quat('-Z', 'Y').to_euler() if tgt is not None else (math.pi/2, 0, 0)
    COLL["LIGHTING_CAM"].objects.link(o); return o
rig = bpy.data.objects.new("CAM_rig", None); COLL["LIGHTING_CAM"].objects.link(rig)
cam = camera("CAM_main_16x9", CAM); cam.parent = rig
cam.data.shift_y = -(724.5-700)/2576                                    # horizon sits where the reference has it
cam3 = camera("CAM_preview_3qtr", (4.3, -5.6, 1.75), (.0, 0, 1.36), 40)
scene.camera = cam

# reference empty, never rendered or exported
im = bpy.data.images.load(os.path.join(REF, ANCHOR)); e = bpy.data.objects.new("REF_anchor_pose", None); e.empty_display_type = 'IMAGE'; e.data = im
e.empty_display_size = 5.72; e.location = (CAM.x, .8, CAM.z-.05); e.rotation_euler = (math.pi/2, 0, 0); e.hide_render = True; COLL["REF_EMPTIES"].objects.link(e); e.hide_set(True); COLL["REF_EMPTIES"].hide_render = True


# ------------------------------------------------------------------- animation
print("[build] animation", round(time.time()-T0, 1))
def push(idb, clip):
    ad = idb.animation_data; act, slot = ad.action, ad.action_slot; act.name = f"{clip}__{idb.name}"
    tr = ad.nla_tracks.new(); tr.name = clip; st = tr.strips.new(clip, 0, act)
    if slot is not None and st.action_slot is None: st.action_slot = slot
    ad.action = None
def morph(ob, clip, keys, cycles, step=10):
    """keys: {name: (delta, phase)}; value = sin(2*pi*cycles*t + phase) - loops seamlessly."""
    n = len(ob.data.vertices); co = np.empty(n*3, np.float32); ob.data.vertices.foreach_get("co", co); ob.shape_key_add(name="Basis", from_mix=False)
    for k_, (dl, ph) in keys.items():
        kb = ob.shape_key_add(name=k_, from_mix=False); kb.slider_min = -1.; kb.data.foreach_set("co", (co+dl.astype(np.float32).ravel()).astype(np.float32))
        for fr in range(0, LOOP+1, step): kb.value = math.sin(2*math.pi*cycles[k_]*fr/LOOP+ph); kb.keyframe_insert("value", frame=fr)
        kb.value = 0
    push(ob.data.shape_keys, clip)
def field_breath(p):
    ax = B(0, 0, 0); d = p-ax; d[:, 2] = 0; r = np.linalg.norm(d, axis=1); z = p[:, 2]
    w = sstep(1.66, 1.92, z)*(1-sstep(.34, .55, r)); out = d/(r[:, None]+1e-6)*(w*(1-sstep(2.12, 2.2, z))*.0055)[:, None]; out[:, 2] = w*.0075; return out
def field_nod(p):
    q_ = yaw(p, -HORSE_YAW); w = sstep(.42, .95, q_[:, 0])*sstep(1.15, 1.6, q_[:, 2]+.35*(q_[:, 0]-.42)); a = math.radians(2.2)*w; x, z = q_[:, 0]-.45, q_[:, 2]-1.38
    n = q_.copy(); n[:, 0] = .45+x*np.cos(a)+z*np.sin(a); n[:, 2] = 1.38-x*np.sin(a)+z*np.cos(a); return yaw(n, HORSE_YAW)-p
for o in COLL[HERO].objects:
    if o.type != 'MESH' or o in (cape[0], tailc[0], tail): continue
    n = len(o.data.vertices); p = np.empty(n*3, np.float32); o.data.vertices.foreach_get("co", p); p = p.reshape(-1, 3).astype(float); ks, cy = {}, {}
    for k_, fn, c_, ph in (("breath", field_breath, 2, 0.), ("nod", field_nod, 1, .6)):
        dl = fn(p)
        if np.abs(dl).max() > 5e-4: ks[k_] = (dl, ph); cy[k_] = c_
    if ks: morph(o, "hero_idle", ks, cy)
for ob, a_, b_ in (cape, tailc): morph(ob, "cape_sway", {"wave_a": (a_, 0.), "wave_b": (b_, -math.pi/2)}, {"wave_a": 3, "wave_b": 3}, 5)
n = len(tail.data.vertices); p = np.empty(n*3, np.float32); tail.data.vertices.foreach_get("co", p); p = p.reshape(-1, 3)
w = (sstep(1.38, .3, p[:, 2])**1.3)[:, None]; ph = (1.38-p[:, 2:3])*3.2; dr = H((0, 1, 0))*.055+H((1, 0, 0))*.035
morph(tail, "tail_sway", {"wave_a": (w*np.cos(ph)*dr, 0.), "wave_b": (w*np.sin(ph)*dr, -math.pi/2)}, {"wave_a": 2, "wave_b": 2}, 5)
for fr in range(0, LOOP+1, 10):
    a = 2*math.pi*fr/LOOP; rig.location = (.10*math.sin(a), 0, .02*math.sin(2*a)); rig.keyframe_insert("location", frame=fr)
rig.location = (0, 0, 0); push(rig, "camera_drift")
scene.frame_set(0)


# -------------------------------------------------------- stats, manifest, save
stats = {}
for c in COLL.values():
    ms = [o for o in c.objects if o.type == 'MESH']
    stats[c.name] = dict(objects=len(c.objects), meshes=len(ms), polygons=sum(len(o.data.polygons) for o in ms),
                         triangles=sum(sum(len(p.vertices)-2 for p in o.data.polygons) for o in ms), vertices=sum(len(o.data.vertices) for o in ms))
NOTES = {
    "Gemini_Generated_Image.jpeg": ("standing, bow lowered across the lap (ANCHOR)", "black horse; black turban; mail + brown tunic; no quiver or sword"),
    "Gemini_Generated_Image (1).jpeg": ("walking, arrow nocked and bow low", "bay horse; spiked helmet under turban; lamellar; quiver; citadel, no large dome"),
    "Gemini_Generated_Image (2).jpeg": ("close-up, full draw towards the right, horse facing left", "bay horse; lamellar; sword; hilltop citadel"),
    "Gemini_Generated_Image (3).jpeg": ("galloping, full draw", "dark brown horse; lamellar; quiver; minaret + dome"),
    "Gemini_Generated_Image (4).jpeg": ("rearing, bow raised", "black horse; mail; sword; cooler palette, fires in the city"),
    "Gemini_Generated_Image (5).jpeg": ("portrait 3/4 right", "helmet with nasal + mail aventail"),
    "Gemini_Generated_Image (6).jpeg": ("portrait 3/4 right", "turban + scarf, lamellar"),
    "Gemini_Generated_Image (7).jpeg": ("portrait 3/4 left", "turban + scarf, mail, crossed straps"),
    "Gemini_Generated_Image (8).jpeg": ("portrait 3/4 right", "spiked helmet, aventail, quiver and bow on the back"),
    "Gemini_Generated_Image (9).jpeg": ("portrait, frontal (FACE TEXTURE)", "turban + scarf, mail"),
}
files = []
for fn in sorted(os.listdir(REF)):
    if not fn.lower().endswith((".jpeg", ".jpg", ".png")): continue
    a = load_ref(fn); h_, w_ = a.shape[:2]; px = a[::24, ::24].reshape(-1, 3); c = px[np.linspace(0, len(px)-1, 6).astype(int)]
    c = px[np.argsort(px.sum(1))][np.linspace(0, len(px)-1, 6).astype(int)]
    for _ in range(12):                                                 # k-means palette
        l = np.argmin(((px[:, None]-c[None])**2).sum(-1), 1); c = np.array([px[l == i].mean(0) if (l == i).any() else c[i] for i in range(6)])
    share = np.bincount(l, minlength=6)/len(px); note = NOTES.get(fn, ("", ""))
    files.append(dict(file=fn, resolution=[w_, h_], orientation="landscape_16x9" if w_ > h_ else "portrait_3x4", pose=note[0], details=note[1],
                      palette=[dict(hex="#%02x%02x%02x" % tuple(int(round(v_*255)) for v_ in c[i]), share=round(float(share[i]), 3)) for i in np.argsort(-share)]))
manifest = dict(
    reference_folder=REF, file_count=len(files), anchor_pose=ANCHOR, face_texture_source=FACE_REF, files=files,
    subject="Bearded mounted archer, black turban, scarf and wind-blown cape, recurve bow, on a horse above a walled desert city",
    composition=dict(aspect="16:9", hero="left-centre, about 84% of frame height, facing right", horizon="48% from the top",
                     layers=dict(foreground="rocky hilltop, shrubs, pebbles", hero="rider and horse", midground="walled adobe city, domes, palms, mist", background="mesas and desert hills", sky="heavy grey clouds with a warm break and sun rays on the right")),
    light=dict(key="low warm sun from the right", rim="warm, from behind right", fill="cool overcast from the left"), mood="calm, epic, dusty golden hour",
    decisions=["Standing pose used as the anchor: it suits an idle loop best", "Black horse, mail and tunic, no sword or quiver, following the anchor; other outfits not mixed in"],
    ambiguous=["Horse colour differs: black (anchor, 4), dark brown (3), bay (1, 2)", "Headgear differs: turban or spiked helmet", "City layout differs in every image", "The far side of rider and horse is never shown, so it is inferred", "Sky behind the hero is hidden and was filled in"],
    animation_clips=dict(hero_idle="breathing + horse head nod (morphs)", cape_sway="cape and scarf (morphs)", tail_sway="tail (morphs)", camera_drift="CAM_rig translation"), loop_seconds=LOOP/FPS,
    threejs=dict(toneMapping="NoToneMapping", outputColorSpace="SRGBColorSpace", ambient="World light is not part of glTF: add HemisphereLight or an environment map", camera="CAM_main_16x9"),
    stats=stats)
with open(os.path.join(HERE, "manifest_ref.json"), "w", encoding="utf-8") as fh: json.dump(manifest, fh, indent=2, ensure_ascii=False)

R = scene.render; R.engine = 'BLENDER_EEVEE'; R.resolution_x, R.resolution_y = 1920, 1080; R.resolution_percentage = 50 if QUICK else 100
R.image_settings.file_format = 'PNG'; scene.view_settings.view_transform = 'Standard'; scene.view_settings.look = 'None'
scene.eevee.taa_render_samples = 32
try: scene.eevee.use_raytracing = False
except AttributeError: pass
blend = os.path.join(HERE, "scene_base.blend")
bpy.context.preferences.filepaths.save_version = 0
bpy.ops.wm.save_as_mainfile(filepath=blend); bpy.ops.file.make_paths_relative(); bpy.ops.wm.save_mainfile()

print("[build] export glb", round(time.time()-T0, 1))
for o in bpy.data.objects: o.select_set(False)
for c in COLL.values():
    if c.name == "REF_EMPTIES": continue
    for o in c.objects:
        if o is not cam3: o.select_set(True)
glb = os.path.join(EXP, "wallpaper_base.glb")
bpy.ops.export_scene.gltf(filepath=glb, export_format='GLB', use_selection=True, export_yup=True, export_apply=False, export_cameras=True, export_lights=True,
                          export_import_convert_lighting_mode='COMPAT', export_image_format='AUTO', export_animations=True, export_animation_mode='NLA_TRACKS',
                          export_morph=True, export_morph_normal=True, export_morph_tangent=False, export_force_sampling=True, export_frame_step=2, export_extras=False)

print("[build] previews", round(time.time()-T0, 1))
def shot(name, c): scene.camera = c; R.filepath = os.path.join(PREV, name); bpy.ops.render.render(write_still=True)
shot("preview_front.png", cam); shot("preview_3qtr.png", cam3)
dm_ = bpy.data.materials.new("tmp_depth"); dm_.use_nodes = True; nt = dm_.node_tree; nt.nodes.clear()   # log depth: white = near
cd = nt.nodes.new("ShaderNodeCameraData"); lg = nt.nodes.new("ShaderNodeMath"); lg.operation = 'LOGARITHM'; lg.inputs[1].default_value = 10
mr = nt.nodes.new("ShaderNodeMapRange"); em = nt.nodes.new("ShaderNodeEmission"); ou = nt.nodes.new("ShaderNodeOutputMaterial")
for i, v_ in ((1, math.log10(4)), (2, math.log10(1400)), (3, 1.), (4, 0.)): mr.inputs[i].default_value = v_
nt.links.new(cd.outputs["View Z Depth"], lg.inputs[0]); nt.links.new(lg.outputs[0], mr.inputs[0]); nt.links.new(mr.outputs[0], em.inputs[0]); nt.links.new(em.outputs[0], ou.inputs[0])
scene.view_layers[0].material_override = dm_
for o in bpy.data.objects:
    if o.name.startswith("BG_haze") or o.name == "MG_palm_fronds": o.hide_render = True
shot("preview_depth.png", cam)
print("STATS", json.dumps(stats)); print("GLB_MB", round(os.path.getsize(glb)/1e6, 2)); print("HOUSES", cnt); print("[build] DONE")
