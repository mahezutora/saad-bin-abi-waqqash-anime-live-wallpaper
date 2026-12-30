"""anime_refine.py face | hires far=FILE bg=FILE | fx JOB...   second passes on the pictures made by anime_paint.py"""
import sys; sys.argv, ARG = sys.argv[:1]+["none"], sys.argv[1:]
from anime_paint import *
def call(p, e, n, a, L, mode, cn, strength, seed, steps=24):
    neg = "negfx" if n in ("wave", "flame") else "neg"; pil = lambda x: Image.fromarray(x[..., ::-1].copy()); h, w = a.shape[:2]
    r = p(prompt_embeds=e[n].cuda(), pooled_prompt_embeds=e[n+"_p"].cuda(), negative_prompt_embeds=e[neg].cuda(), negative_pooled_prompt_embeds=e[neg+"_p"].cuda(), image=pil(a), control_image=[pil(L)], control_mode=[mode],
          controlnet_conditioning_scale=cn, strength=strength, num_inference_steps=steps, guidance_scale=6., generator=torch.Generator("cpu").manual_seed(seed), height=h, width=w).images[0]
    return np.array(r)[..., ::-1]
FACES = {"idle_70_60_1": (485, 150, 112), "raise_70_60_1": (545, 235, 112), "aim_72_55_4": (640, 200, 112)}
def face(p, e):
    row = []
    for f, (x, y, k) in FACES.items():
        a = rd(O+f"/{f}.png")[..., :3]; c = cv2.resize(a[y-k:y+k, x-k:x+k], (1024, 1024), interpolation=cv2.INTER_CUBIC); r = call(p, e, "face", c, lines(c), 3, .35, .45, 3)
        m = np.zeros((1024, 1024), np.float32); cv2.circle(m, (512, 512), 400, 1, -1); m = cv2.GaussianBlur(m, (0, 0), 50)[..., None]
        np.savez_compressed(O+f"/{f}_face.npz", r=r, m=m, box=(x, y, k)); row.append(cv2.resize((c*(1-m)+r*m).astype(np.uint8), (640, 640), interpolation=cv2.INTER_AREA)); print(f, "face", flush=True)
    cv2.imwrite(O+"/faces2.jpg", np.hstack(row))
def hires(p, e, jobs):
    for j in jobs:
        n, f = j.split("="); a = cv2.resize(rd(O+f"/{f}")[..., :3], (2688, 1536), interpolation=cv2.INTER_LANCZOS4); acc = np.zeros(a.shape, np.float32); W = np.zeros(a.shape[:2]+(1,), np.float32)
        for y in ((0, 384, 768) if n == "far" else (768,)):
            for x in (0, 672, 1344):
                c = a[y:y+768, x:x+1344]; r = call(p, e, n, c, c, 6, .6, .34, 9, 26); g = np.minimum.outer(np.minimum(np.arange(768)+1, np.arange(768)[::-1]+1)/120., np.ones(1344))*np.minimum(np.minimum(np.arange(1344)+1, np.arange(1344)[::-1]+1)/200., 1)[None]
                g = np.clip(g, 1e-3, 1).astype(np.float32)[..., None]; acc[y:y+768, x:x+1344] += r*g; W[y:y+768, x:x+1344] += g
        r = np.where(W > 0, acc/np.maximum(W, 1e-6), a).clip(0, 255).astype(np.uint8); wr(O+f"/{n}_hi.png", cv2.resize(r, (2688, 1512), interpolation=cv2.INTER_AREA)); print(n, "hires", flush=True)
if __name__ == "__main__":
    e = torch.load(O+r"/embeds.pt"); p = pipe()
    if ARG[0] == "face": face(p, e)
    if len(ARG) > 1 and ARG[0] in ("hires", "face"): hires(p, e, ARG[1:])
    if ARG[0] == "all":
        for x in ARG[1:]:
            n, s, k = x.split(","); a, _ = source(n); cv2.imwrite(O+f"/{n}_{k}.png", call(p, e, n, a, a, 3, 0., float(s), int(k), 28)); print(x, flush=True)
        face(p, e)
