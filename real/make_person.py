"""Makes the trainer's photo with FLUX.1-schnell (Apache 2.0) on its free HuggingFace Space.
The photo is square and posed like the first frame of the movement, which is what Wan Animate copies best."""
import os, shutil, sys
from gradio_client import Client

out = sys.argv[1]
prompt = os.environ.get("PERSON_PROMPT") or (
    "photorealistic full-body photograph of a fit athletic 28-year-old man, standing upright, three-quarter view "
    "turned to the left, both arms extended straight forward at shoulder height, short dark brown hair, clear detailed face, natural eyes, plain heather "
    "grey crew-neck t-shirt with no print, plain black training shorts, white ankle socks, plain white sneakers "
    "with no logos or branding, dark charcoal studio background with a soft spotlight on a grey floor, natural skin texture, "
    "sharp focus, 50mm lens, the whole body visible from head to shoes with space around")
c = Client("black-forest-labs/FLUX.1-schnell")
r = c.predict(prompt=prompt, seed=int(os.environ.get("PERSON_SEED", "23")), randomize_seed=False,
              width=1024, height=1024, num_inference_steps=4, api_name="/infer")
shutil.copy(r[0], out)
print("person ->", out)
