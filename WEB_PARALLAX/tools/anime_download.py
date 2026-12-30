# /// script
# requires-python = ">=3.11,<3.13"
# dependencies = ["huggingface_hub"]
# ///
import os, time
from concurrent.futures import ThreadPoolExecutor
from huggingface_hub import snapshot_download
D = os.path.join(os.environ.get("ANIME_WORK", os.path.expanduser("~/anime_work")), "models")
J = [("cagliostrolab/animagine-xl-4.0", ["model_index.json", "scheduler/*", "tokenizer/*", "tokenizer_2/*", "text_encoder/*", "text_encoder_2/*", "unet/*"]),
     ("madebyollin/sdxl-vae-fp16-fix", ["config.json", "diffusion_pytorch_model.safetensors"]),
     ("xinsir/controlnet-union-sdxl-1.0", ["config_promax.json", "diffusion_pytorch_model_promax.safetensors"])]
t = time.time()
def g(j): snapshot_download(j[0], allow_patterns=j[1], local_dir=os.path.join(D, j[0].split("/")[1])); print(j[0], "ok", int(time.time()-t), "s", flush=True)
with ThreadPoolExecutor(3) as e: list(e.map(g, J))
