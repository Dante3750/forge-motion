"""Runs the real-person exercise clips on a Modal A100 80GB (free $30/month credit).

Same pipeline as the Kaggle notebook (real/kaggle/run.py), but with the near-full-quality model (GGUF Q8_0
instead of Q3), no block swapping and a bigger frame. Models stay in a Modal volume, so they download once.

    modal run real/modal_app.py                      # jobs from real-inputs/jobs.json
    FORGE_JOBS=jobs_hq.json modal run real/modal_app.py
Results land in ./out.
"""
import os
import modal

app = modal.App("forge-real")
vol = modal.Volume.from_name("forge-models", create_if_missing=True)

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("git", "wget", "ffmpeg", "libgl1", "libglib2.0-0")
    .pip_install("torch==2.9.0", "torchvision==0.24.0", "torchaudio==2.9.0",
                 index_url="https://download.pytorch.org/whl/cu128")
    .pip_install("huggingface_hub", "requests", "pillow", "numpy", "opencv-python-headless")
    # install ComfyUI, its nodes and face repair while building the image (CPU), not on the paid GPU
    .run_commands("wget -q -O /tmp/run.py https://raw.githubusercontent.com/Dante3750/forge-motion/real-test/real/kaggle/run.py"
                  " && cd /tmp && FORGE_INSTALL_ONLY=1 FORGE_WORK=/tmp/w python /tmp/run.py; ls /tmp/forge/ComfyUI/custom_nodes")
)

RUN = "https://raw.githubusercontent.com/Dante3750/forge-motion/real-test/real/kaggle/run.py"


@app.function(image=image, timeout=3600, volumes={"/vol": vol}, cpu=2, memory=4096)
def fetch(quant: str):
    """Download the models on a cheap CPU machine so GPU time is spent only on making video."""
    import shutil
    from huggingface_hub import hf_hub_download
    want = [("QuantStack/Wan2.2-Animate-14B-GGUF", quant, "diffusion_models"),
            ("Comfy-Org/Wan_2.2_ComfyUI_repackaged", "split_files/text_encoders/umt5_xxl_fp16.safetensors", "text_encoders"),
            ("Kijai/WanVideo_comfy", "Wan2_1_VAE_bf16.safetensors", "vae"),
            ("Comfy-Org/Wan_2.1_ComfyUI_repackaged", "split_files/clip_vision/clip_vision_h.safetensors", "clip_vision"),
            ("Kijai/WanVideo_comfy", "LoRAs/Wan22_relight/WanAnimate_relight_lora_fp16.safetensors", "loras"),
            ("Kijai/WanVideo_comfy", "Lightx2v/lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors", "loras")]
    for repo, fn, sub in want:
        k = f"/vol/models/{sub}/{os.path.basename(fn)}"
        if not os.path.exists(k):
            os.makedirs(os.path.dirname(k), exist_ok=True)
            shutil.move(hf_hub_download(repo_id=repo, filename=fn, local_dir="/vol/models/_hf"), k)
        print("have", k, os.path.getsize(k) // 2**20, "MB", flush=True)
    vol.commit()


GPU = os.environ.get("FORGE_GPU", "L40S")


@app.function(image=image, gpu=GPU, timeout=3 * 3600, volumes={"/vol": vol}, memory=65536)
def make(jobs: str, quant: str) -> dict:
    import glob, subprocess, urllib.request
    os.makedirs("/work", exist_ok=True)
    urllib.request.urlretrieve(RUN, "/work/run.py")
    env = dict(os.environ, FORGE_WORK="/work", FORGE_ROOT="/tmp/forge", FORGE_MODELS="/vol/models",
               FORGE_JOBS=jobs, FORGE_QUANT=quant, FORGE_BLOCKSWAP=os.environ.get("FORGE_BLOCKSWAP", "10"))
    subprocess.run(["python", "/work/run.py"], cwd="/work", env=env)
    vol.commit()
    out = {}
    for f in glob.glob("/work/out/*"):
        if os.path.getsize(f) < 45_000_000:
            out[os.path.basename(f)] = open(f, "rb").read()
    return out


@app.local_entrypoint()
def main():
    jobs = os.environ.get("FORGE_JOBS", "jobs.json")
    quant = os.environ.get("FORGE_QUANT", "Wan2.2-Animate-14B-Q8_0.gguf")
    fetch.remote(quant)
    files = make.remote(jobs, quant)
    os.makedirs("out", exist_ok=True)
    for name, data in files.items():
        open(f"out/{name}", "wb").write(data)
        print("saved", name, len(data))
