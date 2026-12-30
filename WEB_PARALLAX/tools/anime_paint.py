"""Redraw the layer sources as anime.  anime_paint.py embed | gen NAME [strength cn_scale seed] ...
Low RAM/VRAM: text encoders run in their own process; UNet + ControlNet are kept in fp8, computed in fp16."""
import os, sys, time
import numpy as np, cv2, torch
from PIL import Image
D = os.environ.get("ANIME_WORK", os.path.expanduser("~/anime_work")); M = D+"/models"; O = D+"/work"; A = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")); AN = M+r"/animagine-xl-4.0"
rd = lambda p: cv2.imdecode(np.fromfile(p, np.uint8), -1)
wr = lambda p, a: cv2.imencode(".png", a)[1].tofile(p)
Q = "masterpiece, absurdres"
HERO = "1boy, solo, handsome young man, short black beard, black turban, detailed brown eyes, calm serious expression, black cape, chainmail, brown tunic"
ST = "kimetsu no yaiba, ufotable, anime screencap, cel shading, rim lighting"
P = {
 "bg": f"no humans, scenery, desert, ancient walled city, dome, palm tree, mountain, cumulonimbus cloud, orange sky, blue sky, sunset, sunbeam, rock, vivid colors, makoto shinkai, detailed cityscape, many adobe houses, anime background, {Q}",
 "far": f"no humans, scenery, desert, ancient walled city, dome, palm tree, mountain, cumulonimbus cloud, orange sky, blue sky, sunset, sunbeam, vivid colors, makoto shinkai, detailed cityscape, many adobe houses, anime background, {Q}",
 "idle": f"{HERO}, holding bow (weapon), riding, black horse, saddle, reins, grey background, {ST}, {Q}",
 "raise": f"{HERO}, holding bow (weapon), arm up, riding, rearing black horse, saddle, reins, grey background, {ST}, {Q}",
 "aim": f"{HERO}, brown armor, quiver, drawing bow, aiming, arrow (projectile), riding, galloping black horse, reins, grey background, {ST}, {Q}",
 "wave": f"no humans, water breathing, ukiyo-e, great wave, blue water swirl, white foam, curved arc, crescent slash, stylized water effect, kimetsu no yaiba, black background, simple background, {Q}",
 "flame": f"no humans, flame breathing, ukiyo-e, fire swirl, orange flames, curved arc, crescent slash, stylized fire effect, kimetsu no yaiba, black background, simple background, {Q}",
 "face": f"1boy, solo, handsome young man, portrait, looking to the side, short black beard, black turban, black scarf, detailed brown eyes, thick eyebrows, sharp jaw, calm serious expression, grey background, {ST}, {Q}",
}
NEG = "lowres, bad anatomy, bad hands, text, extra digits, worst quality, low quality, watermark, blurry, realistic, 3d, retro artstyle, 1980s (style), hatching (texture), old man, wrinkles, blank eyes, empty eyes, glowing eyes, angry, extra legs, open mouth"
NEGFX = "1boy, 1girl, person, face, moon, border, text, watermark, lowres, worst quality, low quality, blurry, realistic, sky, landscape, signature"
SRC = {"idle": ("Gemini_Generated_Image.jpeg", "hero"), "raise": ("Gemini_Generated_Image (4).jpeg", "pose_raise"), "aim": ("Gemini_Generated_Image (3).jpeg", "pose_aim")}
BOX = {"idle": (330, 90, 1530, 1470), "raise": (170, 30, 1370, 1410), "aim": (220, 30, 1420, 1410)}        # 2688x1512 pixels, 1200x1380
BG = (214, 214, 214)

def embed():
    from transformers import CLIPTextModel, CLIPTextModelWithProjection, CLIPTokenizer
    tk = [CLIPTokenizer.from_pretrained(AN, subfolder=s) for s in ("tokenizer", "tokenizer_2")]
    out = {}; txt = {**P, "neg": NEG, "negfx": NEGFX}; hs = {k: [] for k in txt}
    for i, C in enumerate((CLIPTextModel, CLIPTextModelWithProjection)):
        m = C.from_pretrained(AN, subfolder=("text_encoder", "text_encoder_2")[i], torch_dtype=torch.float16, low_cpu_mem_usage=True).to("cuda")
        for k, t in txt.items():
            with torch.no_grad(): r = m(tk[i](t, padding="max_length", max_length=77, truncation=True, return_tensors="pt").input_ids.cuda(), output_hidden_states=True)
            hs[k].append(r.hidden_states[-2].cpu()); out[k+"_p"] = r[0].cpu()
        del m; torch.cuda.empty_cache()
    for k in txt: out[k] = torch.cat(hs[k], -1)
    torch.save(out, O+r"/embeds.pt"); print({k: tuple(v.shape) for k, v in out.items()})

