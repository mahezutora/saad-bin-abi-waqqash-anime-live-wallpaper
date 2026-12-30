# /// script
# requires-python = ">=3.11,<3.13"
# dependencies = ["pymatting", "opencv-python-headless", "numpy"]
# ///
"""
Cut the repainted anime pictures into the wallpaper layers.   python anime_layers.py WORKDIR retouch | heroes | scenery
retouch cleans far_lowres.png / ground_lowres.png into *_clean.png, which then go through an upscaler to become far.png and ground.png.
WORKDIR holds idle.png raise.png aim.png (1024x1176, flat light background, optional NAME_face.npz),
far.png and ground.png (2688x1512), fire.png water.png (on black). Motion masks and depth maps are those of the original picture.
"""
import os, sys
import numpy as np, cv2
HERE = os.path.dirname(os.path.abspath(__file__)); A = os.path.join(HERE, "..", "assets"); L = os.path.join(HERE, "layers"); w, h = 2688, 1512; K = w/2576.
BOX = {"idle": (330, 90, 1530, 1470), "raise": (170, 30, 1370, 1410), "aim": (220, 30, 1420, 1410)}
OUT = {"idle": "hero_rider.png", "raise": "pose_raise.png", "aim": "pose_aim.png"}
TAIL = {"idle": [(360, 820), (548, 820), (560, 1010), (548, 1130), (500, 1350), (360, 1350)], "raise": [(180, 1000), (462, 940), (462, 1110), (400, 1330), (180, 1350)], "aim": [(240, 1000), (480, 1000), (522, 1080), (520, 1240), (240, 1250)]}
rd = lambda p: cv2.imdecode(np.fromfile(p, np.uint8), -1)
def png(n, a): cv2.imencode(".png", a.clip(0, 255).astype(np.uint8), [cv2.IMWRITE_PNG_COMPRESSION, 9])[1].tofile(os.path.join(A, n)); print(n, a.shape, flush=True)
ss = lambda a, b, x: (lambda t: t*t*(3-2*t))(np.clip((x-a)/(b-a), 0, 1))

def poly(shape, pts, soft=0):
    m = np.zeros(shape[:2], np.float32); cv2.fillPoly(m, [np.round(np.array(pts)*8).astype(np.int32)], 1., cv2.LINE_AA, 3); return cv2.GaussianBlur(m, (0, 0), soft) if soft else m

def retouch(work):
    far = rd(os.path.join(work, "far_lowres.png"))[..., :3]; m = np.zeros(far.shape[:2], np.uint8)                         # stray light streaks
    for a, b, t in (((882, 108), (958, 36), 30), ((880, 142), (962, 74), 28), ((1112, 98), (1240, -8), 34)): cv2.line(m, a, b, 255, t)
    fill = cv2.inpaint(far, m, 9, cv2.INPAINT_TELEA); k = cv2.GaussianBlur(cv2.dilate(m, np.ones((5, 5))).astype(np.float32)/255, (0, 0), 3)[..., None]; cv2.imwrite(os.path.join(work, "far_clean.png"), (far*(1-k)+fill*k).clip(0, 255).astype(np.uint8))
    g = rd(os.path.join(work, "ground_lowres.png"))[..., :3]; q = cv2.cvtColor(g, cv2.COLOR_BGR2HSV).astype(np.float32); f = g.astype(np.float32); L = f@np.float32([.114, .587, .299])      # teal pools -> sand
    k = ((q[..., 0] > 27) & (q[..., 0] < 150)).astype(np.float32); k = cv2.GaussianBlur(cv2.dilate(k, np.ones((3, 3))), (0, 0), 1.5)*poly(g.shape, [(186, 684), (240, 676), (300, 689), (345, 684), (470, 684), (545, 706), (560, 716), (340, 722), (290, 716), (240, 700)], 3)
    k = np.maximum(k, poly(g.shape, [(540, 722), (596, 724), (594, 742), (545, 740)], 4)*((q[..., 0] > 27) & (q[..., 0] < 95)))[..., None]; cv2.imwrite(os.path.join(work, "ground_clean.png"), (f*(1-k)+(L[..., None]/152*np.float32([88, 146, 206]))*k).clip(0, 255).astype(np.uint8))

