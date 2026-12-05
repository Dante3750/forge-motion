import json, urllib.request, urllib.parse
seen = set()
for q in ("Wan2.2-Animate", "wan-animate", "Wan Animate", "animate-14b", "wan2.2 animate", "Wan-Animate"):
    url = "https://huggingface.co/api/spaces?search=" + urllib.parse.quote(q) + "&sort=likes&direction=-1&limit=40"
    for s in json.load(urllib.request.urlopen(url)):
        if s["id"] in seen: continue
        seen.add(s["id"])
        try:
            d = json.load(urllib.request.urlopen("https://huggingface.co/api/spaces/" + s["id"]))
            rt = d.get("runtime", {}); hw = (rt.get("hardware") or {}).get("current")
            print(f'{s.get("likes",0):5} {rt.get("stage")!s:12} {hw!s:14} {s["id"]}', flush=True)
        except Exception as e:
            print("  ?", s["id"], e)