def pipe():
    from diffusers import StableDiffusionXLControlNetUnionImg2ImgPipeline as Pp, UNet2DConditionModel, ControlNetUnionModel, AutoencoderKL, EulerAncestralDiscreteScheduler
    k = dict(torch_dtype=torch.float16, low_cpu_mem_usage=True); fp8 = lambda m: m.enable_layerwise_casting(storage_dtype=torch.float8_e4m3fn, compute_dtype=torch.float16, skip_modules_pattern=('pos_embed', 'patch_embed', 'norm', '^proj_in$', '^proj_out$', 'transformer_layes', 'task_embedding'))
    c = M+r"/controlnet-union-sdxl-1.0"
    if not os.path.exists(c+r"/p"): os.makedirs(c+r"/p"); os.link(c+r"/config_promax.json", c+r"/p/config.json"); os.link(c+r"/diffusion_pytorch_model_promax.safetensors", c+r"/p/diffusion_pytorch_model.safetensors")
    u = UNet2DConditionModel.from_pretrained(AN, subfolder="unet", **k); fp8(u); u.to("cuda"); n = ControlNetUnionModel.from_pretrained(c+r"/p", **k); fp8(n); n.to("cuda")
    v = AutoencoderKL.from_pretrained(M+r"/sdxl-vae-fp16-fix", **k).to("cuda"); v.enable_tiling()
    p = Pp(vae=v, text_encoder=None, text_encoder_2=None, tokenizer=None, tokenizer_2=None, unet=u, controlnet=n, scheduler=EulerAncestralDiscreteScheduler.from_pretrained(AN, subfolder="scheduler"), add_watermarker=False)
    p.set_progress_bar_config(disable=True); print("VRAM %.1f GB" % (torch.cuda.memory_allocated()/1e9), flush=True); return p

def lines(a):                                  # soft pencil drawing, white on black
    g = cv2.cvtColor(a, cv2.COLOR_BGR2GRAY).astype(np.float32); g = cv2.bilateralFilter(g, 7, 30, 5)
    d = np.maximum(cv2.GaussianBlur(g, (0, 0), 3.2)-cv2.GaussianBlur(g, (0, 0), .9), 0); return np.repeat((np.clip(d*11-10, 0, 255)).astype(np.uint8)[..., None], 3, 2)
def source(n):
    if n in ("wave", "flame"):                 # rough crescent as composition guide
        a = np.zeros((1024, 1024, 3), np.uint8); c = (190, 110, 30) if n == "wave" else (20, 90, 235)
        for i in range(60): cv2.ellipse(a, (512, 540), (400-i, 330-int(i*1.3)), 0, 150+i*.9, 385-i*.9, c, 3, cv2.LINE_AA)
        return cv2.GaussianBlur(a, (0, 0), 9), (1024, 1024)
    if n in ("bg", "far"): return rd(A+r"/WEB_PARALLAX/tools/layers/plate_"+{"bg": "nohero", "far": "far"}[n]+".png")[..., :3], (1344, 768)
    f, l = SRC[n]; a = rd(A+"/REFFERENSI/"+f)[..., :3]; x0, y0, x1, y1 = BOX[n]
    if n == "idle": m = rd(A+r"/WEB_PARALLAX/assets/hero_rider.png")
    else:
        m = rd(A+rf"/WEB_PARALLAX/assets/{l}.png")
        if n == "aim": r = rd(A+r"/WEB_PARALLAX/assets/arrow.png"); k = r[..., 3:]/255.; m = np.dstack([m[..., :3]*(1-k)+r[..., :3]*k, np.maximum(m[..., 3], r[..., 3])])
    k = m[..., 3:]/255.; c = m[..., :3]*k+np.array(BG)*(1-k); return c[y0:y1, x0:x1].astype(np.uint8), (1024, 1176)

def gen(jobs):
    e = torch.load(O+r"/embeds.pt"); p = pipe()
    for n, strength, cn, seed in jobs:
        t = time.time(); a, (w, h) = source(n)
        if n in SRC:                          # lift the shadows so black horse and cape keep readable shapes
            a = (255*(a/255.)**.72).astype(np.uint8)
        a = cv2.resize(a, (w, h), interpolation=cv2.INTER_AREA); L = lines(a); wr(O+rf"/{n}_lines.png", L); pil = lambda x: Image.fromarray(x[..., ::-1].copy())
        # union control types: 0 pose 1 depth 2 soft edge 3 line art 4 normal 5 segment 6 tile 7 inpaint
        r = p(prompt_embeds=e[n].cuda(), pooled_prompt_embeds=e[n+"_p"].cuda(), negative_prompt_embeds=e["neg" if n not in ("wave", "flame") else "negfx"].cuda(), negative_pooled_prompt_embeds=e["neg_p" if n not in ("wave", "flame") else "negfx_p"].cuda(), image=pil(a), control_image=[pil(L)], control_mode=[3],
              controlnet_conditioning_scale=cn, control_guidance_end=.8, strength=strength, num_inference_steps=28, guidance_scale=6., generator=torch.Generator("cpu").manual_seed(seed), height=h, width=w).images[0]
        f = f"{n}_{int(strength*100)}_{int(cn*100)}_{seed}.png"; wr(O+"/"+f, np.array(r)[..., ::-1]); print(f, "%.0fs" % (time.time()-t), "peak %.1f GB" % (torch.cuda.max_memory_allocated()/1e9), flush=True)

if __name__ == "__main__":
    if sys.argv[1] == "embed": embed()
    else: gen([(n, float(s), float(c), int(k)) for n, s, c, k in (x.split(",") for x in sys.argv[2:])])