SLOPE = .068                                                         # the painted arrow, in aim.png pixels: nock (641, 278) -> tip
def without_arrow(a):
    """Returns the archer without his arrow, and a mask of the arrow."""
    H, W = a.shape[:2]; y, x = np.mgrid[0:H, 0:W].astype(np.float32); d = y-(278+(x-641)*SLOPE)
    up = np.interp(x, [641, 655, 690, 700, 915, 955, 972, 1000], [3, 6, 6, 4, 4, 5, 10, 10]); dn = np.interp(x, [641, 660, 690, 725, 732, 915, 955, 972, 1000], [4, 6, 9, 9, 4, 4, 5, 10, 10])
    m = np.clip(np.minimum(up+d, dn-d)+.5, 0, 1)*(x > 640)*(x < 1000); wide = cv2.dilate(m, np.ones((5, 5)))*(x > 643); paper = np.median(a[190:250, 760:900].reshape(-1, 3), axis=0)
    scarf = poly(a.shape, [(640, 286), (646, 268), (660, 264), (682, 263), (697, 273), (716, 283), (734, 293), (738, 302), (640, 306)], .7); grip = ((x > 916) & (x < 946)).astype(np.float32)
    cloth = np.float32([40, 34, 36])+10*np.sin((x+2*y)/9.)[..., None]*np.float32([1, .9, .9]); fill = np.where(grip[..., None] > 0, cv2.inpaint(a, ((wide*grip) > 0).astype(np.uint8), 3, cv2.INPAINT_TELEA), paper*(1-scarf[..., None])+cloth*scarf[..., None])
    return (a*(1-wide[..., None])+fill*wide[..., None]).clip(0, 255).astype(np.uint8), m

def cut(work, n, prior, a=None):
    """Paper colour connected to the outside (or seen through a gap of the original outline) is removed; edges are matted."""
    from pymatting import estimate_alpha_cf, estimate_foreground_ml
    a = rd(os.path.join(work, n+".png"))[..., :3] if a is None else a; x0, y0, x1, y1 = BOX[n]; W, H = x1-x0, y1-y0; b = cv2.resize(a, (W, H), interpolation=cv2.INTER_LANCZOS4)
    f = os.path.join(work, n+"_face.npz")
    if os.path.exists(f):
        z = np.load(f); x, y, k = z["box"]; sx, sy = W/a.shape[1], H/a.shape[0]; q = [int(round(v)) for v in ((x-k)*sx, (y-k)*sy, 2*k*sx, 2*k*sy)]
        r = cv2.resize(z["r"], (q[2], q[3]), interpolation=cv2.INTER_AREA); m = cv2.resize(z["m"], (q[2], q[3]))[..., None]; t = b[q[1]:q[1]+q[3], q[0]:q[0]+q[2]]; b[q[1]:q[1]+q[3], q[0]:q[0]+q[2]] = (t*(1-m)+r*m).clip(0, 255)
    p = prior[y0:y1, x0:x1].astype(np.float32)/255; lab = cv2.cvtColor(b, cv2.COLOR_BGR2LAB).astype(np.float32); far = cv2.dilate((p > .1).astype(np.uint8), np.ones((41, 41))) == 0
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32); B = np.dstack([np.ones_like(xx), xx/W, yy/H, (xx/W)**2, (yy/H)**2]); c = np.linalg.lstsq(B[far][::97], lab[far][::97], rcond=None)[0]; d = np.linalg.norm(lab-B@c, axis=2)      # paper with its slight gradient
    like = (d < 9).astype(np.uint8); num, lb, st, _ = cv2.connectedComponentsWithStats(like, connectivity=4); bg = np.zeros((H, W), bool)
    edge = np.unique(np.r_[lb[0], lb[-1], lb[:, 0], lb[:, -1]])
    for i in range(1, num):
        if i in edge: bg |= lb == i
        elif st[i, 4] > 45:
            c = lb == i
            if p[c].mean() < .45 or (d[c].mean() < 4.5 and st[i, 4] > 70): bg |= c                                          # gap in the outline, or bare flat paper between strands
    fg = ~bg; num, lb, st, _ = cv2.connectedComponentsWithStats(fg.astype(np.uint8), connectivity=8)                                       # stray specks
    for i in range(1, num):
        if st[i, 4] < 90 or p[lb == i].max() < .2: fg[lb == i] = False
    u = fg.astype(np.uint8); e = np.ones((3, 3), np.uint8); tri = np.full((H, W), .5); tri[cv2.erode(u, e, iterations=2) > 0] = 1; tri[cv2.dilate(u, e, iterations=2) == 0] = 0
    al = estimate_alpha_cf(b[..., ::-1]/255., tri); al = np.clip((al-.06)/.88, 0, 1); col = estimate_foreground_ml(b/255., al)*255
    t = poly((H, W), [(x-x0, y-y0) for x, y in TAIL[n]], 6)*ss(120, 185, b.min(axis=2).astype(np.float32)); al = al*(1-t); g = col.mean(axis=2, keepdims=True); col = col*(1-t[..., None])+np.minimum(col, 60)*t[..., None]      # paper between the strands of the tail
    C = np.zeros((h, w, 3), np.float32); M = np.zeros((h, w), np.float32); C[y0:y1, x0:x1] = col; M[y0:y1, x0:x1] = al*255; return C, M

