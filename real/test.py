"""Proof of concept: a realistic person doing our correct 3D movement.
1. Driving video = our HD render loop of a movement (correct biomechanics).
2. Character = a photoreal person image (FLUX.1-schnell, Apache 2.0).
3. Wan 2.2 Animate (Apache 2.0) makes that person follow the driving video.
Runs on free HuggingFace Spaces from a GitHub runner. Everything lands in out/."""
import io, json, os, shutil, subprocess, sys, traceback, urllib.request
from PIL import Image

MOVE = os.environ.get("MOVE", "squat_bw_m")
OUT = "out"; os.makedirs(OUT, exist_ok=True)
MEDIA = "https://raw.githubusercontent.com/Dante3750/forge-motion/media/v3/"
TOKEN = os.environ.get("HF_TOKEN") or None

def log(*a):
    print(*a, flush=True)
    with open(f"{OUT}/log.txt", "a") as f: print(*a, file=f)

# ---- 1. driving video from the HD sheets ------------------------------------
meta = json.load(urllib.request.urlopen(MEDIA + "index.json"))["items"][MOVE]
hd = meta["hd"]; n = meta["frames"]; size = hd["size"]; cols = hd["cols"]
frames = []
for s in range(hd["sheets"]):
    sheet = Image.open(io.BytesIO(urllib.request.urlopen(f"{MEDIA}{MOVE}_{s}.webp").read())).convert("RGB")
    for k in range(hd["perSheet"]):
        if len(frames) >= n: break
        frames.append(sheet.crop(((k % cols) * size, (k // cols) * size, (k % cols) * size + size, (k // cols) * size + size)))
os.makedirs("fr", exist_ok=True)
i = 0
for loop in range(2):
    for f in frames:
        f.save(f"fr/{i:04d}.png"); i += 1
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", "16", "-i", "fr/%04d.png", "-c:v", "libx264",
                "-pix_fmt", "yuv420p", "-crf", "16", f"{OUT}/driving.mp4"], check=True)
frames[0].save(f"{OUT}/driving_first.png")
log("driving video:", n * 2, "frames")

from gradio_client import Client, handle_file

def api(space):
    c = Client(space, token=TOKEN) if TOKEN else Client(space)
    info = c.view_api(return_format="dict", print_info=False)
    log(f"\n==== {space} API ====\n" + json.dumps(info, indent=1)[:6000])
    return c, info

def as_file(x):
    """Find a file path inside whatever a Space returned."""
    if isinstance(x, str) and os.path.exists(x): return x
    if isinstance(x, dict):
        for k in ("video", "path", "name", "value"):
            if k in x:
                p = as_file(x[k])
                if p: return p
    if isinstance(x, (list, tuple)):
        for y in x:
            p = as_file(y)
            if p: return p
    return None

# ---- 2. the person ----------------------------------------------------------
person = f"{OUT}/person.png"
PROMPT = os.environ.get("PROMPT") or (
    "photorealistic full-body photograph of a fit athletic 28-year-old man standing upright, three-quarter view "
    "turned to the left, arms relaxed at his sides, short dark brown hair, plain heather grey crew-neck t-shirt, "
    "black training shorts, white ankle socks, plain grey running shoes with no logos, dark charcoal studio background with a soft "
    "spotlight on the floor, natural skin texture, sharp focus, 50mm lens, whole body visible head to feet")
try:
    c, _ = api("black-forest-labs/FLUX.1-schnell")
    r = c.predict(prompt=PROMPT, seed=11, randomize_seed=False, width=768, height=1024, num_inference_steps=4, api_name="/infer")
    p = as_file(r); shutil.copy(p, person); log("person image ok:", r)
except Exception:
    log("FLUX failed:\n" + traceback.format_exc())
    sys.exit(0)

# ---- 3. animate -------------------------------------------------------------
try:
    c, info = api(os.environ.get("ANIM_SPACE") or "Wan-AI/Wan2.2-Animate")
    eps = info.get("named_endpoints", {})
    # pick the endpoint that takes both an image and a video
    best = None
    for name, ep in eps.items():
        kinds = json.dumps(ep.get("parameters", [])).lower()
        if "video" in kinds and "image" in kinds: best = name; break
    log("using endpoint", best)
    kwargs = {}
    for prm in eps[best]["parameters"]:
        nm = prm.get("parameter_name"); lab = (prm.get("label") or "").lower(); comp = (prm.get("component") or "").lower()
        typ = json.dumps(prm.get("type", "")).lower()
        if "video" in comp or "video" in lab: kwargs[nm] = {"video": handle_file(f"{OUT}/driving.mp4")}
        elif "image" in comp or "image" in lab: kwargs[nm] = handle_file(person)
        elif prm.get("parameter_has_default"):
            continue
        elif "radio" in comp or "dropdown" in comp:
            ch = prm.get("type", {}).get("enum") or []
            pick = next((x for x in ch if "anim" in str(x).lower() or "move" in str(x).lower()), ch[0] if ch else None)
            kwargs[nm] = pick
    log("call:", {k: str(v)[:80] for k, v in kwargs.items()})
    r = c.predict(api_name=best, **kwargs)
    p = as_file(r); log("animate result:", r)
    shutil.copy(p, f"{OUT}/result.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{OUT}/result.mp4", "-vf", "select=eq(n\\,0)+eq(n\\,8)+eq(n\\,16)+eq(n\\,24),scale=-1:480,tile=4x1",
                    "-frames:v", "1", f"{OUT}/result_frames.png"])
except Exception:
    log("Animate failed:\n" + traceback.format_exc())
