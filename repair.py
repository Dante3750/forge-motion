"""Re-run face repair on clips already made in this session: writes out/<name>_face.mp4 next to each *_raw.mp4."""
import glob, os, subprocess, sys
ROOT, OUT = "/tmp/forge", "/kaggle/working/out"
def sh(c): print("$", c[:150]); r = subprocess.run(c, shell=True, capture_output=True, text=True); print((r.stdout + r.stderr)[-1500:]); return r.returncode
site = subprocess.run([sys.executable, "-c", "import site;print(site.getsitepackages()[0])"], capture_output=True, text=True).stdout.strip()
if not os.path.exists(f"{site}/basicsr"):
    sh("cd /tmp && wget -q -O bsr.tgz https://files.pythonhosted.org/packages/source/b/basicsr/basicsr-1.4.2.tar.gz && tar xzf bsr.tgz")
    sh(f"cp -r /tmp/basicsr-1.4.2/basicsr {site}/")
sh("pip install -q addict future lmdb scikit-image yapf filterpy numba tqdm")
sh("pip install -q --no-deps --no-build-isolation facexlib gfpgan")
sh(f"sed -i 's/torchvision.transforms.functional_tensor/torchvision.transforms.functional/' {site}/basicsr/data/degradations.py")
if not os.path.exists(f"{ROOT}/GFPGANv1.4.pth"):
    sh(f"wget -q -O {ROOT}/GFPGANv1.4.pth https://github.com/TencentARC/GFPGAN/releases/download/v1.3.0/GFPGANv1.4.pth")
sh(f"{sys.executable} -c 'from gfpgan import GFPGANer; print(\"gfpgan ok\")'")
for raw in sorted(glob.glob(f"{OUT}/*_raw.mp4")):
    name = os.path.basename(raw)[:-8]; a, b = f"{ROOT}/ra", f"{ROOT}/rb"
    sh(f"rm -rf {a} {b} && mkdir -p {a} {b} && ffmpeg -y -loglevel error -i {raw} {a}/%04d.png")
    sh(f"{sys.executable} {ROOT}/polish.py {a} {b} {ROOT}/GFPGANv1.4.pth")
    if len(os.listdir(b)) == len(os.listdir(a)):
        sh(f"ffmpeg -y -loglevel error -framerate 16 -i {b}/%04d.png -vf 'scale=960:-2:flags=lanczos' -c:v libx264 -pix_fmt yuv420p -crf 17 {OUT}/{name}_face.mp4")
        sh(f"ffmpeg -y -loglevel error -i {OUT}/{name}_face.mp4 -vf 'fps=3,scale=-1:360,tile=6x1' -frames:v 1 {OUT}/{name}_face_frames.png")
        print("FACE DONE", name)
    else:
        print("FACE FAILED", name)