def hero(job):
    work, n = job; P = os.path.join(HERE, "layers"); prior = rd(os.path.join(P, {"idle": "hero_alpha.png", "raise": "pose4_matte.png", "aim": "pose3_matte.png"}[n]))
    if n != "aim": c, a = cut(work, n, prior); return png(OUT[n], np.dstack([c, a]))
    full = rd(os.path.join(work, "aim.png"))[..., :3]; bare, m = without_arrow(full); x0, y0, x1, y1 = BOX[n]; M = np.zeros((h, w), np.float32); M[y0:y1, x0:x1] = cv2.resize(m, (x1-x0, y1-y0), interpolation=cv2.INTER_CUBIC).clip(0, 1)
    c, a = cut(work, n, prior, full); png("arrow.png", np.dstack([c, a*M])); c, a = cut(work, n, prior, bare)
    y, x = np.mgrid[0:h, 0:w].astype(np.float32); x = (x-x0)*1024/(x1-x0); y = (y-y0)*1176/(y1-y0)                         # hind legs were washed out by dust in the photo
    k = poly((h, w), [((u*(x1-x0)/1024)+x0, (v*(y1-y0)/1176)+y0) for u, v in ((250, 800), (438, 800), (446, 893), (500, 902), (520, 890), (620, 1160), (300, 1160))], 4)*ss(800, 960, y)*(1-.45*ss(1062, 1078, y))
    g = c@np.float32([.114, .587, .299]); dark = np.clip(g*.40-4, 0, 255)[..., None]*np.float32([1.05, .98, 1.]); c = c*(1-k[..., None])+dark*k[..., None]; png(OUT[n], np.dstack([c, a]))

def heroes(work):
    from multiprocessing import get_context
    with get_context("spawn").Pool(3) as p: p.map(hero, [(work, n) for n in BOX])

