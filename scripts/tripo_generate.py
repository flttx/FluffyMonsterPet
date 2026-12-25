#!/usr/bin/env python3
"""
Tripo v2 OpenAPI Multi-Candidate Plush Monster Generator.
Generates 3 distinct Pixar-style mint-ice-blue & warm-cream plush monster candidates
in clean symmetrical A-pose, downloads GLB models + preview images.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

API_BASE = "https://api.tripo3d.ai/v2/openapi"
API_KEY = os.environ.get("TRIPO_API_KEY", "").strip()
OUT_DIR = Path("/Users/jupiter-mac/.gemini/antigravity/scratch/FluffyMonsterPet/assets/tripo")
OUT_DIR.mkdir(parents=True, exist_ok=True)

CANDIDATES = [
    {
        "name": "monster_v1_jellycat",
        "prompt": (
            "Adorable Pixar-style realistic plush little monster toy standing upright in a clean "
            "symmetrical A-pose with both short arms clearly separated away from the body at 35 degrees "
            "and feet slightly apart on flat ground. Soft mint-ice-blue fluffy shaggy plush fur on the "
            "head, back, arms, legs, small fluffy tail, and long cute floppy ears; warm creamy-vanilla "
            "velvety short fur on the round chubby belly and sweet face muzzle; two tiny rounded "
            "warm-cream horns on top of the head; big expressive dark glossy eyes, tiny soft button nose, "
            "gentle happy closed-mouth smile, cute soft cream paw pads. High-detail realistic plush fabric "
            "tufts, cute proportions, no pedestal, no base, no props, clean neutral A-pose."
        ),
        "negative_prompt": "pedestal, base, stand, extra limbs, asymmetric pose, arms touching torso, text, weapons, scary, ugly, low poly, smooth plastic",
    },
    {
        "name": "monster_v2_pixar_fluffy",
        "prompt": (
            "Cute huggable Pixar Monsters Inc inspired baby plush monster character in symmetrical "
            "standing A-pose, arms spread gently outward away from torso, standing on two stubby feet. "
            "Fluffy pastel mint-blue long wooly plush fur covering round pear-shaped body, big fluffy "
            "floppy lop ears hanging slightly outward, cute tuft of fur on crown, small round fluffy tail; "
            "warm cream-white soft plush belly patch and gentle muzzle; two tiny stubby ivory horns; "
            "large adorable eyes, subtle sweet smile, soft plush paw pads. Ultra-detailed realistic "
            "fuzzy plush fur texture, symmetrical character sheet model, no stand, no base, no accessories."
        ),
        "negative_prompt": "base, floor, pedestal, clothes, hat, scarf, asymmetric, arms glued to sides, creepy, sharp teeth, metallic",
    },
    {
        "name": "monster_v3_chibi_plush",
        "prompt": (
            "Photorealistic luxury plushie baby monster figurine in symmetrical standing A-pose, "
            "stubby arms held clearly out to the sides away from the body, chubby short legs apart. "
            "Soft pastel cyan-mint fluffy mohair plush fur with layered shaggy tufts, large expressive "
            "droopy fluffy ears, warm cream-colored velvety round tummy and cheek area, two tiny cute "
            "cream horns on forehead, big soulful glossy eyes, tiny pink-cream button nose, gentle smile, "
            "stubby fluffy tail. Studio quality realistic plush seam and fur detail, no base, no props."
        ),
        "negative_prompt": "pedestal, base, stand, props, background objects, asymmetric, arms down against body, scary, realistic human",
    },
]


def api_request(method: str, path: str, payload: dict | None = None) -> dict:
    url = f"{API_BASE}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json",
        "User-Agent": "TripoClient/1.0 (FluffyMonsterPet)",
    }
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code} on {path}: {body}") from e


def submit_text_to_model(cand: dict) -> str:
    # Try newest high-detail model versions first, falling back gracefully
    attempts = [
        {
            "type": "text_to_model",
            "model_version": "v3.0-20250815",
            "prompt": cand["prompt"],
            "negative_prompt": cand["negative_prompt"],
            "texture": True,
            "pbr": True,
            "texture_quality": "detailed",
            "geometry_quality": "detailed",
            "auto_size": False,
        },
        {
            "type": "text_to_model",
            "model_version": "v2.5-20250123",
            "prompt": cand["prompt"],
            "negative_prompt": cand["negative_prompt"],
            "texture": True,
            "pbr": True,
            "texture_quality": "detailed",
            "auto_size": False,
        },
        {
            "type": "text_to_model",
            "prompt": cand["prompt"],
            "negative_prompt": cand["negative_prompt"],
            "texture": True,
            "pbr": True,
        },
    ]
    last_err = None
    for payload in attempts:
        try:
            res = api_request("POST", "/task", payload)
            if res.get("code") == 0 and res.get("data", {}).get("task_id"):
                mv = payload.get("model_version", "default")
                print(f"[SUBMIT] {cand['name']} -> task_id={res['data']['task_id']} (version={mv})", flush=True)
                return res["data"]["task_id"]
            last_err = res
        except Exception as e:
            last_err = str(e)
            print(f"[WARN] {cand['name']} attempt failed ({payload.get('model_version', 'default')}): {e}", flush=True)
    raise RuntimeError(f"All submit attempts failed for {cand['name']}: {last_err}")


def download_file(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "FluffyMonsterPet/1.0"})
    with urllib.request.urlopen(req, timeout=180) as resp:
        dest.write_bytes(resp.read())


def main() -> int:
    if not API_KEY:
        print("ERROR: TRIPO_API_KEY not set", file=sys.stderr)
        return 1

    tasks = {}
    for cand in CANDIDATES:
        tid = submit_text_to_model(cand)
        tasks[cand["name"]] = {"task_id": tid, "status": "queued", "data": None}

    start = time.time()
    while True:
        all_done = True
        for name, info in tasks.items():
            if info["status"] in ("success", "failed", "cancelled", "unknown"):
                continue
            res = api_request("GET", f"/task/{info['task_id']}")
            data = res.get("data", {})
            st = data.get("status", "unknown")
            prog = data.get("progress", 0)
            info["status"] = st
            info["data"] = data
            print(f"[POLL +{int(time.time()-start)}s] {name}: status={st} progress={prog}%", flush=True)
            if st not in ("success", "failed", "cancelled", "unknown"):
                all_done = False

        if all_done:
            break
        if time.time() - start > 600:
            print("ERROR: Timeout waiting for Tripo tasks", file=sys.stderr)
            return 2
        time.sleep(5)

    manifest = {}
    for name, info in tasks.items():
        data = info["data"] or {}
        out = data.get("output", {})
        manifest[name] = {
            "task_id": info["task_id"],
            "status": info["status"],
            "output_keys": list(out.keys()),
        }
        if info["status"] != "success":
            print(f"[FAIL] {name}: {data}", flush=True)
            continue

        glb_url = out.get("pbr_model") or out.get("model") or out.get("base_model")
        if glb_url:
            glb_path = OUT_DIR / f"{name}.glb"
            download_file(glb_url, glb_path)
            manifest[name]["glb_path"] = str(glb_path)
            manifest[name]["glb_size_kb"] = round(glb_path.stat().st_size / 1024, 1)
            print(f"[SAVED] {glb_path} ({manifest[name]['glb_size_kb']} KB)", flush=True)

        img_url = out.get("rendered_image")
        if img_url:
            img_path = OUT_DIR / f"{name}_preview.webp"
            if ".png" in img_url.lower():
                img_path = OUT_DIR / f"{name}_preview.png"
            download_file(img_url, img_path)
            manifest[name]["preview_path"] = str(img_path)
            print(f"[SAVED] {img_path}", flush=True)

    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("[DONE] Manifest written to", OUT_DIR / "manifest.json", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
