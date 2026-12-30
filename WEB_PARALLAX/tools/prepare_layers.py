# /// script
# requires-python = ">=3.11,<3.13"
# dependencies = ["rembg[cpu]", "pymatting", "opencv-python-headless", "pillow", "numpy", "torch==2.8.0", "transformers<5", "torchvision==0.23.0"]
# [[tool.uv.index]]
# name = "cpu"
# url = "https://download.pytorch.org/whl/cpu"
# explicit = true
# [tool.uv.sources]
# torch = { index = "cpu" }
# torchvision = { index = "cpu" }
# ///
"""
Split the main reference into the parallax layers (only needed when the picture changes).
  uv run prepare_layers.py matte_full | matte_crop | depth | masks | lama | web | matte_aim | matte_raise | poses   (in this order, one per process)
matte_*: hero alpha (BiRefNet)      depth : relative depth (Depth Anything V2 small)
lama  : reference without the hero, and without the hilltop (LaMa inpainting; needs matte + depth)
Everything runs locally; models are downloaded on first use. Raw results: tools/layers/, final layers: assets/.
"""
import os, sys
import numpy as np, cv2
HERE = os.path.dirname(os.path.abspath(__file__)); L = os.path.join(HERE, "layers"); os.makedirs(L, exist_ok=True)
REF = os.path.join(HERE, "..", "..", "REFFERENSI", "Gemini_Generated_Image.jpeg")
img = cv2.imdecode(np.fromfile(REF, np.uint8), 1); h, w = img.shape[:2]
def out(n, a): cv2.imencode(".png", a)[1].tofile(os.path.join(L, n))
def inp(n): return cv2.imdecode(np.fromfile(os.path.join(L, n), np.uint8), -1)

def matte(part):
    from rembg import new_session, remove
    from PIL import Image
    ses = new_session("birefnet-general-lite")
    if part == 'full': out("matte_full.png", np.array(remove(Image.fromarray(img[..., ::-1]), session=ses, only_mask=True))); return
    x0, x1, y0, y1 = 340, 1540, 110, 1470                       # second pass on a crop for finer edges
    crop = np.array(remove(Image.fromarray(img[y0:y1, x0:x1, ::-1].copy()), session=ses, only_mask=True))
    m = np.zeros((h, w), np.uint8); m[y0:y1, x0:x1] = crop
    out("matte_crop.png", m)
def matte_full(): matte("full")                                 # two processes: the network needs about 4 GB
def matte_crop(): matte("crop")

def depth():
    import torch
    from transformers import pipeline
    from PIL import Image
    p = pipeline("depth-estimation", model="depth-anything/Depth-Anything-V2-Small-hf")
    d = p(Image.fromarray(img[..., ::-1]))["predicted_depth"].squeeze().numpy().astype(np.float32)
    d = cv2.resize(d, (w, h), interpolation=cv2.INTER_CUBIC); d = (d-d.min())/(d.max()-d.min())
    out("depth.png", (d*65535).astype(np.uint16))

def lama():
    import torch
    f = os.path.join(torch.hub.get_dir(), "big-lama.pt"); os.makedirs(torch.hub.get_dir(), exist_ok=True)
    if not os.path.exists(f): torch.hub.download_url_to_file("https://github.com/enesmsahin/simple-lama-inpainting/releases/download/v0.1.0/big-lama.pt", f)
    m = torch.jit.load(f, map_location="cpu")
    m.eval()
    def fill(a, mask, scale):
        H, W = int(h*scale)//8*8, int(w*scale)//8*8
        s = cv2.resize(a, (W, H), interpolation=cv2.INTER_AREA); k = (cv2.resize(mask, (W, H), interpolation=cv2.INTER_AREA) > 0).astype(np.float32)
        with torch.no_grad(): r = m(torch.from_numpy(s[..., ::-1].copy()).permute(2, 0, 1)[None].float()/255, torch.from_numpy(k)[None, None])
        r = (r[0].permute(1, 2, 0).numpy()[..., ::-1]*255).clip(0, 255).astype(np.uint8); r = cv2.resize(r, (w, h), interpolation=cv2.INTER_CUBIC)
        f = cv2.GaussianBlur(cv2.dilate(mask, np.ones((3, 3), np.uint8)), (0, 0), 2)[..., None]/255.
        return (a*(1-f)+r*f).astype(np.uint8)
    hero = (inp("hero_mask.png") > 0).astype(np.uint8)*255; hill = (inp("hill_mask.png") > 0).astype(np.uint8)*255
    clean = fill(img, hero, .5); out("plate_nohero.png", clean)
    out("plate_far.png", fill(clean, hill, .5))