RIDGE = [(x/K, y/K) for x, y in ((0, 660), (15, 660), (50, 670), (97, 658), (155, 669), (212, 702), (250, 706), (318, 691), (385, 691), (425, 709), (453, 700), (500, 722), (572, 724), (600, 734), (690, 742), (770, 721), (850, 727), (935, 700), (985, 722), (1200, 723), (1250, 734), (1344, 738),
    (1494, 750), (1594, 738), (1719, 737), (1781, 723), (1844, 747), (1949, 737), (2004, 743), (2054, 727), (2139, 716), (2189, 706), (2252, 706), (2354, 716), (2419, 702), (2464, 711), (2557, 696), (2614, 706), (2688, 705))]      # top of the painted mountains, read off far.png
HILL = [(0, 655), (90, 636), (175, 640), (195, 646), (222, 630), (250, 654), (300, 664), (345, 684), (372, 687), (410, 704), (520, 704), (545, 704), (585, 727), (740, 745), (790, 735), (820, 717), (850, 733), (885, 742), (920, 776), (965, 745), (985, 755), (1020, 732), (1060, 753), (1095, 775), (1130, 776), (1190, 792)]      # crest of the near hill in 1600x900 units; further right the original line fits
def scenery(work, ridge=RIDGE):
    y = np.arange(h)[:, None].astype(np.float32); far = rd(os.path.join(work, "far.png"))[..., :3].astype(np.float32); near = rd(os.path.join(work, "ground.png"))[..., :3].astype(np.float32)
    r = np.interp(np.arange(w)/K, *zip(*ridge))*K; y0 = (r-14*K).astype(int); base = cv2.GaussianBlur(far[y0, np.arange(w)][None], (0, 0), 25)[0]; f = ss(-10*K, 2*K, y-r[None])[..., None]
    png("sky.png", far*(1-f)+base[None]*f); png("far_kufa.png", np.dstack([far, 255*ss(-1*K, 5*K, y-r[None])]))
    t = np.load(os.path.join(L, "hill_line.npy")).astype(np.float32); u = np.arange(w)/1.68; t = np.where(u < 1190, np.interp(u, *zip(*HILL))*1.68, t); jag = cv2.GaussianBlur(np.random.default_rng(1).normal(0, 1, (1, w)).astype(np.float32), (0, 0), 7)[0]*26; t = t+jag; png("fg_rocks.png", np.dstack([near, 255*np.clip((y-t[None])/3+.5, 0, 1)]))
    # small dark openings become lamps.  B glow, G flicker phase, R core
    g = cv2.cvtColor(far.astype(np.uint8), cv2.COLOR_BGR2GRAY); hue = cv2.cvtColor(far.astype(np.uint8), cv2.COLOR_BGR2HSV)[..., 0]; bh = cv2.morphologyEx(g, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13)))
    green = cv2.blur(((hue > 24) & (hue < 95)).astype(np.float32), (25, 25)); ok = (bh > 26) & (green < .2) & (y > 805*K) & (y < t[None]-10) & (y < 1330*K); n, lab, st, cen = cv2.connectedComponentsWithStats(ok.astype(np.uint8), connectivity=4); q = np.random.default_rng(3); core = np.zeros((h, w), np.float32); ph = core.copy(); k = 0
    for i in range(1, n):
        x, yy, bw, bb, ar = st[i]
        if not (7 <= ar <= 170 and bw <= 16 and 3 <= bb <= 24 and ar > .4*bw*bb) or q.random() > .6: continue
        core[lab == i] = q.uniform(.55, 1); cv2.circle(ph, (int(cen[i][0]), int(cen[i][1])), 26, float(q.random()), -1); k += 1
    glow = np.clip(cv2.GaussianBlur(core, (0, 0), 7)*5+cv2.GaussianBlur(core, (0, 0), 26)*9, 0, 1); png("city_lights.png", np.dstack([glow, ph, cv2.GaussianBlur(core, (0, 0), 1)*1.2])*255); print("lamps", k)
    for n in ("fire", "water"): png(f"fx_{n}.png", rd(os.path.join(work, n+".png"))[..., :3])

if __name__ == "__main__": globals()[sys.argv[2]](sys.argv[1])
