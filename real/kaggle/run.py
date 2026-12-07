"""Runs on a free Kaggle GPU (T4). Installs ComfyUI with Kijai's Wan 2.2 Animate workflow (GGUF Q3, block swap:
the setup proven on T4 by architectum/wan-2.2-animate-comfyui-kaggle and ari-sawali/wan-animate-colab), then makes
the person in each job follow our correct 3D movement. Results go to /kaggle/working/out."""
import io, json, math, os, shutil, subprocess, sys, time, urllib.request

T0 = time.time()
W = os.environ.get("FORGE_WORK", "/kaggle/working"); OUT = f"{W}/out"; os.makedirs(OUT, exist_ok=True)
ROOT = os.environ.get("FORGE_ROOT", "/tmp/forge"); CUI = f"{ROOT}/ComfyUI"; os.makedirs(ROOT, exist_ok=True)
RAW = "https://raw.githubusercontent.com/Dante3750/forge-motion"
LOG = open(f"{OUT}/log.txt", "a")

def log(*a):
    s = f"[{(time.time() - T0) / 60:5.1f}m] " + " ".join(str(x) for x in a)
    print(s, flush=True); print(s, file=LOG, flush=True)

def sh(cmd, check=True):
    log("$", cmd[:200])
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    tail = (r.stdout + r.stderr)[-1500:]
    if r.returncode != 0:
        log("  exit", r.returncode, tail)
        if check: raise SystemExit(f"failed: {cmd}")
    return r.stdout

log("python", sys.version.split()[0])
sh("nvidia-smi --query-gpu=name,memory.total --format=csv", check=False) and log(sh("nvidia-smi -L", check=False))
log(sh("df -h /tmp " + W + " | tail -2", check=False))

# ---- jobs ---------------------------------------------------------------------
JOBS = json.load(urllib.request.urlopen(f"{RAW}/real-inputs/{os.environ.get('FORGE_JOBS', 'jobs.json')}"))
log("jobs:", [j["name"] for j in JOBS])

# ---- install --------------------------------------------------------------------
os.environ["PIP_ROOT_USER_ACTION"] = "ignore"
sh("apt-get install -y -qq ffmpeg > /dev/null 2>&1 || true", check=False)
if not os.path.exists(CUI): sh(f"git clone -q https://github.com/comfyanonymous/ComfyUI.git {CUI}")
tv = sh("python -c 'import torch;print(torch.__version__)'", check=False).strip()
log("preinstalled torch", tv)
if not tv or tuple(int(x) for x in tv.split("+")[0].split(".")[:2]) < (2, 7):   # WanVideoWrapper needs torch >= 2.7
    sh("pip install -q torch==2.9.0 torchvision==0.24.0 torchaudio==2.9.0 --index-url https://download.pytorch.org/whl/cu128")
sh(f"cd {CUI} && pip install -q -r requirements.txt --no-deps")
sh("pip install -q torchsde einops transformers safetensors aiohttp accelerate pyyaml opencv-python pillow scipy "
   "'imageio[ffmpeg]' huggingface_hub gguf ftfy pydantic-settings python-dotenv requests sentencepiece "
   "alembic sqlalchemy av comfyui-frontend-package comfyui-workflow-templates comfyui-embedded-docs spandrel kornia")
nodes = {
    "ComfyUI-WanVideoWrapper": "https://github.com/kijai/ComfyUI-WanVideoWrapper.git",
    "ComfyUI-KJNodes": "https://github.com/kijai/ComfyUI-KJNodes.git",
    "ComfyUI-VideoHelperSuite": "https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite.git",
    "comfyui_controlnet_aux": "https://github.com/Fannovel16/comfyui_controlnet_aux.git",
    "ComfyUI-Custom-Scripts": "https://github.com/pythongosssss/ComfyUI-Custom-Scripts.git",
}
for name, url in nodes.items():
    d = f"{CUI}/custom_nodes/{name}"
    if os.path.exists(d): continue
    sh(f"git clone -q {url} {d}")
    if os.path.exists(f"{d}/requirements.txt"):
        sh(f"pip install -q -r {d}/requirements.txt", check=False)
