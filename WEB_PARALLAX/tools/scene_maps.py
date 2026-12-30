# /// script
# requires-python = ">=3.11,<3.13"
# dependencies = ["opencv-python-headless", "numpy"]
# ///
"""
Turn one finished painting into a living scene.   scene_maps.py PAINTING.png GEO.npz NAME
Writes NAME_flow.png (R,G stream direction, B water) and NAME_mask.png (R cloth and hair, G rider, B open sky).
GEO.npz holds flow, water and hero of the composition sketch at 1344x768; the painting may differ in detail, so everything is refitted to it.
"""
import os, sys
import numpy as np, cv2
HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(HERE, "..", "scenes"); W, H = 1344, 768
ss = lambda a, b, x: (lambda t: t*t*(3-2*t))(np.clip((x-a)/(b-a), 0, 1)); G = lambda a, s: cv2.GaussianBlur(a, (0, 0), s)
def main(src, geo, name):
    full = cv2.imread(src)[..., :3]
    a = cv2.resize(full, (W, H), interpolation=cv2.INTER_AREA); g = np.load(geo); hero, water, flow = g["hero"], g["water"], g["flow"]
    # rider: the sketch says where, the colours say exactly
    m = np.full((H, W), cv2.GC_BGD, np.uint8); k = lambda n: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (n, n)); h = (hero > .5).astype(np.uint8)
    m[cv2.dilate(h, k(31)) > 0] = cv2.GC_PR_BGD; m[h > 0] = cv2.GC_PR_FGD; m[cv2.erode(h, k(13)) > 0] = cv2.GC_FGD
    cv2.grabCut(a, m, None, np.zeros((1, 65)), np.zeros((1, 65)), 4, cv2.GC_INIT_WITH_MASK); fine = cv2.dilate(hero, k(5))*(np.arange(H)[:, None] < 262); hero = G(np.maximum(np.isin(m, (1, 3)), fine).astype(np.float32), 1.2)      # bow and arrows are too thin for the colour fit
    # water: near the drawn stream and either bright or blue
    f = a.astype(np.float32)/255; L = f@np.float32([.114, .587, .299]); blue = f[..., 0]-f[..., 2]; near = G(cv2.dilate(water, k(61)), 14)
    wet = np.maximum(ss(.22, .5, L), ss(.10, .30, blue)); wet = G(cv2.dilate(wet, k(9)), 5)*near*(1-hero); yy, xx = np.mgrid[0:H, 0:W]; wet *= 1-.65*(1-ss(400, 560, xx))*ss(600, 650, yy)      # the small curl turns too tightly to slide far
    # stream direction: spread the sketched strokes, then turn them to the brush marks really there
    w = (np.hypot(flow[..., 0], flow[..., 1]) > .3).astype(np.float32)*water; num = np.zeros((H, W, 2), np.float32); den = np.full((H, W), 1e-6, np.float32)
    for s, q in ((6, 1.), (24, .02), (90, .0002)): num += G(flow*w[..., None], s)*q; den += G(w, s)*q
    d = num/den[..., None]; d /= np.linalg.norm(d, axis=2, keepdims=True)+1e-6
    gx, gy = cv2.Sobel(L, 5, 1, 0), cv2.Sobel(L, 5, 0, 1); xx, yy, xy = G(gx*gx, 7), G(gy*gy, 7), G(gx*gy, 7); th = .5*np.arctan2(2*xy, xx-yy)+np.pi/2; e = np.dstack([np.cos(th), np.sin(th)]).astype(np.float32); coh = np.hypot(xx-yy, 2*xy)/(xx+yy+1e-5)
    e *= np.sign((e*d).sum(2, keepdims=True)+1e-6); agree = ss(.55, .9, (e*d).sum(2))*ss(.25, .6, coh); d = d*(1-agree[..., None])+e*agree[..., None]; d = G(d, 5); d /= np.linalg.norm(d, axis=2, keepdims=True)+1e-6
    cv2.imwrite(f"{OUT}/{name}_flow.png", np.dstack([wet*255, (d[..., 1]*.5+.5)*255, (d[..., 0]*.5+.5)*255]).clip(0, 255).astype(np.uint8))
    # cloth and hair: motion weights of the archer pose, moved to his place in the picture
    old = cv2.imread(os.path.join(HERE, "..", "assets", "mask_aim.png")).astype(np.float32)[20:1440, 200:1500]/255; old = cv2.resize(old, None, fx=1.04, fy=1.04); s = np.zeros((1536, 2688), np.float32); hh = min(old.shape[0], 1516); s[20:20+hh, 560:560+old.shape[1]] = np.maximum(old[:hh, :, 2], old[:hh, :, 1])
    sway = G(cv2.dilate(cv2.resize(s, (W, H), interpolation=cv2.INTER_AREA), k(15)), 5)*ss(.02, .5, G(cv2.dilate(hero, k(13)), 4))
    y = np.arange(H)[:, None]; busy = G(np.abs(L-G(L, 6)), 5); sky = (1-hero)*(1-ss(.10, .45, wet))*(1-ss(395, 440, y))*(1-ss(.05, .11, busy)); sky = G(cv2.morphologyEx(sky, cv2.MORPH_OPEN, k(5)), 1.2)
    cv2.imwrite(f"{OUT}/{name}_mask.png", np.dstack([sky*255, hero*255, sway*255]).clip(0, 255).astype(np.uint8)); print(name, full.shape)
if __name__ == "__main__": main(*sys.argv[1:4])
