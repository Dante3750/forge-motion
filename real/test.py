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
def summary(info):
    for name, ep in info.get("named_endpoints", {}).items():
        log("  endpoint", name)
        for prm in ep.get("parameters", []):
            t = prm.get("type", {}); enum = t.get("enum") if isinstance(t, dict) else None
            log("    ", prm.get("parameter_name"), "|", prm.get("label"), "|", prm.get("component"),
                "| default:", prm.get("parameter_default") if prm.get("parameter_has_default") else "-", "| choices:", enum)

def try_space(space):
    c = Client(space, token=TOKEN) if TOKEN else Client(space)
    info = c.view_api(return_format="dict", print_info=False)
    log(f"\n==== {space} ===="); summary(info)
    eps = info.get("named_endpoints", {})
    best = None
    for name, ep in eps.items():
        comps = " ".join((p.get("component") or "").lower() for p in ep.get("parameters", []))
        if "video" in comps and "image" in comps: best = name; break
    log("using endpoint", best)
    kwargs = {}
    for prm in eps[best]["parameters"]:
        nm = prm.get("parameter_name"); comp = (prm.get("component") or "").lower(); lab = (prm.get("label") or "").lower()
        t = prm.get("type", {}); enum = (t.get("enum") if isinstance(t, dict) else None) or []
        if "video" in comp: kwargs[nm] = {"video": handle_file(f"{OUT}/driving.mp4")}
        elif "image" in comp: kwargs[nm] = handle_file(person)
        elif "duration" in lab or "second" in lab: kwargs[nm] = 4
        elif enum:
            pick = next((x for x in enum if any(w in str(x).lower() for w in ("anim", "move", "motion"))), None)
            if pick is not None: kwargs[nm] = pick
    log("call:", {k: str(v)[:90] for k, v in kwargs.items()})
    r = c.predict(api_name=best, **kwargs)
    log("result:", r)
    return as_file(r)

def run(space, api_name, **kw):
    c = Client(space, token=TOKEN) if TOKEN else Client(space)
    log(f"-> {space} {api_name} {[(k, str(v)[:60]) for k, v in kw.items()]}")
    r = c.predict(api_name=api_name, **kw)
    log("   result:", str(r)[:300])
    return as_file(r)

V = lambda path: {"video": handle_file(path)}
tries = [
    ("hugging-apps/wan2-2-animate-2-14b", "/animate", dict(image=handle_file(person), driving_video=V(f"{OUT}/driving.mp4"), prompt="a man doing a bodyweight squat", max_seconds=2.0)),
    ("alexnasa/Wan2.2-Animate-ZEROGPU", "/animate_scene", dict(input_video=V(f"{OUT}/driving.mp4"), max_duration_s=2, edited_frame=handle_file(person))),
    ("alexnasa/Wan2.2-Animate-ZEROGPU", "/animate_scene", dict(input_video=V(f"{OUT}/driving.mp4"), max_duration_s=2, edited_frame=handle_file(person), rc_str="Character Swap", resolution_choice="Low Res")),
]
for space, ep, kw in tries:
    try:
        p = run(space, ep, **kw)
        if p:
            shutil.copy(p, f"{OUT}/result.mp4")
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{OUT}/result.mp4", "-vf",
                            "fps=4,scale=-1:420,tile=6x1", "-frames:v", "1", f"{OUT}/result_frames.png"])
            log("DONE with", space); break
    except Exception as e:
        log(f"   failed: {type(e).__name__}: {str(e)[:400]}")