sh("python -c 'import torch;print(torch.__version__, torch.cuda.is_available())'")
sh("pip install -q addict future lmdb scikit-image yapf filterpy numba tqdm", check=False)
sh("cd /tmp && wget -q -O bsr.tgz https://files.pythonhosted.org/packages/source/b/basicsr/basicsr-1.4.2.tar.gz && tar xzf bsr.tgz && cp -r basicsr-1.4.2/basicsr $(python -c 'import site;print(site.getsitepackages()[0])')/", check=False)
sh("pip install -q --no-deps --no-build-isolation facexlib gfpgan", check=False)
sh("sed -i 's/torchvision.transforms.functional_tensor/torchvision.transforms.functional/' "
   "$(python -c 'import basicsr,os;print(os.path.dirname(basicsr.__file__))')/data/degradations.py", check=False)
sh(f"wget -q -O {ROOT}/GFPGANv1.4.pth https://github.com/TencentARC/GFPGAN/releases/download/v1.3.0/GFPGANv1.4.pth", check=False)
log("install done")
if os.environ.get("FORGE_INSTALL_ONLY"): sys.exit(0)

# ---- models -------------------------------------------------------------------
from huggingface_hub import hf_hub_download
M = f"{CUI}/models"
def dl(repo, fn, sub):
    os.makedirs(f"{M}/{sub}", exist_ok=True)
    dst = f"{M}/{sub}/{os.path.basename(fn)}"
    keep = os.environ.get("FORGE_MODELS")          # a lasting folder (Modal volume): download once, link in
    if keep and not os.path.exists(dst):
        k = f"{keep}/{sub}/{os.path.basename(fn)}"
        if not os.path.exists(k):
            os.makedirs(os.path.dirname(k), exist_ok=True)
            p = hf_hub_download(repo_id=repo, filename=fn, local_dir=f"{keep}/_hf"); shutil.move(p, k)
        os.symlink(k, dst)
    if not os.path.exists(dst):
        p = hf_hub_download(repo_id=repo, filename=fn, local_dir=f"{ROOT}/hf")
        shutil.move(p, dst)
    log("model", sub, os.path.basename(fn), f"{os.path.getsize(dst) / 1e9:.1f} GB")
from huggingface_hub import list_repo_files
_files = set(list_repo_files("QuantStack/Wan2.2-Animate-14B-GGUF"))
gg = next(f for f in (os.environ.get("FORGE_QUANT", ""), "Wan2.2-Animate-14B-Q5_K_M.gguf", "Wan2.2-Animate-14B-Q4_K_M.gguf",
                      "Wan2.2-Animate-14B-Q3_K_M.gguf") if f in _files)
log("model quality:", gg)
dl("QuantStack/Wan2.2-Animate-14B-GGUF", gg, "diffusion_models")
os.makedirs(f"{M}/unet", exist_ok=True)
if not os.path.exists(f"{M}/unet/{gg}"): os.symlink(f"{M}/diffusion_models/{gg}", f"{M}/unet/{gg}")
dl("Comfy-Org/Wan_2.2_ComfyUI_repackaged", "split_files/text_encoders/umt5_xxl_fp16.safetensors", "text_encoders")
dl("Kijai/WanVideo_comfy", "Wan2_1_VAE_bf16.safetensors", "vae")
dl("Comfy-Org/Wan_2.1_ComfyUI_repackaged", "split_files/clip_vision/clip_vision_h.safetensors", "clip_vision")
dl("Kijai/WanVideo_comfy", "LoRAs/Wan22_relight/WanAnimate_relight_lora_fp16.safetensors", "loras")
dl("Kijai/WanVideo_comfy", "Lightx2v/lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors", "loras")
shutil.rmtree(f"{ROOT}/hf", ignore_errors=True)
log(sh("df -h /tmp | tail -1", check=False))

# ---- start ComfyUI ----------------------------------------------------------------
clog = open(f"{OUT}/comfyui.log", "w")
srv = subprocess.Popen([sys.executable, "main.py", "--listen", "127.0.0.1", "--port", "8188", "--cache-none"],
                       cwd=CUI, stdout=clog, stderr=subprocess.STDOUT)
