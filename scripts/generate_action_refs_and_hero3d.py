#!/usr/bin/env python3
"""
1. Generate 3 additional multi-action studio reference images matching ref_plush_target.png:
   - ref_02_side_peek.png (peeking curiously from screen-left edge)
   - ref_03_greet_wave.png (center frame cute head tilt + paw wave hello)
   - ref_04_sad_tears.png (drooped ears, puppy-dog sad eyes with glistening tears, pout)
2. Upload ref_plush_target.png to Tripo and run high-detail image_to_model to get a dramatically
   cleaner, cuter, more accurate 3D hero mesh matching ref_plush_target.png!
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

KEY = os.environ["TRIPO_API_KEY"]
API = "https://api.tripo3d.ai/v2/openapi"
RENDER_DIR = Path("/Users/jupiter-mac/.gemini/antigravity/scratch/FluffyMonsterPet/assets/renders")
TRIPO_DIR = Path("/Users/jupiter-mac/.gemini/antigravity/scratch/FluffyMonsterPet/assets/tripo")
REF_HERO = RENDER_DIR / "ref_plush_target.png"

CHARACTER_DESC = (
    "the exact same adorable luxury Jellycat Pixar-style plush little monster toy: "
    "soft pastel mint-aqua ultra-fine silky plush fur covering round head, fluffy crown tuft, "
    "big cute round koala-like ears with smooth warm-taupe suede inner ears, chubby arms, stubby legs; "
    "warm butter-cream silky plush oval belly; bright rosy peach-pink plush cheeks, tiny cute pink heart nose, "
    "two small curved ribbed warm-cream horns on top of head; huge soulful glossy dark eyes with glowing "
    "warm golden-amber iris ring and bright catchlights nestled snugly in soft plush fur; "
    "warm creamy-beige studio backdrop (#EAD7BE), soft golden backlit fur halo, 85mm macro studio photography"
)

ACTION_PROMPTS = {
    "ref_02_side_peek": (
        f"Ultra-photorealistic studio macro photo of {CHARACTER_DESC}, "
        "shyly and curiously PEEKING OUT FROM THE FAR LEFT EDGE OF THE FRAME: only half of its fluffy round face, "
        "one cute ear, one tiny cream horn, and big curious sparkling eyes leaning inward from the left border "
        "looking right at the viewer with a tiny curious smile, the right two-thirds of the warm cream studio frame empty."
    ),
    "ref_03_greet_wave": (
        f"Ultra-photorealistic studio macro photo of {CHARACTER_DESC}, "
        "standing upright in the center of the frame, tilting its head playfully to one side, raising one chubby "
        "fluffy paw high up in the air WAVING HELLO warmly at the camera, beaming with a joyful wide smile and "
        "happy smiling eyes, ears perked cheerfully, tiny fluffy fur strands catching golden rim light."
    ),
    "ref_04_sad_tears": (
        f"Ultra-photorealistic studio macro photo of {CHARACTER_DESC}, "
        "looking deeply SAD AND LONELY after being ignored for a long time: its big fluffy ears drooping heavily "
        "downward, chubby shoulders hunched and slumped slightly downward, heartbreaking puppy-dog sad brows and "
        "soft furry upper eyelids angled downward, glistening crystal-clear tears welling up in the lower corners "
        "of its big glossy eyes, trembling downturned little pout, soft cool-warm twilight studio lighting."
    ),
}


def curl_json(method: str, path: str, payload: dict | None = None) -> dict:
    cmd = ["curl", "-sS", "-X", method, "-H", f"Authorization: Bearer {KEY}"]
    if payload is not None:
        cmd += ["-H", "Content-Type: application/json", "-d", json.dumps(payload)]
    cmd.append(f"{API}{path}")
    return json.loads(subprocess.check_output(cmd).decode("utf-8"))


def upload_image(path: Path) -> str:
    raw = subprocess.check_output([
        "curl", "-sS", "-X", "POST",
        "-H", f"Authorization: Bearer {KEY}",
        "-F", f"file=@{path}",
        f"{API}/upload",
    ]).decode("utf-8")
    res = json.loads(raw)
    token = res.get("data", {}).get("image_token")
    if not token:
        raise RuntimeError(f"Upload failed: {res}")
    print(f"[UPLOAD] {path.name} -> token={token[:16]}...", flush=True)
    return token


def main():
    tasks = {}

    # 1. Submit 3 action reference images
    for name, prompt in ACTION_PROMPTS.items():
        res = curl_json("POST", "/task", {"type": "generate_image", "prompt": prompt})
        tid = res.get("data", {}).get("task_id")
        if tid:
            tasks[name] = {"task_id": tid, "kind": "image", "status": "queued"}
            print(f"[SUBMIT IMG] {name} -> {tid}", flush=True)
        else:
            print(f"[ERR IMG] {name}: {res}", flush=True)

    # 2. Upload ref_plush_target.png and submit high-detail image_to_model!
    img_token = upload_image(REF_HERO)
    res3d = curl_json("POST", "/task", {
        "type": "image_to_model",
        "model_version": "v2.5-20250123",
        "file": {"type": "png", "file_token": img_token},
        "texture": True,
        "pbr": True,
        "texture_quality": "detailed",
        "geometry_quality": "detailed",
        "auto_size": False,
    })
    tid3d = res3d.get("data", {}).get("task_id")
    if not tid3d:
        # Fallback without geometry_quality if v2.5 rejects it
        res3d = curl_json("POST", "/task", {
            "type": "image_to_model",
            "model_version": "v2.5-20250123",
            "file": {"type": "png", "file_token": img_token},
            "texture": True,
            "pbr": True,
            "texture_quality": "detailed",
        })
        tid3d = res3d.get("data", {}).get("task_id")
    if tid3d:
        tasks["hero_from_ref"] = {"task_id": tid3d, "kind": "3d", "status": "queued"}
        print(f"[SUBMIT 3D] hero_from_ref -> {tid3d}", flush=True)
    else:
        print(f"[ERR 3D] {res3d}", flush=True)

    # 3. Poll all tasks concurrently and download as soon as each finishes!
    start = time.time()
    while True:
        all_done = True
        for name, info in tasks.items():
            if info["status"] in ("done", "failed"):
                continue
            data = curl_json("GET", f"/task/{info['task_id']}").get("data", {})
            st = data.get("status", "unknown")
            prog = data.get("progress", 0)
            print(f"[+{int(time.time()-start)}s] {name}: {st} {prog}%", flush=True)
            if st == "success":
                out = data.get("output", {})
                if info["kind"] == "image":
                    url = out.get("generated_image") or out.get("image")
                    if url:
                        dest = RENDER_DIR / f"{name}.png"
                        subprocess.check_call(["curl", "-sSL", "--max-time", "90", "-o", str(dest), url])
                        print(f"  -> Saved {dest.name} ({dest.stat().st_size // 1024} KB)", flush=True)
                else:
                    glb_url = out.get("pbr_model") or out.get("model") or out.get("base_model")
                    if glb_url:
                        dest = TRIPO_DIR / "monster_hero_ref3d.glb"
                        subprocess.check_call(["curl", "-sSL", "--max-time", "180", "-o", str(dest), glb_url])
                        print(f"  -> Saved {dest.name} ({dest.stat().st_size // 1024} KB)", flush=True)
                    prev_url = out.get("rendered_image")
                    if prev_url:
                        ext = ".png" if ".png" in prev_url.lower() else ".webp"
                        pdest = TRIPO_DIR / f"monster_hero_ref3d_preview{ext}"
                        subprocess.check_call(["curl", "-sSL", "--max-time", "60", "-o", str(pdest), prev_url])
                        print(f"  -> Saved {pdest.name}", flush=True)
                info["status"] = "done"
            elif st in ("failed", "cancelled"):
                print(f"[FAIL] {name}: {data}", flush=True)
                info["status"] = "failed"
            else:
                all_done = False

        if all_done or (time.time() - start > 420):
            break
        time.sleep(4)

    print("[ALL DONE]", flush=True)


if __name__ == "__main__":
    main()
