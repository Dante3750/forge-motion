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
)

RUN = "https://raw.githubusercontent.com/Dante3750/forge-motion/real-test/real/kaggle/run.py"


@app.function(image=image, gpu="A100-80GB", timeout=3 * 3600, volumes={"/vol": vol}, memory=65536)
def make(jobs: str, quant: str) -> dict:
    import glob, subprocess, urllib.request
    os.makedirs("/work", exist_ok=True)
    urllib.request.urlretrieve(RUN, "/work/run.py")
    env = dict(os.environ, FORGE_WORK="/work", FORGE_ROOT="/tmp/forge", FORGE_MODELS="/vol/models",
               FORGE_JOBS=jobs, FORGE_QUANT=quant, FORGE_BLOCKSWAP="0")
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
    files = make.remote(jobs, quant)
    os.makedirs("out", exist_ok=True)
    for name, data in files.items():
        open(f"out/{name}", "wb").write(data)
        print("saved", name, len(data))