import requests
for _ in range(240):
    time.sleep(3)
    try:
        if requests.get("http://127.0.0.1:8188/system_stats", timeout=3).ok: break
    except Exception:
        pass
    if srv.poll() is not None: break
else:
    pass
try:
    log("ComfyUI ready:", requests.get("http://127.0.0.1:8188/system_stats", timeout=5).json()["devices"][0]["name"])
except Exception as e:
    log("ComfyUI did not start", e); clog.flush(); sys.exit(1)

# ---- the workflow --------------------------------------------------------------------
WF = json.load(urllib.request.urlopen(f"{RAW}/real-test/real/kaggle/workflow_api.json"))
for k in ("9", "10", "15", "20", "52", "147", "148", "171", "176", "178", "189", "29"):
    WF.pop(k, None)        # previews, frame interpolation: not needed
import torch as _t
_cap = _t.cuda.get_device_capability(0) if _t.cuda.is_available() else (0, 0)
log("GPU capability", _cap)
if _cap < (7, 5):          # P100 and older: no torch.compile (Triton needs a newer GPU)
    WF.pop("82", None); WF["75"]["inputs"].pop("compile_args", None)
if os.environ.get("FORGE_BLOCKSWAP"): WF["78"]["inputs"]["blocks_to_swap"] = int(os.environ["FORGE_BLOCKSWAP"]); log("block swap", WF["78"]["inputs"]["blocks_to_swap"])