# ---- notes below use 2576x1449 "display" pixels; K converts to image pixels
K = w/2576.; F, HOR, CAMZ, HVAL = 50/36*2576, 700., 1.36, 17.36         # focal px, horizon row, eye height, eye above valley
def hill_line(q, hero):
    """Top edge of the hilltop per column; interpolated where the hero covers it."""
    top = np.full(w, np.nan)
    for x in range(w):
        col = (q[:, x] > .385) & ~hero[:, x]; y = h-1
        if not col[y]: continue
        gap = np.flatnonzero(~col[int(960*K):]); y = int(960*K)+gap[-1]+1 if len(gap) else int(960*K)
        if y > 0 and hero[y-1, x]: continue                        # edge hidden behind a leg
        top[x] = y
    ok = ~np.isnan(top); xs = np.arange(w); last = xs[ok].max()
    t = np.interp(xs, xs[ok], top[ok]); t[last+1:] = h+50
    return cv2.medianBlur(t.astype(np.float32)[None], 5)[0]
def masks():
    q = inp("depth.png")/65535.; m = np.maximum(inp("matte_crop.png"), 0).astype(np.float32)/255
    s = np.zeros((h, w), np.float32); p = lambda x, y: (int(x*K*16), int(y*K*16))      # the thin bow string, redrawn unbroken
    cv2.line(s, p(994, 423.5), p(1101, 357.5), .85, 2, cv2.LINE_AA, 4); m = np.maximum(m, np.clip(s, 0, 1))
    from pymatting import estimate_alpha_cf, estimate_foreground_ml
    for x0, y0, x1, y1, r in ((355, 640, 560, 1140, 13), (1040, 375, 1290, 540, 9)):   # closed-form matting for tail and mane hair
        a, b, c, d = [int(v*K) for v in (x0, y0, x1, y1)]; roi = m[b:d, a:c]; k = np.ones((r, r), np.uint8)
        tri = np.full(roi.shape, .5); tri[cv2.erode(roi, k) > .97] = 1; tri[cv2.dilate(roi, k) < .03] = 0
        al = estimate_alpha_cf(img[b:d, a:c, ::-1]/255., tri); f = np.zeros(roi.shape, np.float32); f[14:-14, 14:-14] = 1; f = cv2.GaussianBlur(f, (0, 0), 6)
        m[b:d, a:c] = roi*(1-f)+al*f
    m = np.clip((m-.04)/.93, 0, 1); a, b, c, d = 340, 110, 1540, 1470
    fg = np.zeros((h, w, 3), np.float32); fg[b:d, a:c] = estimate_foreground_ml(img[b:d, a:c]/255., m[b:d, a:c].astype(np.float64))
    out("hero_alpha.png", (m*255).astype(np.uint8)); out("hero_color.png", (fg.clip(0, 1)*255).astype(np.uint8))
    hero = cv2.dilate((m > .02).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (17, 17))) > 0; hh = hero.astype(np.uint8); cv2.circle(hh, (int(1350*K), int(682*K)), 55, 1, -1); hero = hh > 0; out("hero_mask.png", hh*255)   # circle: muzzle whiskers
    t = hill_line(q, hero); hill = (np.arange(h)[:, None] >= t[None]); np.save(os.path.join(L, "hill_line.npy"), t)
    out("hill_mask.png", cv2.dilate(hill.astype(np.uint8)*255, np.ones((15, 15), np.uint8)))
