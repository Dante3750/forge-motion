"""Makes the trainer's photo with FLUX.1-schnell (Apache 2.0) on its free HuggingFace Space.
The photo is square and posed like the first frame of the movement, which is what Wan Animate copies best."""
import os, shutil, sys
from gradio_client import Client

out = sys.argv[1]
import json
_cfg = {}
if os.path.exists("real/persons.json"):
    _cfg = json.load(open("real/persons.json")).get(os.path.basename(out), {})
prompt = os.environ.get("PERSON_PROMPT") or _cfg.get("prompt") or (
    "photorealistic full-body studio photograph of a fit athletic 28-year-old man facing the camera at a slight angle, "
    "standing upright with feet shoulder width apart and both arms held straight out in front of him at shoulder height, "
    "relaxed natural expression, clear detailed face, short dark brown hair, plain solid heather grey crew-neck t-shirt, "
    "plain solid black athletic shorts, white crew socks, minimalist solid black training shoes, "
    "dark charcoal seamless studio background, soft spotlight on a grey floor, natural skin texture, sharp focus, "
    "85mm lens, whole body visible from head to shoes with space around")
c = Client("black-forest-labs/FLUX.1-schnell")
r = c.predict(prompt=prompt, seed=int(os.environ.get("PERSON_SEED") or _cfg.get("seed", 23)), randomize_seed=False,
              width=1024, height=1024, num_inference_steps=4, api_name="/infer")
shutil.copy(r[0], out)
print("person ->", out)