def make_driving(move, seconds, path):
    """Our HD render loop of the movement, looped to fill `seconds` at 16 fps."""
    from PIL import Image
    base = f"{RAW}/media/v3/"
    meta = json.load(urllib.request.urlopen(base + "index.json"))["items"][move]
    hd = meta["hd"]; s = hd["size"]; c = hd["cols"]; frames = []
    for k in range(hd["sheets"]):
        sheet = Image.open(io.BytesIO(urllib.request.urlopen(f"{base}{move}_{k}.webp").read())).convert("RGB")
        for i in range(hd["perSheet"]):
            if len(frames) < meta["frames"]:
                frames.append(sheet.crop(((i % c) * s, (i // c) * s, (i % c) * s + s, (i // c) * s + s)))
    d = f"{ROOT}/fr_{move}"; os.makedirs(d, exist_ok=True)
    need = int(seconds * 16) + 1
    for i in range(need): frames[i % len(frames)].save(f"{d}/{i:04d}.png")
    # the workflow also reads the clip's sound, so give it a silent track
    sh(f"ffmpeg -y -loglevel error -framerate 16 -i {d}/%04d.png -f lavfi -i anullsrc=r=44100:cl=stereo "
       f"-c:v libx264 -pix_fmt yuv420p -crf 14 -c:a aac -shortest {path}")

POLISH = r"""
import cv2, glob, os, sys
src, dst = sys.argv[1], sys.argv[2]
from gfpgan import GFPGANer
r = GFPGANer(model_path=sys.argv[3], upscale=1, arch="clean", channel_multiplier=2, bg_upsampler=None)
fs = sorted(glob.glob(src + "/*.png")); hit = 0
for f in fs:
    im = cv2.imread(f); h, w = im.shape[:2]
    big = cv2.resize(im, (w * 2, h * 2), interpolation=cv2.INTER_LANCZOS4)       # faces are tiny at full-body size
    _, faces, out = r.enhance(big, has_aligned=False, only_center_face=True, paste_back=True, weight=0.6)
    hit += bool(faces)
    cv2.imwrite(dst + "/" + os.path.basename(f), out)
print("faces repaired in", hit, "of", len(fs), "frames")
"""

def polish(raw, final):
    """Repair the face in every frame (GFPGAN) and enlarge to 960px. (Frame smoothing smeared fast moves, so it is off.)"""
    a, b = f"{ROOT}/pa", f"{ROOT}/pb"
    for d in (a, b): shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    sh(f"ffmpeg -y -loglevel error -i {raw} {a}/%04d.png")
    open(f"{ROOT}/polish.py", "w").write(POLISH)
    ok = os.path.exists(f"{ROOT}/GFPGANv1.4.pth")
    if ok:
        r = subprocess.run([sys.executable, f"{ROOT}/polish.py", a, b, f"{ROOT}/GFPGANv1.4.pth"], capture_output=True, text=True)
        log("face repair:", (r.stdout + r.stderr).strip()[-600:])
        ok = r.returncode == 0 and len(os.listdir(b)) == len(os.listdir(a))
    frames = b if ok else a
    sh(f"ffmpeg -y -loglevel error -framerate 16 -i {frames}/%04d.png -vf "
       f"'scale=960:-2:flags=lanczos' "
       f"-c:v libx264 -pix_fmt yuv420p -crf 17 -preset veryfast {final}", check=False)
    if not os.path.exists(final): shutil.copy(raw, final)

def run_job(j):
    name = j["name"]; sec = float(j.get("seconds", 4))
    vid = f"{name}_driving.mp4"; img = f"{name}_person.png"
    make_driving(j["move"], sec, f"{CUI}/input/{vid}")
    urllib.request.urlretrieve(f"{RAW}/real-inputs/{j['person']}", f"{CUI}/input/{img}")
    wf = json.loads(json.dumps(WF))
    wf["13"]["inputs"]["video"] = vid
    wf["64"]["inputs"]["image"] = img
    wf["124"]["inputs"]["text"] = j.get("prompt", "a person exercising, realistic, natural motion")
    wf["28"]["inputs"]["value"] = sec
    wf["30"]["inputs"]["value"] = 16.0
    wf["32"]["inputs"]["value"] = int(j.get("width", 480))
    wf["90"]["inputs"]["seed"] = int(j.get("seed", 777))
    wf["90"]["inputs"]["steps"] = int(j.get("steps", 8))
    wf["75"]["inputs"]["model"] = gg
    wf["106"]["inputs"]["filename_prefix"] = name
    r = requests.post("http://127.0.0.1:8188/prompt", json={"prompt": wf, "client_id": "forge"}).json()
    if "prompt_id" not in r:
        log("prompt rejected:", json.dumps(r)[:3000]); return False
    pid = r["prompt_id"]; t = time.time()
    while time.time() - t < 3 * 3600:
        time.sleep(10)
        h = requests.get(f"http://127.0.0.1:8188/history/{pid}", timeout=10).json()
        if pid not in h: continue
        st = h[pid].get("status", {})
        if st.get("status_str") == "error":
            for kind, m in st.get("messages", []):
                if kind == "execution_error":
                    msg = f"node {m.get('node_id')} {m.get('node_type')}: {m.get('exception_type')}: {m.get('exception_message')}"
                    tb = "".join(m.get("traceback", [])[-6:])
                    for chunk in (msg + "\n" + tb).replace("\\n", "\n").split("\n"):
                        for i in range(0, len(chunk), 90):
                            log("  ERR", chunk[i:i + 90])
            return False
        for o in h[pid]["outputs"].values():
            for v in o.get("gifs", []):
                src = f"{CUI}/output/{v['subfolder']}/{v['filename']}".replace("//", "/")
                shutil.copy(src, f"{OUT}/{name}_raw.mp4")
                log(f"generated {name} in {(time.time() - t) / 60:.1f} min, polishing")
                polish(f"{OUT}/{name}_raw.mp4", f"{OUT}/{name}.mp4")
                sh(f"ffmpeg -y -loglevel error -i {OUT}/{name}.mp4 -vf 'fps=3,scale=-1:360,tile=6x1' -frames:v 1 {OUT}/{name}_frames.png", check=False)
                log(f"DONE {name} in {(time.time() - t) / 60:.1f} min")
                return True
        log("finished without a video"); return False
    log("timed out"); return False

for j in JOBS:
    try:
        run_job(j)
    except Exception as e:
        log("job crashed:", repr(e)[:1500])
    clog.flush()
srv.terminate()
log("all done")
