# /// script
# requires-python = ">=3.11,<3.13"
# dependencies = ["pymatting", "opencv-python-headless", "numpy"]
# ///
"""
Cut the repainted anime pictures into the wallpaper layers.   python anime_layers.py WORKDIR heroes | scenery
WORKDIR holds idle.png raise.png aim.png (1024x1176, flat light background, optional NAME_face.npz),
far.png and ground.png (2688x1512), fire.png water.png (on black). Motion masks and depth maps are those of the original picture.
"""
import os, sys
import numpy as np, cv2
HERE = os.path.dirname(os.path.abspath(__file__)); A = os.path.join(HERE, "..", "assets"); L = os.path.join(HERE, "layers"); w, h = 2688, 1512; K = w/2576.
BOX = {"idle": (330, 90, 1530, 1470), "raise": (170, 30, 1370, 1410), "aim": (220, 30, 1420, 1410)}
OUT = {"idle": "hero_rider.png", "raise": "pose_raise.png", "aim": "pose_aim.png"}
rd = lambda p: cv2.imdecode(np.fromfile(p, np.uint8), -1)
def png(n, a): cv2.imencode(".png", a.clip(0, 255).astype(np.uint8), [cv2.IMWRITE_PNG_COMPRESSION, 9])[1].tofile(os.path.join(A, n)); print(n, a.shape, flush=True)
ss = lambda a, b, x: (lambda t: t*t*(3-2*t))(np.clip((x-a)/(b-a), 0, 1))

def cut(work, n, prior):
    """Paper colour connected to the outside (or seen through a gap of the original outline) is removed; edges are matted."""
    from pymatting import estimate_alpha_cf, estimate_foreground_ml
    a = rd(os.path.join(work, n+".png"))[..., :3]; x0, y0, x1, y1 = BOX[n]; W, H = x1-x0, y1-y0; b = cv2.resize(a, (W, H), interpolation=cv2.INTER_LANCZOS4)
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
        elif st[i, 4] > 60 and p[lb == i].mean() < .45: bg |= lb == i
    fg = ~bg; num, lb, st, _ = cv2.connectedComponentsWithStats(fg.astype(np.uint8), connectivity=8)                                       # stray specks
    for i in range(1, num):
        if st[i, 4] < 90 or p[lb == i].max() < .2: fg[lb == i] = False
    u = fg.astype(np.uint8); e = np.ones((3, 3), np.uint8); tri = np.full((H, W), .5); tri[cv2.erode(u, e, iterations=2) > 0] = 1; tri[cv2.dilate(u, e, iterations=2) == 0] = 0
    al = estimate_alpha_cf(b[..., ::-1]/255., tri); al = np.clip((al-.06)/.88, 0, 1); col = estimate_foreground_ml(b/255., al)*255
    C = np.zeros((h, w, 3), np.float32); M = np.zeros((h, w), np.float32); C[y0:y1, x0:x1] = col; M[y0:y1, x0:x1] = al*255; return C, M

def heroes(work):
    u = np.arange(w)[None]/K; v = np.arange(h)[:, None]/K; P = os.path.join(HERE, "layers"); prior = {"idle": rd(os.path.join(P, "hero_alpha.png")), "raise": rd(os.path.join(P, "pose4_matte.png")), "aim": rd(os.path.join(P, "pose3_matte.png"))}
    for n in BOX:
        c, a = cut(work, n, prior[n])
        if n == "aim":
            line = 333+(u-945)*.093; half = np.where(u < 1010, 13., np.where(u > 1298, 11., 5.5)); d = np.abs(v-line); inside = (u > 944) & (u < 1345); png("arrow.png", np.dstack([c, a*np.clip(half-d+.5, 0, 1)*inside]))
            band = inside & (d < half+2); free = band & (((u > 1036) & (u < 1236)) | (u > 1284)); a = np.where(free, 0, a); c = cv2.inpaint(c.clip(0, 255).astype(np.uint8), (band & ~free).astype(np.uint8), 5, cv2.INPAINT_TELEA)
        png(OUT[n], np.dstack([c, a]))

RIDGE = [(0, 636), (2576, 678)]                                     # top of the painted mountains, picture units
def scenery(work, ridge=RIDGE):
    y = np.arange(h)[:, None].astype(np.float32); far = rd(os.path.join(work, "far.png"))[..., :3].astype(np.float32); near = rd(os.path.join(work, "ground.png"))[..., :3].astype(np.float32)
    r = np.interp(np.arange(w)/K, *zip(*ridge))*K; y0 = (r-14*K).astype(int); base = cv2.GaussianBlur(far[y0, np.arange(w)][None], (0, 0), 25)[0]; f = ss(-10*K, 2*K, y-r[None])[..., None]
    png("sky.png", far*(1-f)+base[None]*f); png("far_kufa.png", np.dstack([far, 255*ss(-5*K, 2*K, y-r[None])]))
    t = np.load(os.path.join(L, "hill_line.npy")); jag = cv2.GaussianBlur(np.random.default_rng(1).normal(0, 1, (1, w)).astype(np.float32), (0, 0), 7)[0]*26; t = t+jag; png("fg_rocks.png", np.dstack([near, 255*np.clip((y-t[None])/3+.5, 0, 1)]))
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