SKYLINE = [(0, 636), (80, 634), (150, 645), (205, 668), (290, 660), (360, 662), (440, 675), (500, 690), (560, 700), (1290, 700), (1700, 697), (1800, 705), (1930, 697),
           (2050, 683), (2170, 682), (2260, 692), (2310, 678), (2420, 670), (2576, 678)]        # hand-read ridge line, display pixels
ss = lambda a, b, x: (lambda t: t*t*(3-2*t))(np.clip((x-a)/(b-a), 0, 1))
def web():
    """Write the aligned full-frame layers and maps used by main.js."""
    A = os.path.join(HERE, "..", "assets"); os.makedirs(A, exist_ok=True)
    def png(n, a): cv2.imencode(".png", a.clip(0, 255).astype(np.uint8), [cv2.IMWRITE_PNG_COMPRESSION, 9])[1].tofile(os.path.join(A, n)); print(n, a.shape)
    y = np.arange(h)[:, None].astype(np.float32); far, near = inp("plate_far.png").astype(np.float32), inp("plate_nohero.png").astype(np.float32)
    # sky: everything under the ridge line is replaced by the sky colour just above it
    r = np.interp(np.arange(w)/K, *zip(*SKYLINE))*K; y0 = (r-16*K).astype(int); base = far[y0, np.arange(w)]; base = cv2.GaussianBlur(base[None], (0, 0), 25)[0]
    f = ss(-14*K, 0, y-y0[None])[..., None]; png("sky.png", far*(1-f)+base[None]*f)
    png("far_kufa.png", np.dstack([far, 255*ss(-12*K, -2*K, y-r[None])]))
    # hilltop edge: clean line softened by the picture (guided filter), hill colour bled outwards
    t = np.load(os.path.join(L, "hill_line.npy")); p = np.clip(y-t[None]+.5, 0, 1).astype(np.float32); g = cv2.cvtColor(near.astype(np.uint8), cv2.COLOR_BGR2GRAY).astype(np.float32)/255; B = lambda v: cv2.boxFilter(v, -1, (13, 13))
    mg, mp = B(g), B(p); a_ = (B(g*p)-mg*mp)/(B(g*g)-mg*mg+4e-4); gf = np.clip(B(a_)*g+B(mp-a_*mg), 0, 1); ap = np.where(np.abs(y-t[None]) < 11, np.clip((gf-.15)/.7, 0, 1), p)
    k = (cv2.erode((p > .99).astype(np.uint8), np.ones((5, 5))) > 0).astype(np.float32); bl = cv2.GaussianBlur(near*k[..., None], (0, 0), 5)/(cv2.GaussianBlur(k, (0, 0), 5)[..., None]+1e-4)
    png("fg_rocks.png", np.dstack([np.where((ap < .98)[..., None], near*ap[..., None]+bl*(1-ap[..., None]), near), ap*255]))
    al = inp("hero_alpha.png"); png("hero_rider.png", np.dstack([inp("hero_color.png"), al]))
    # inverse depth, 0 = 14 m, 255 = 6 m; relative disparity fitted to the ground plane seen from eye height
    q = inp("depth.png")/65535.; hm = inp("hero_mask.png") > 0; u = np.arange(w)[None]/K; v = y/K; sel = (v > 1230) & (v < 1400) & (u > 560) & (u < 1650) & ~hm & (y > t[None]+20)
    inv = np.broadcast_to((v-HOR)/(CAMZ*F), q.shape); c1, c0 = np.polyfit(q[sel][::50], inv[sel][::50], 1); print("depth fit error %.1f%%" % (100*np.abs(c1*q[sel]+c0-inv[sel]).mean()/inv[sel].mean())); I = np.clip(c1*q+c0, 1/14., 1/6.)
    def grown(ok):                                                  # quarter size, values spread past the layer edge so vertices never tear
        sm = lambda x: cv2.resize(x.astype(np.float32), (w//4, h//4), interpolation=cv2.INTER_AREA); m = sm(ok); x = sm(I*ok)/np.maximum(m, 1e-3); m = (m > .6).astype(np.float32); x *= m
        for _ in range(400):
            if m.all(): break
            n = cv2.blur(m, (5, 5)); e = cv2.blur(x*m, (5, 5))/np.maximum(n, 1e-6); new = (m == 0) & (n > 1e-4); x[new] = e[new]; m[new] = 1
        return 255*(cv2.resize(cv2.GaussianBlur(x, (0, 0), 1.5), (w, h), interpolation=cv2.INTER_CUBIC)-1/14.)/(1/6.-1/14.)
    png("depth_hero.png", grown(cv2.erode((al > 200).astype(np.uint8), np.ones((5, 5))))); png("depth_fg.png", grown((~hm & (y > t[None]+8)).astype(np.uint8)))
    # motion weights (PNG channels): R cape + scarf, G horse tail, B horse head
    cape = ss(735, 455, u)**1.25*ss(345, 400, v)*(1-.75*ss(560, 602, v))*(v < 603); scarf = .62*ss(745, 625, u)**1.3*(1-ss(330, 352, v)); tail = ss(740, 1110, v)**1.2*(1-ss(478, 545, u)); head = ss(1060, 1300, u)*(1-ss(660, 830, v))
    png("mask_cape.png", cv2.GaussianBlur(np.dstack([np.broadcast_to(x, q.shape) for x in (head, tail, np.maximum(cape, scarf))]).astype(np.float32), (0, 0), 3)*255)
def sharpness():
    d = os.path.dirname(REF)
    for n in sorted(os.listdir(d)):
        a = cv2.imdecode(np.fromfile(os.path.join(d, n), np.uint8), 0); print(n, a.shape[::-1], "laplacian variance %.0f" % cv2.Laplacian(a, cv2.CV_64F).var())

def pose_matte(n):
    """Raw hero alpha for another reference picture, same framing as the main one."""
    from rembg import new_session, remove
    from PIL import Image
    a = Image.open(os.path.join(os.path.dirname(REF), f"Gemini_Generated_Image ({n}).jpeg")).convert("RGB")
    out(f"pose{n}_matte.png", np.array(remove(a, session=new_session("birefnet-general-lite"), only_mask=True)))
def matte_aim(): pose_matte(3)
def matte_raise(): pose_matte(4)

def poses():
    """Extra poses (alpha + colour + motion weights), the loose arrow, and the night lights of the city."""
    from pymatting import estimate_foreground_ml
    A = os.path.join(HERE, "..", "assets"); u = np.arange(w)[None]/K; v = np.arange(h)[:, None]/K
    def png(n, a): cv2.imencode(".png", a.clip(0, 255).astype(np.uint8), [cv2.IMWRITE_PNG_COMPRESSION, 9])[1].tofile(os.path.join(A, n)); print(n, a.shape)
    def cut(n, strings, gain, box):
        a = cv2.imdecode(np.fromfile(os.path.join(os.path.dirname(REF), f"Gemini_Generated_Image ({n}).jpeg"), np.uint8), 1); m = inp(f"pose{n}_matte.png").astype(np.float32)/255; st = np.zeros((h, w), np.float32)
        for x0, y0, x1, y1 in strings: cv2.line(st, (int(x0*K*16), int(y0*K*16)), (int(x1*K*16), int(y1*K*16)), .85, 2, cv2.LINE_AA, 4)
        m = np.clip((np.maximum(m, st)-.05)/.92, 0, 1); x0, y0, x1, y1 = [int(q*K) for q in box]; f = np.zeros((h, w, 3), np.float32)
        f[y0:y1, x0:x1] = estimate_foreground_ml(a[y0:y1, x0:x1]/255., m[y0:y1, x0:x1].astype(np.float64)); return (f*np.array(gain, np.float32)).clip(0, 1)*255, m*255
    def mask(n, head, tail, cape): png(n, cv2.GaussianBlur(np.dstack([np.broadcast_to(x, (h, w)) for x in (head, tail, cape)]).astype(np.float32), (0, 0), 3)*255)
    c, a = cut(4, ((685, 126, 552, 296), (497, 360, 420, 455)), (.90, .99, 1.07), (170, 40, 1300, 1370)); png("pose_raise.png", np.dstack([c, a]))
    mask("mask_raise.png", ss(950, 1130, u)*(1-ss(620, 760, v)), ss(440, 260, u)*ss(880, 1000, v), ss(600, 310, u)**1.25*ss(522, 570, v)*(1-.75*ss(690, 745, v))*(v < 752))
    c, a = cut(3, ((1131, 104, 978, 284), (989, 448, 1030, 516)), (.97, .98, 1.), (215, 40, 1380, 1370))
    # the arrow lies on one straight line: lift it into its own layer, close the gap behind it
    line = 333+(u-945)*.093; half = np.where(u < 1010, 12., np.where(u > 1298, 9., 4.5)); d = np.abs(v-line); inside = (u > 944) & (u < 1337)
    png("arrow.png", np.dstack([c, a*np.clip(half-d+.5, 0, 1)*inside]))
    band = inside & (d < half+3); free = band & (((u > 1036) & (u < 1236)) | (u > 1284)); a = np.where(free, 0, a)
    c = cv2.inpaint(c.astype(np.uint8), (band & ~free).astype(np.uint8), 5, cv2.INPAINT_TELEA); png("pose_aim.png", np.dstack([c, a]))
    mask("mask_aim.png", ss(1060, 1250, u)*(1-ss(780, 900, v))*ss(470, 540, v), ss(540, 330, u)*ss(735, 800, v)*(v < 1010), ss(745, 430, u)**1.25*ss(430, 480, v)*(1-.75*ss(620, 690, v))*(v < 694))
    # windows: small dark openings in the adobe become lamps.  B glow, G flicker phase, R core
    f = inp("plate_far.png"); g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY); hsv = cv2.cvtColor(f, cv2.COLOR_BGR2HSV); bh = cv2.morphologyEx(g, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13)))
    green = cv2.blur((hsv[..., 0] > 22).astype(np.float32), (25, 25)); ok = (bh > 24) & (green < .20) & (v > 800) & (np.arange(h)[:, None] < np.load(os.path.join(L, "hill_line.npy"))[None]-6)
    n, lab, st, cen = cv2.connectedComponentsWithStats(ok.astype(np.uint8), connectivity=4); r = np.random.default_rng(3); core = np.zeros((h, w), np.float32); ph = np.zeros((h, w), np.float32); k_ = 0
    for i in range(1, n):
        x, y, bw, bhh, ar = st[i]
        if not (7 <= ar <= 170 and bw <= 15 and 3 <= bhh <= 24 and ar > .45*bw*bhh) or r.random() > .62: continue
        core[lab == i] = r.uniform(.55, 1); cv2.circle(ph, (int(cen[i][0]), int(cen[i][1])), 26, float(r.random()), -1); k_ += 1
    for x, y in ((1942, 1082), (1996, 1080), (1665, 1130), (1900, 965), (2020, 960)): cv2.circle(core, (int(x*K), int(y*K)), 4, 1., -1, cv2.LINE_AA)
    glow = np.clip(cv2.GaussianBlur(core, (0, 0), 7)*5+cv2.GaussianBlur(core, (0, 0), 26)*9, 0, 1); png("city_lights.png", np.dstack([glow, ph, cv2.GaussianBlur(core, (0, 0), 1)*1.2])*255); print("lamps", k_)

for a in sys.argv[1:]: globals()[a](); print(a, "ok")
