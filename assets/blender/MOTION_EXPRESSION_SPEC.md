# FluffyMonsterPet — Motion, Facial Expression & Real-Time Plush Parity Spec

> Target Asset: `assets/tripo/round_apose/plush_portrait/round_plush.blend` -> `web-studio/assets/fluffy_monster_round.glb`  
> Live Viewer: `http://127.0.0.1:8327/` (`web-studio/src/`)  
> Visual Targets: `plush_portrait/{portrait,face,wave,poses,full}.png` + `assets/renders/{ref_plush_target,ref_02_side_peek,ref_03_greet_wave,ref_04_sad_tears}.png`

---

## 0. Key Architecture Deltas & Open-Source References

### Critical Migration Deltas (`fluffy_monster_refined.glb` -> `fluffy_monster_round.glb`)
1. **No separate `Nose`, `Smile`, `Philtrum`, `Brow_L/R` meshes**: In `round_plush.blend`, facial markings and nose/brow/smile creases are baked into `MonsterBody` geometry + `COLOR_0` (`Coat`) + `_fur_data.a` (roughness). `web-studio/src/face.js` must guard optional lookups and **never** assume legacy separate face meshes exist.
2. **No legacy T-pose sign/rotation hacks**: Remove the runtime quaternion hacks in `web-studio/src/app.js` (lines 285–325: `Ear_` slerp inversion, `Head` sad pitch offset, `Arm_1/2` roll/pitch correction) once `export_round_web.py` exports clean rest-relative tracks calibrated to the 40° downward A-pose.
3. **Single-primitive eyes**: `Eye.L` / `Eye.R` at Blender `(±0.0801, -0.121, 0.644)` / Three.js `(±0.0801, 0.644, +0.121)`, radius `0.0595 m`, consolidated to **1 primitive / 1 material** (`Mat_Eye`) each with polar `TEXCOORD_0` centered `(0.5, 0.5)` at pupil pole, smooth spherical normals, and linear `COLOR_0` (`Iris` Pupil/Amber-Iris/Limbus/Sclera).
4. **Coordinate Conversion**: Blender `(x, y, z)` maps to glTF/Three.js `(x, z, -y)` (character faces `-Y` in Blender, `+Z` in Three.js; `+X` = character's Left / viewer's Right, `-X` = character's Right / viewer's Left). Custom `_FUR_FLOW` is converted to glTF Y-up `(x, z, -y)` strictly tangent to `NORMAL` (`|dot| < 1e-3`).

### Open-Source References Adopted
- **Lighting & Value Audit**: `scenario-labs/skills` (`scenario-blender-lighting-rendering`) — already verified in `plush_portrait/lighting_review.json` (key `44°/50°`, target face fur p10–p90 luminance ratio `2.4–2.9×`).
- **Hair/Fur Scattering**: `refs_opensource/ShellFurURP_Marschner.hlsl` & `ShellFurURP_Specular.hlsl` (`maajor/Marschner-Hair-Unity`, MIT) — Yan/Marschner R + TT + TRT fiber scattering approximation (`F0 = 0.0465`, cuticle shift) simplified for real-time WebGL.
- **glTF Export Hygiene**: `funwithtriangles/blender-to-threejs-export-guide` & `img2threejs/plugin-character` — 4 normalized weights/vertex, `export_force_sampling=True`, clean NLA strips, morph normal export.
- **Animation & Facial Rules**: Disney 12 Principles adapted for high-head-ratio plush/chibi characters + Apple ARKit/FACS Action Units (`AU1, AU4, AU6, AU12, AU15, AU25/26, AU45`).

---

## 1. Rigging Strategy (Tripo Auto-Rig + Secondary Facial Rig), Bounds & Curve Helpers (`@rig-animator`)

### 1.0 Tripo Auto-Rigging First (User Directive: "tripo能绑骨的就调用tripo绑骨")
`TRIPO_API_KEY` is set in the environment and `assets/tripo/round_apose/task.json` contains the original generation task ID:
- `original_model_task_id`: `ddbce651-3514-47d4-be70-45342446750b` (`v3.5-20261108`, status `success`).

**Recommended Tripo-First Hybrid Pipeline**:
1. **Pre-Rig Check (`rig-check` / `animate_prerigcheck`)**:
   - Preferred: Upload the sculpted decimated `MonsterBody` GLB via Tripo File Upload API (`file_token`) so Tripo auto-rigs the **exact** sculpted round silhouette (fallback: run directly on `ddbce651-3514-47d4-be70-45342446750b` and transfer weights via Blender `DATA_TRANSFER` nearest-face-interpolated).
   - v2 endpoint: `POST https://api.tripo3d.ai/v2/openapi/task` with `{"type": "animate_prerigcheck", "original_model_task_id": "<task_id>"}` (or v3 `POST https://openapi.tripo3d.ai/v3/animations/rig-check` with `{"input": "<task_id_or_file_token>"}`).
   - Confirm `riggable == true` and `rig_type == "biped"`.
2. **Auto-Rig (`rig` / `animate_rig`)**:
   - Call Tripo Auto-Rig (v2 `{"type": "animate_rig", "original_model_task_id": "...", "out_format": "glb", "model_version": "v2.0-20250506"}` or v3 `POST https://openapi.tripo3d.ai/v3/animations/rig` defaulting to Rig v3.0 biped) -> download the rigged GLB (cache under `assets/tripo/round_apose/tripo_rigged.glb` so subsequent Blender iterations don't re-spend credits!).
   - Optional: Call `animate_retarget` (`preset:walk`, `preset:idle`, `animate_in_place: true`) to harvest organic root/hip/limb motion curves if desired.
3. **Hybrid Merge in Blender (`scripts/export_round_web.py`)**:
   - Adopt Tripo's **biped core/limb skeleton & neural skin weights** (`Pelvis/Spine/Chest/Head`, `Arm_L/R` shoulder-upper-forearm-paw, `Leg_L/R` thigh-shin-foot), remapping Tripo bone names into our canonical `MonsterRig` 33-joint contract (`Root, Pelvis, Spine, Chest, Head, Arm_L_1/2, Paw_L, Arm_R_1/2, Paw_R, Leg_L, Shin_L, Foot_L, Leg_R, Shin_R, Foot_R, ...`).
   - Preserve & parent our **Blender secondary/facial bones** onto Tripo's `Head` and `Pelvis`: `Ear_L_1/2`, `Ear_R_1/2`, `Eye_L/R`, `EyelidTop/Bot_L/R`, `Tear_L/R`, `HappyMouth`, `SadMouth`, `Tail`, `Tail_2` (Tripo's biped rig does not rig separate plush eyeballs, eyelids, tears, mouths, or floppy ear chains).
   - Keep `COLOR_0`, `_FUR_DATA`, `_FUR_FLOW`, 8+ facial shape keys, and strict 4-bone normalized weights per vertex. If Tripo `prerigcheck` returns `riggable: false`, document the API response and fall back to the 33-joint `RoundRig` weights.

### 1.1 Safe Joint Limits for 40° Downward A-Pose (Zero Clipping)
Rest geometry has arms sloping downward ~34° (upper) to ~53° (forearm/paw) with tight flank clearance (`arm-rib gap`). **Never dump >42° of upward lift solely onto `Arm_*_1`.** Distribute elevation across the chain (matching the clean shoulder in `plush_portrait/wave.png`):

| Bone | Safe Pitch (X, deg) | Safe Lift/Roll (Y, deg) | Safe Fwd/Yaw (Z, deg) | Notes |
|---|---:|---:|---:|---|
| `Arm_L_1` / `Arm_R_1` | `-12 .. +14` | `-10 (down) .. +38 (up)` | `-8 (back) .. +26 (fwd)` | Downward tuck (`< -6°`) **must** pair with `fwd >= +12°` so inner arm clears belly! |
| `Arm_L_2` / `Arm_R_2` | `-10 .. +18` | `-10 .. +36 (up)` | `0 .. +24 (in/fwd)` | Carries 45–50% of total wave elevation + wave oscillation (`±10..14°`). |
| `Paw_L/R` (optional*) | `-8 .. +12` | `-14 .. +14` | `-8 .. +10` | If kept as separate child bone of `Arm_*_2`, adds crisp `±11°` wave follow-through. |
| `Leg_L` / `Leg_R` (sit) | `-58 .. +22` | `-6 .. +6` | `±10 .. ±16 (outward)` | Sitting (`-52..-58°` X) **must** include outward splay `±12..15°` Z + forward hip offset `(±0.015, -0.032, +0.020)m` so paws sit flat in front of belly without clipping. |
| `Head` | `-12 (up) .. +14 (down)` | `-14 .. +14 (tilt)` | `-22 .. +22 (turn)` | Heavy plush head: ease-in/out slowly (`0.22–0.35s`), never snap in 2 frames. |
| `Eye_L` / `Eye_R` | `-12 (up) .. +10 (down)` | `0` | `-16 .. +16 (yaw)` | Weightless: darts in `0.04–0.06s` (1–2 frames at 30fps) **before** `Head` rotates. |
| `Ear_*_1` / `Ear_*_2` | `-12 (fwd) .. +14 (back)` | `-32 (droop) .. +20 (perk)` | `-8 .. +10` | Base (`Ear_*_1`) leads; tip (`Ear_*_2`) lags and amplifies by `0.55–0.75×`. |
| `Tail` | `-10 .. +14` | `-8 .. +8` | `-26 .. +26 (wag)` | High-frequency joyful wag (`2.5–3.8 Hz`), damped lag after hops/steps. |

> *Note on bone contract*: Keep existing `MonsterRig` bone names (`Root, Pelvis, Spine, Chest, Head, Ear_L_1/2, Ear_R_1/2, Eye_L/R, EyelidTop/Bot_L/R, Tear_L/R, HappyMouth, SadMouth, Arm_L_1/2, Arm_R_1/2, Leg_L/R, Tail`). Adding optional leaf/sub-bones (`Paw_L/R`, `TailTip`, `Shin_L/R`) is backwards-compatible with `app.js`/`groom.js` as long as existing names are preserved and max 4 skin weights/vertex is maintained.

### 1.2 Universal Plush Motion Rules (Apply to ALL 11 Clips)
1. **Sampling Rate**: Bake at **every frame** (`step = 1`, 30 fps) for short/snappy sections (blinks, saccades, chomps, hops) or at least `step = 1` across all clips (`export_optimize_animation_size=True` compresses static keys automatically, while 2-frame stepping blurs 65ms fast blinks!).
2. **Eyes-Lead-Head Rule**: Whenever the character shifts gaze or turns its head:
   - `t + 0.00s`: Eyes saccade to target (`dur = 0.05s`, cubic ease-out).
   - `t + 0.08–0.12s` (2–4 frames later): `Head` begins turning (quintic/smootherstep ease-in-out, `dur = 0.28–0.45s`), with optional subtle overshoot (`+8%`) and settle (`0.12s`).
   - `t + 0.14–0.18s`: `Spine`/`Chest` follows gently (`30–45%` of head yaw).
   - Optional **transition blink** placed right as the head starts turning to make the look-shift feel organic.
3. **Cascading Overlapping Action (Phase Offsets)**:
   - **Body -> Head**: `Head` lags `Pelvis/Root` vertical bounce & roll by `Δφ = 0.45–0.65 rad` (`~0.06–0.09s`, 2–3 frames).
   - **Head -> Ear Base -> Ear Tip**: `Ear_*_1` lags `Head` by `Δφ = 0.70–0.90 rad` (`~0.09–0.12s`, 3 frames); `Ear_*_2` lags `Ear_*_1` by another `Δφ = 0.50–0.65 rad` (`~0.06–0.08s`, 2 frames).
   - **Upper Arm -> Forearm -> Wrist/Paw (Wave)**: `Arm_2` lags `Arm_1` by `Δφ = 0.9–1.2 rad` (`~0.10–0.14s`, 3–4 frames), creating a soft figure-8 / arc wave instead of a rigid metronome stick.
   - **Body -> Tail**: `Tail` lags `Pelvis` by `Δφ = 0.85–1.1 rad` (`~0.10–0.14s`).
4. **Breathing Curve (Asymmetric Organic Sine)**:
   - Real plush breathing is NOT a symmetric `sin(ωt)`: inhale is slightly quicker (`~42%` of cycle), brief buoyant peak hold, exhale is slower/softer (`~58%`).
   - Formula: `breathe(u) = 0.5 - 0.5 * cos(2π * pow(u % 1.0, 0.82))` (period `1.6–2.1s` happy, `2.2–2.6s` calm, `2.8–3.4s` sad sigh).
   - Couples: `belly_breathe` (`0.45–0.65`), `Chest` micro-pitch (`+1.2°`), subtle `Spine` squash/stretch (`scale_xy = 1 + 0.011*b`, `scale_z = 1 - 0.006*b`), and micro shoulder lift (`+1.5°`).
5. **Anticipation & Cushioning**:
   - Every major impulse (step-out, wave lift, jump, surprise hop, sit-down, stand-up) needs a `0.10–0.20s` opposite-direction **anticipation** (squash down `-0.012..-0.022m` + counter-roll) and a cushioned **overshoot + settle** (`~10–15%` past target, damped over `0.15–0.25s`).
   - Reusable helper: `overshoot_ease(t, k=1.35)` (ease-out-back) for joyful pops, `smootherstep(t) = t^3(t(6t-15)+10)` for plush pillowy stops.

---

## 2. Choreography Blueprint for All 11 Animation Clips (`@rig-animator`)

### Clip 01: `01_intro_peek_walk_greet` (6.80 s) — Hero Signature Sequence
> **Hero Still Lock (`?pose=peek`)**: `app.js` freezes this clip at **`t = 1.28 s`** with the rounded partition edge at Three.js `x = -0.73` (`cylinder center -1.41, radius 0.68`). At `t = 1.28 s`, the character MUST match `ref_02_side_peek.png` cleanly: `Root.x ≈ -0.45 m` (pillar-side ear softly grazing `x ≈ -0.73` without penetrating), eyes **open** (no blink at `1.20–1.38s`), curious head tilt toward viewer, gentle shy smile!

| Segment | Time (s) | Choreography & Motion Curves | Face & Ears |
|---|---:|---|---|
| **A1. Hidden Anticipation** | `0.00–0.30` | Tucked behind pillar (`Root.x = -1.06 m`), slight coiled crouch (`Root.z = -0.015 m`), leaning slightly away before leaning out. | Neutral-curious; eyes already darting toward `+X` (`+10°`) at `t = 0.22s`. |
| **A2. Shy Lean-In Peek** | `0.30–1.05` | `smootherstep` slide to `Root.x = -0.46 m` with slight deceleration hesitation at `0.70s` (shy double-check!). **Head leads body** slightly past torso (`Spine` roll `+6°`, `Head` roll `+9.5°`, pitch `-2.5°`, yaw `-6°`). | **Eyes lead head**: gaze sweeps right (`+12°`) -> settles toward viewer (`-4°`) at `1.00s`. Pillar-side ear (`Ear_R`) softly tucked (`lift -7°`, `back +9°`); open-side ear (`Ear_L`) curious perk (`+9°`, tip `+5°`). Gentle shy smile (`smile_big = 0.36`, `brow_happy = 0.32`, `mouth_ooh = 0.10`). |
| **A3. Hero Peek Hold & Scan** | `1.05–1.72` | **Includes `t = 1.28s` hero still!** Micro breathing sway (`±0.014m`), shy posture (`Arm_L/R` relaxed down-inward, `fwd +10..14°`). Quick natural blink at `t = 1.50s` (`close 65ms, open 115ms`). | Eyes hold warm contact at `1.28s`, then micro-saccade `(-5° -> +4°)` at `1.42s` right before the blink at `1.50s`. |
| **B. Discovery Beat** | `1.72–2.35` | Spots the user! `1.72–1.84s`: tiny upward surprise micro-pop (`Root.z +0.022m`), `Head` levels & pitches up `-4°`, both ears **perk sharply** (`+15°`, tip lags 2 frames to `+20°` then settles). `2.10–2.35s`: anticipation squash (`Root.z -0.016m`) & weight shift to left leg before first step. | `brow_happy` jumps `0.35 -> 0.80`, `smile_big` `0.36 -> 0.72`, tiny happy `mouth_ooh` `0.25 -> 0.0`, bright cheek raise (`cheek_puff 0.30`). |
| **C. Waddle Walk-In** | `2.35–4.95` | 6 plump chibi steps (`~0.43s/step`) from `Root.x = -0.46 -> 0.00 m`, easing gently in & out (`smootherstep`). **Authentic plush waddle**: <br>• **Weight shift**: `Pelvis` rolls `±7.5°` toward planted foot (`sin(φ)`), `Spine` counter-rolls `-3.5°` (`φ - 0.35`), `Head` lags `-2.5°` (`φ - 0.65`) while staying aimed toward camera (`yaw` compensates `Root` turn `14° * sin(π*wt)`).<br>• **Contact vs Passing**: Non-sinusoidal vertical arc — quick cushion dip at foot plant (`-0.008m`), rounded lift at passing (`+0.032m`, `pow(abs(sin(φ)), 0.75)`).<br>• **Asymmetric Foot Swing**: Planted leg pushes back smoothly (`0 -> -15°`), swinging leg lifts quicker forward (`+20°`).<br>• **Counter-Arm Swing**: Arms swing opposite legs (`fwd ±12°`, lift `-4°..+4°`, forearm lags `0.5 rad`). | Blink on stride 3 (`t = 3.65s`). Ears bounce with `Δφ = 0.85 rad` lag (`±9°` base, `±13°` tip). Tail wags enthusiastically at 2× step frequency (`±16°`). Warm growing smile (`smile_big 0.60 -> 0.78`). |
| **D. Joyful Wave & Settle** | `4.95–6.80` | `4.95–5.18s`: cushioned stop + mini anticipation dip (`-0.014m`) + shift weight to character's left (`Pelvis` roll `+4°`).<br>`5.18–6.35s`: joyful mini-hop (`+0.024m`) into **cascading wave** on `Arm_R` (viewer's left): `Arm_R_1` lifts to `+36°` (`fwd +16°`), `Arm_R_2` lags 3 frames lifting `+30°` and oscillating `±13°` (2.5 cycles), head tilts playfully (`+7.5°` roll, `-3.5°` pitch).<br>`6.35–6.80s`: soft pillowy return to `02_idle_happy` neutral pose. | Duchenne smile (`smile_big 0.90`, `cheek_puff 0.48`, `EyelidBot -16°`), smooth `HappyMouth` bloom (`0.0 -> 0.95 -> 0.0`, no snap), happy blink at `6.10s`. |

### Clip 02: `02_idle_happy` (3.20 s, seamless loop)
- **Body**: 2 asymmetric breathing cycles (`1.6s` each) + 1 gentle horizontal weight-shift sway (`Pelvis` roll `±2.2°`, `Spine` counter-roll `∓1.3°`, `Head` lagged tilt `±3.5°` with `Δφ = 0.55 rad`). Tiny micro-bounce (`+0.005m`) at sway midpoints.
- **Arms/Ears/Tail**: Arms float softly with breath (`lift -4° -> +1°`, `fwd +5° ± 3°`); ears bob softly (`+4° ± 4.5°`, base lags breath `0.5 rad`, tip lags `1.0 rad`); tail happy sway (`±15°`, 2 cycles/loop).
- **Face**: Natural asymmetric blink at `t = 1.85s` (`65ms` close, `35ms` hold, `115ms` open). Two tiny eye saccades (`t = 0.70s` `+2.5°`, `t = 2.45s` `-2.0°`, returning smoothly by `3.20s`). Soft baseline Duchenne smile (`smile_big 0.38 + 0.08*breathe`, `brow_happy 0.25`, `EyelidBot -4°`).

### Clip 03: `03_idle_lonely_calm` (4.00 s, seamless loop)
- **Acting**: Calm curiosity — looks gently left, pauses, hears a soft sound (ear twitch), looks right, returns.
- **Eye-Leads-Head**:
  - `t = 0.55s`: `Eye_L/R` dart left (`+9°` in `0.05s`) -> `t = 0.67s`: `Head` follows (`+7°` yaw, `+2.5°` roll over `0.45s`).
  - `t = 1.95s`: Transition blink (`1.92–2.10s`) while eyes dart right (`-8°`) -> `Head` follows (`-6.5°` yaw) at `2.05s`.
  - `t = 2.55s`: Asymmetric **ear double-twitch** (`Ear_L` flicks `+14°` in `0.12s`, bounces `+6°`, settles; `Ear_R` only reacts `+3°`).
- **Face**: Soft neutral-warm mouth (`smile_big 0.16`), relaxed breathing (`2.0s` cycle), slower tail sway (`±7°`).

### Clip 04: `04_idle_lonely` (4.20 s, seamless loop)
- **Acting**: Wistful standing slump with a heavy sigh and one brief hopeful glance upward.
- **Body**: Lowered center (`Root.z = -0.018m`), `Spine` slumped forward (`+6.5° + 2.5°*sigh`), arms tucked slightly forward (`fwd +14°`, `lift -7°`).
- **Sigh (`0.25–1.55s`)**: Slow inhale lift (`0.25–0.85s`) -> heavy drop exhale (`0.85–1.55s`) with shoulders & ears sinking extra `-5°`.
- **Hopeful Glance (`2.55–3.55s`)**: `Eye_L/R` lift upward first (`-7°` pitch at `2.55s`) -> `Head` raises `0.10s` later (`+8° -> -2°`) -> ears half-perk (`-16° -> -7°`) -> slow blink at `3.30s` -> gently sinks back down.
- **Face**: `brow_sad 0.72`, `mouth_frown_sad 0.68`, `SadMouth 0.62`, outer upper-lid droop (`EyelidTop` pitch `+16°`, roll `±11°`).

### Clip 05: `05_idle_sad` (4.50 s, seamless loop; hero still at `t = 1.50 s`)
> **Hero Still Lock (`?pose=sad`)**: Must closely match `ref_04_sad_tears.png` at `t = 1.50 s` (eyes open and glistening, NOT mid-blink!).
- **Seated Pose**: `Root.z = -0.052m`, `Pelvis` pitch `+6°`; `Leg_L/R` translated `(±0.016, -0.036, +0.022)m` and rotated `(-56°, 0°, ±14°)` so round tan paw pads face forward/up cleanly. `Arm_L/R` brought softly forward (`lift -6°`, `fwd +20°`, forearm `lift -4°`, `fwd +14°`) resting beside the cream belly with zero clipping.
- **Sniffles (`t = 1.15s` and `t = 3.15s`)**: Sharp inhale hitch (`0.14s` up, `0.28s` settle): `Root.z +0.007m`, `Spine` hunch `+2.5°`, `Head` tiny recoil `-2.2°`, shoulders shrug `+4°`, ears twitch `+3°` then droop heavy (`-28°` base, `-14°` tip, `back +5°`).
- **Micro Lip/Chin Quiver**: Right before each sniffle (`t = 0.80–1.15s` & `2.80–3.15s`), subtle `6.5 Hz` quiver on `mouth_frown_sad` (`0.94 + 0.05 * sin(2π * 6.5 * t) * env`) + tiny `SadMouth` Z jitter (`±0.0008m`).
- **Eyes & Tears**: Slow heavy sad blink at `t = 2.35s` (`close 95ms, hold 60ms, open 165ms` — clears `t = 1.50s` cleanly!). `EyelidTop` pitched `+26°` and rolled outward `±20°` (`/ \`); `EyelidBot` lifted `-6°` to cradle tears. `Tear_L/R` meniscus stays full & glistening (`scale 1.0–1.14`) while teardrop slowly wells and slides `-0.006m` on each sniffle cycle.

### Clip 06: `06_react_pet_happy` (2.60 s)
- **0.00–0.28s (Lean-In Anticipation)**: Character senses the hand -> tiny lift of head (`-5°`) and ears perk (`+6°`) to meet the pet.
- **0.28–2.10s (Purring Nuzzle)**: Soft squash (`Root.z -0.014m`, `Spine` squash `1.028/0.980`), head nuzzles upward/sideways in a smooth figure-8 (`pitch -8°`, `roll ±8.5°`, `yaw ±5°` at `~1.8 Hz`), **high-frequency chest purr** (`6.5 Hz` micro-pulse on `belly_breathe` ±0.12 & `Chest` pitch ±0.6°), ears flatten happily backward/soft (`lift -8°`, `back -12°`), paws curl up joyfully (`lift +16°`, `fwd +14°`), tail wags rapidly (`3.5 Hz`, `±24°`).
- **Face**: Blissful crescent squint (`EyelidTop +46°`, `EyelidBot -38°`, `smile_big 0.92`, `cheek_puff 0.65`, `brow_happy 0.72`).
- **2.10–2.60s (Dreamy Settle)**: Gradual un-squint (slow eye-open `0.25s`) back to happy idle.

### Clip 07: `07_react_tickle_laugh` (2.40 s)
- **0.00–0.18s (Tickle Flinch Anticipation)**: Quick inward curl (`Spine` pitch `+5°`, shoulders draw up `+8°`, brief startled blink).
- **0.18–1.95s (Giggle Squirm)**: Energetic alternating bounce (`Root.z` up to `+0.042m` at `3.2 Hz`), `Spine` twist/roll (`±8°` / `±7°`) with `Head` counter-lag (`Δφ = 0.6 rad`), alternating playful foot kicks (`Leg_L/R ±16°`) and safe arm flaps (`Arm_1` `lift +14° ± 10°`, `Arm_2` `+16° ± 12°`, `fwd +16°`), ears flapping wildly with `0.8 rad` lag.
- **Face**: Wide joyful laugh (`HappyMouth` pulsing `0.75–1.0` synced to giggle cadence, `mouth_open_laugh 0.65–1.0`, `smile_big 0.95`, `cheek_puff 0.75`, happy crescent squint `EyelidTop +34°`, `EyelidBot -38°`).
- **1.95–2.40s**: Soft catch-breath exhale + happy settle.

### Clip 08: `08_react_poke_surprise` (1.60 s)
- **0.00–0.09s (Coil Squash)**: Fast anticipation dip (`Root.z -0.016m`, `Spine` squash) — sells the springiness!
- **0.09–0.58s (Startled Hop)**: Snappy jump (`Root.z +0.072m`, `Root.y +0.032m` slight recoil back), `Spine` arches `-7°`, arms pop out/up safely (`Arm_1 +24°`, `Arm_2 +14°`), ears shoot straight up (`+18°`, tips `+24°` 2 frames later!), wide surprised eyes (`EyelidTop -4°` tiny widen, `brow_happy 0.90`, `mouth_ooh 0.92`).
- **0.58–1.18s (Land + Curious Tilt)**: Cushioned squash landing (`-0.012m` at `0.62s`), eyes dart toward poke area (`t = 0.64s`), `Head` follows with adorable curious tilt (`roll +13°` at `0.74s`), one ear slightly higher than the other (`+12°` vs `+5°`).
- **1.18–1.60s**: Relieved quick blink (`t = 1.25s`), `mouth_ooh` eases into gentle smile (`0.35`), smooth settle.

### Clip 09: `09_react_feed_chomp` (2.60 s)
- **0.00–0.26s (Eager Lean & Cup)**: Leans forward (`Spine +7°`), arms cup gently toward mouth (`Arm_1` `lift -4°`, `fwd +24°`; `Arm_2` `lift +14°`, `fwd +20°`), eyes lock downward onto treat (`pitch +6°`).
- **0.26–1.56s (3 Juicy Chomps + Chew)**:
  - Each bite (`~0.42s`): wide open anticipation (`0.14s`, `mouth_open_laugh 0.85`, `HappyMouth 0.90`, `Head` up `-4°`) -> **snappy close** (`0.08s`, `mouth_open_laugh 0.05`, `Head` nods `+5°`, `cheek_puff` swells to `0.72`!) -> `0.20s` happy munch wobble (`Head` roll `±4°`, `cheek_puff` alternating `0.55–0.75`).
  - Ears bounce rhythmically on every chomp (`+10°`, lagged 2 frames).
- **1.56–1.74s (Swallow & Squash Anticipation)**: Quick gulp nod + crouch (`Root.z -0.018m`).
- **1.74–2.60s (Yummy Celebration Hop)**: Joyful hop (`Root.z +0.078m`), arms raised in victory (`Arm_1 +32°`, `Arm_2 +22°`), crescent happy eyes (`EyelidBot -28°`), fast tail wag (`±22°`), cushioned landing (`2.32s`) & settle.

### Clip 10: `10_react_comfort_heal` (3.20 s)
- **0.00–0.65s (Seated Sadness)**: Matches `05_idle_sad` seated pose, drooped ears (`-26°`), full sad brows (`1.0`), `SadMouth 0.95`, `Tear_L/R` visible.
- **0.65–1.30s (Touched & Lifted Spirits)**: Eyes lift first (`t = 0.65s`, `-6° -> 0°`) -> `Head` raises (`t = 0.78s`), ears twitch upward (`-26° -> -8°`), **smooth tear evaporation** (`Tear` scale `1.0 -> 0.001` smoothly over `0.90–1.50s` — NO sudden pop!), `SadMouth` & `mouth_frown_sad` crossfade out cleanly (`0.95–1.55s`) BEFORE `HappyMouth` fades in (`1.75–2.20s`) so sad and happy mouths **never overlap**!
- **1.30–2.15s (Natural Push-Off Stand-Up)**: Weight shifts slightly forward (`Spine +12°` at `1.45s`) as legs swing smoothly from seated `-54°` down to planted `0°` (`1.35–1.95s`) and `Root.z` rises `-0.050m -> 0.0m` with subtle hip sway. Relieved blink at `1.65s`.
- **2.15–3.20s (Joyful Recovery Hop & Glow)**: Small joyful hop (`+0.040m` at `2.35s`), ears perk `+14°`, radiant Duchenne smile (`smile_big 0.90`, `cheek_puff 0.52`, `EyelidBot -26°`), wagging tail (`±20°`), cushioned settle.

### Clip 11: `11_react_wave` (2.20 s; hero still at `t = 1.10 s`)
> **Hero Still Lock (`?pose=wave`)**: Matches `ref_03_greet_wave.png` at `t = 1.10 s` (arm high & open, wide Duchenne smile + happy open mouth/tongue, ears up, eyes open & lively!).
- **0.00–0.20s (Anticipation)**: Micro crouch (`Root.z -0.012m`), `Pelvis` shifts weight slightly to character's left (`+X`, roll `+3.5°`), waving arm (`Arm_R`, viewer's left) dips subtly `-4°` before lifting.
- **0.20–0.62s (Cascading Lift)**: `Arm_R_1` arcs up to `lift +35°`, `fwd +16°`; `Arm_R_2` lags 3 frames (`0.10s`) lifting to `+30°`, `fwd +10°`; `Head` tilts playfully (`roll +6.5°`, `pitch -3.5°`, `yaw -3°`); subtle excited bounce (`Root.z +0.018m`).
- **0.62–1.65s (2.5 Expressive Wave Cycles)**:
  - `Arm_R_1` small driving sway (`±5°` at `2.4 Hz`); `Arm_R_2` lagged larger arc (`±14°`, `Δφ = 1.05 rad`); optional `Paw_R` extra `±10°` (`Δφ = 1.6 rad`).
  - `Arm_L` relaxed soft balance (`lift -4°`, `fwd +6°`, subtle counter-sway `±2°`).
  - Ears perked (`+12°` base, `+16°` tip) with joyful lagged wobble (`±4°`). Tail wags rapidly (`±18°`).
  - **At `t = 1.10s`**: Arm right near open outer wave apex, eyes open & bright, `HappyMouth = 0.95`, `smile_big = 0.90`, `cheek_puff = 0.46`, `EyelidBot = -16°`.
- **1.65–2.20s (Cushioned Settle)**: Smooth `smootherstep` return (`Arm_R_1` lowers slightly ahead of `Arm_R_2` — follow-through!), happy blink at `1.85s`, `HappyMouth` smoothly closes (`1.70–2.05s`) into resting smile.

---

## 3. Natural Facial Expression Rules (`@rig-animator` + `@web-renderer`)

### 3.1 Blink Timing & Asymmetry (No Robotic Triangle Waves!)
Replace symmetric `cos^2` blinks in `export_round_web.py` with a true asymmetric blink curve (sampled every frame at 30 fps):
- **Standard Happy/Curious Blink (`~215 ms` total)**:
  - **Fast Close**: `65 ms` (2 frames) — `ease_in_quad(t / 0.065)` (`EyelidTop` `0° -> +78°`, `EyelidBot` subtle rise `0° -> -10°` to meet upper lid!).
  - **Closed Hold**: `35 ms` (1 frame) at `1.0`.
  - **Soft Open**: `115 ms` (3.5 frames) — `1.0 - ease_out_cubic(t / 0.115)`.
  - **Subtle Left/Right Asymmetry**: Offset `EyelidTop_R` by `+12–16 ms` (subtle organic feel, imperceptible as desync yet breaks CG rigidity).
- **Sad/Heavy Blink (`~320 ms`)**: `95 ms` close, `60 ms` hold, `165 ms` slow heavy open.
- **No Popping Eyelids**:
  - In legacy `face.js`: `mesh.visible = bone.quaternion.angleTo(rest) > 0.34` caused a **harsh binary pop** when eyelids crossed `~19.5°`!
  - **Fix**: Position `MonsterEyelidTop/Bot` at rest tucked cleanly **inside** the upper/lower orbital socket recess (`~2–3 mm` behind the outer plush rim, rotated `-88°` / `+84°`), and keep them **always smoothly animated** (or fade/tuck via bone rotation & subtle scale ramp `0.0 -> 1.0` over `0°..8°` inside the socket) with **zero mid-blink visibility pop**! Match `MonsterEyelid*` shader to `createUndercoat` (or mint plush shader with baked-like key/rim lighting & AO) so eyelids blend seamlessly with the surrounding face fur instead of looking like flat green plastic caps.

### 3.2 Duchenne Smile & Cheek-Eye Coupling
- **Never animate a mouth-only smile.** Every smile (`smile_big > 0.3`) MUST couple:
  1. `smile_big` (AU12 lip corner pull up + outer widen)
  2. `cheek_puff` / cheek raise (`0.45–0.75×` of smile, AU6) pushing rose blush cheeks up and forward
  3. `EyelidBot_L/R` upward crescent lift (`-8°` for warm smile, `-16°` for wave, `-38°` for petting/laugh)
  4. `brow_happy` gentle lift (`0.35–0.85×`)

### 3.3 Sad Face, Tear Meniscus & Zero Double-Mouth
- **Sad Brow & Eye Mask**:
  - `brow_sad`: strong **AU1** inner brow lift (`+0.028 m` Z at `|x|≈0.055, z≈0.750`) + outer brow droop (`-0.022 m` Z at `|x|≈0.135, z≈0.735`).
  - `EyelidTop_L/R`: pitch `+24..28°` + outward roll `±18..22°` (`/ \`), leaving the warm amber lower iris exposed and glossy (exact `ref_04_sad_tears.png` read!).
- **Tear Placement (`MonsterTear_L/R`)**:
  - Seat the **tear meniscus** right along the lower-outer orbital margin at `eye_center + (±0.016, -EYE_RADIUS * 0.96, -EYE_RADIUS * 0.54)` so it hugs the eyeball & lower lid flush (`0.001–0.002 m` proud — NEVER floating `1.12×` radius in front of the eye!).
  - Attach a slim translucent teardrop extending down `-0.022 m` along the cheek contour (`y` curving back to hug the cheek surface).
  - Animate `Tear_L/R` scale smoothly (`0.001 -> 1.0` over `0.45s`), never toggling visibility abruptly above `scale > 0.05`.
- **Zero Double-Mouth & Smooth Mouth Transitions**:
  - Because `round_plush.blend` has a painted dark smile line in `MonsterBody`'s `COLOR_0` (`Coat`), watch two failure modes:
    1. **Sad mode (`mouth_frown_sad`)**: Ensure `mouth_frown_sad` shape key displaces the painted smile vertices (`|x| < 0.086, z ∈ [0.55, 0.58]`) cleanly into the inverted frown arch, AND fit `MonsterSadMouth` flush (`0.0015 m` proud) directly over that displaced seam.
    2. **Happy open mouth (`mouth_open_laugh` + `MonsterHappyMouth`)**: `mouth_open_laugh` must pull the lower lip down (`-0.028 m`) and recess the inner mouth cavity (`+0.018 m` into `+Y` Blender) so `MonsterHappyMouth` (dark cavity) + `MonsterTongue` sit neatly **inside** the opened mouth recess, scaling smoothly from `0.01 -> 1.0` over `>= 0.20s` (never popping in 1 frame!). In `face.js`, switch visibility threshold down to `scale > 0.02` (while hidden behind the skin at `scale = 0.01`) so appearance is 100% continuous.

### 3.4 Procedural Micro-Life Layer (`web-studio/src/app.js` / `face.js`)
Even during static loops or interactive petting, add a lightweight additive runtime layer (disabled when `freezeClipMode` / `cleanMode` is active):
- **Subtle Eye Saccades**: Every `1.4–3.2 s`, pick a tiny gaze offset `yaw ∈ [-2.5°, +2.5°]`, `pitch ∈ [-1.5°, +1.5°]` and snap smoothly in `45 ms` (`Eye_L` & `Eye_R` additive quaternion).
- **Cursor/Petting Gaze**: While hovering/petting, gently bias eye gaze up to `±7°` toward the pointer (eyes lead by `60 ms`, subtle `Head` bias `±3°` follows smoothly).

---

## 4. Real-Time WebGL Visual Parity Recipe (`@web-renderer`)

Goal: Make `http://127.0.0.1:8327/` closely replicate `plush_portrait/portrait.png` & `face.png` at smooth 60 FPS — **eliminating coarse flat triangular fur strips, flat lighting, and dead eyes**.

### 4.1 Cycles-Matched Studio Lighting Rig (Three.js Y-Up)
Directly ported from `scripts/light_plush_portrait.py` & `plush_portrait/lighting_review.json` (`lights_after`):

| Light | Azimuth / Elev | Three.js Normalized Dir | Linear RGB Tint | Relative Weight | Role |
|---|---:|---|---|---:|---|
| **Key** | `+44.0° / +50.0°` | `(+0.4465, +0.7660, +0.4624)` | `(1.000, 0.953, 0.920)` | `1.00` | Primary upper-right softbox; creates nose/cheek/chin 3D depth |
| **Fill** | `-51.8° / +11.0°` | `(-0.7714, +0.1908, +0.6071)` | `(0.820, 0.921, 1.000)` | `0.18` | Subtle cool shadow fill (keep LOW so face keeps `2.5–2.9×` light-to-shadow ratio!) |
| **Cool Rim** | `-133.8° / +33.8°` | `(-0.5997, +0.5563, -0.5753)` | `(0.940, 0.982, 1.000)` | `0.58` | Back-left silky halo separating left ear/cheek from warm backdrop |
| **Warm Edge** | `+125.3° / +37.8°` | `(+0.6448, +0.6129, -0.4563)` | `(1.000, 0.925, 0.785)` | `0.42` | Back-right warm golden rim along right ear & arm |
| **Ambient / Hemi** | Zenith / Ground | `N.y` blend | Sky `(0.26, 0.30, 0.34)` / Floor `(0.17, 0.14, 0.11)` | `0.32` | Soft warm floor bounce without washing out crevices |

- **Tone Mapping**: `THREE.AgXToneMapping` (if available in loaded Three.js version; check `THREE.AgXToneMapping` vs `ACESFilmicToneMapping` — Blender `plush_portrait` uses **AgX - Medium High Contrast** with `exposure = -0.21`! In Three.js `AgXToneMapping` at `exposure ~0.95–1.05` preserves pastel mint & rose cheek saturation far better than ACES!).

### 4.2 Data-Driven Multi-Stratum Groom (`web-studio/src/groom.js`)
Replace all hardcoded legacy coordinates in `groomAt()` with **direct reads from GLB vertex attributes** exported by `export_round_web.py`:
- `color` (`COLOR_0` / `Coat`): exact plush albedo (mint coat, rose cheeks, cream belly, dark eye rims, smile line, pink nose, suede inner ears, ivory horns).
- `_fur_data` (`vec4`):
  - `.r` = `length_norm` (`length_m = length_norm * 0.060` -> **strictly `0.0` on horns, eyes, nose, toe tips!**). Reject triangle/sample if interpolated `length_norm < 0.02` OR if **any** corner vertex has `length_norm == 0` near horns (`horn guard` — guarantees zero stray hairs ever cross onto horns!).
  - `.g` = `baked_ao` (`0.28 .. 1.0` hemisphere Cycles-like occlusion in eye sockets, nose wings, mouth seam, ear bowls, neck, armpits).
  - `.b` = `lift_norm` (`0.25 .. 0.95`).
  - `.a` = `roughness` (`0.12 .. 0.96`: glossy `0.24` pink nose, satin `0.56` ivory horns, matte `0.86` suede inner ears, `0.74` plush body).
- `_fur_flow` (`vec3`): exact Cycles tangent comb direction in bind space (re-projected orthogonal to skinned `N` every frame).

**Upgrade Strand Geometry & 3-Stratum Distribution** (fixes "coarse flat strips"):
1. **Curved 4-Segment Ribbon (`5` height stations `h = 0, 0.25, 0.50, 0.77, 1.0` -> 7 tris instead of 3)**:
   - Taper profile matching Cycles `build_round_plush.py`: `width(h) = baseWidth * (1.0 - 0.925 * pow(h, 1.47))` (needle-soft plush tips instead of blunt triangles!).
   - Finer base width: `0.00048 .. 0.00088 m` (down from `0.00073 .. 0.00134 m`), compensating with higher density (`110k–150k` instances on desktop; adaptive `85k` fallback if FPS < 45).
2. **3 Fiber Strata** (from `build_round_plush.py` seeded random `layer ∈ [0, 1)`):
   - **Undercoat (`layer < 0.42`)**: `len × 0.63`, `width × 1.18`, `lift + 0.16`, `color × 0.80` -> dense plush bed hiding skin facets.
   - **Main Coat (`0.42 <= layer <= 0.928`)**: `len × 1.0`, `width × 1.0`, aligned cleanly with `_fur_flow` + smooth spatial wave (`sin(0.09*x + ...)`).
   - **Wispy Guard Hairs (`layer > 0.928`)**: `len × 1.34` (clamped on short face zones), `width × 0.80`, `lift + 0.12`, `color × 1.22`, extra angular jitter -> soft airy plush halo around silhouette & cheeks!
3. **Zero-Reallocation DataTexture Skinning**: Pack `baked_ao` into `pixels[i*12 + 3]` (`.w` of position texel) and `lift` into `pixels[i*12 + 7]` (`.w` of normal texel) — zero extra texture fetches!

### 4.3 Fragment-Level Soft Plush Fur & Undercoat Shader (`web-studio/src/furShader.js`)
**Move strand shading from vertex shader to fragment shader** (vertex-only `vColor` causes faceted banding along curved strips!):
1. **Cycles `SurfaceNormal` Mix (`0.57`)**:
   - Compute analytical strand cylindrical normal `N_strand = normalize(mix(N_surface, side * vAcross + N_surface * sqrt(max(0.0, 1.0 - vAcross*vAcross)), 0.43))` (so **57% follows the smooth body surface normal** exactly like `light_plush_portrait.py`'s `pile_normals(coat, 0.57)`!).
2. **Root-to-Tip Shading & Baked AO**:
   - `float tipRamp = mix(0.48, 1.46, pow(vH, 0.88));` (matches Cycles `0.48 -> 1.51` MapRange).
   - `float ao = mix(vAO * 0.72, mix(vAO, 1.0, 0.45), vH);` (roots take full baked AO; tips emerge softly into light, giving rich plush depth in eye sockets, smile crease, neck, and ear rims!).
3. **Wrapped Diffuse + Multi-Light Rig**:
   - Half-Lambert / wrapped key (`wrap = 0.32`): `float keyN = clamp((dot(N_shade, uKeyDir) + 0.32) / 1.32, 0.0, 1.0);`
   - Add cool fill (`uFillDir`) + cool back-left rim (`uRimCoolDir`) + warm back-right rim (`uRimWarmDir`) + hemisphere ambient.
4. **Simplified Marschner / Kajiya-Kay Dual Sheen + 19% Translucent Rim**:
   - Shift tangent along surface normal by cuticle angle `alpha = -0.08` (R primary) and `+0.12` (TRT tinted secondary):
     ```glsl
     vec3 T_r = normalize(T + N_surf * (-0.08));
     vec3 T_trt = normalize(T + N_surf * 0.12);
     vec3 H_key = normalize(V + uKeyDir);
     float specR = pow(sqrt(max(0.0, 1.0 - dot(T_r, H_key)*dot(T_r, H_key))), 28.0) * 0.14;
     float specTRT = pow(sqrt(max(0.0, 1.0 - dot(T_trt, H_key)*dot(T_trt, H_key))), 10.0) * 0.18;
     ```
   - **Translucent Forward/Rim Scatter** (replicates Cycles `0.19 BsdfTranslucent` + `0.14 Sheen`):
     ```glsl
     float fresnel = pow(1.0 - clamp(dot(N_surf, V), 0.0, 1.0), 2.6);
     float backScatter = pow(clamp(dot(V, -uKeyDir) * 0.5 + 0.5, 0.0, 1.0), 2.0);
     vec3 trans = dye * (0.19 * (backScatter * 0.45 + fresnel * 0.85)) * vH;
     vec3 rimGlow = (vec3(0.94, 0.98, 1.0) * max(0.0, dot(N_surf, uRimCoolDir))
                   + vec3(1.0, 0.92, 0.78) * max(0.0, dot(N_surf, uRimWarmDir)))
                   * fresnel * (0.18 + 0.48 * vH);
     ```
   - **Soft Cross-Strand Edge Softening**: Modulate subtle center-to-edge brightness (`0.90 + 0.14 * (1.0 - vAcross*vAcross)`) and micro-tip fade to eliminate hard razor edges on silhouette strands.
5. **Undercoat Material (`createUndercoat`)**:
   - Use `vAO` (`_fur_data.g`) directly instead of hardcoded `neck`/`socket` bells!
   - Use `vRough` (`_fur_data.a`) for GGX/Blinn specular highlight so the **pink nose (`rough ≈ 0.24`)** has a cute glossy highlight, **ribbed ivory horns (`rough ≈ 0.56`)** have soft satin warmth, **inner ear suede (`rough ≈ 0.86`)** is matte velvety with subtle micro-grain noise, and **furred skin (`length > 0`)** is darkened `×0.76` as a recessed undercoat bed.

### 4.4 Glossy Amber Eyes with Dual Studio Catchlights (`web-studio/src/face.js`)
Match `plush_portrait/face.png` (`Eye.L` / `Eye.R` single-primitive spheres):
1. **Iris & Pupil Proportions** (from `sculpt_round_eyes.py` + `sculpt_plush_face.py`):
   - Compute local spherical angle `theta` from eyeball forward axis (`+Z` in Three.js bind space; rotated with `Eye_L/R` bone so gaze turns naturally!).
   - Huge deep glossy black pupil (`sin(theta) < 0.49`), luminous warm honey-amber iris ring (`0.49 .. 0.67`) with radial fiber modulation (`sin(61*a)*0.085 + cos(29*a)*0.05`) and **brighter lower-iris crescent** (`(0.5 - 0.5*sin(a))^2` — golden glow at bottom of iris, darker deep amber at top under lid shadow!), dark chocolate limbus (`0.67 .. 0.73`), warm soft sclera (`> 0.73`, linear RGB `(0.31, 0.26, 0.22)`).
   - If `COLOR_0` (`Iris` vertex color from Blender) is present, blend/multiply it to guarantee 1:1 tonal fidelity with Cycles.
2. **Corneal Dual Window Catchlights (View/World Space, Independent of Eyeball Yaw)**:
   - Evaluate specular reflection `R = reflect(-V, N_cornea_world)` against the exact Cycles `Window` and `Bounce` studio softboxes:
     - **Primary `Window` Catchlight** (upper-right, sharp softbox ellipse): centered around light dir `normalize(+0.531, +0.592, +0.606)`, warm ivory `(1.0, 0.96, 0.91)`, crisp soft edge + subtle cornea halo (`0.08`).
     - **Secondary `Bounce` Catchlight** (upper-left, smaller softer cool reflection): centered around `normalize(-0.679, +0.512, +0.526)`, cool blue-white `(0.76, 0.84, 1.0)`, `0.55×` intensity.
3. **Upper-Lid Contact Shadow & Wetness**:
   - Cast a soft crescent shadow across the top `~28%` of the iris/pupil (`smoothstep(0.32, 0.88, N_cornea_view.y)`) so the eyes look deeply nestled inside the plush orbital sockets (instant "alive" look!).
   - Add subtle dark Fresnel limbus depth + subtle lower-edge wet meniscus glint (`smoothstep(-0.78, -0.52, N_cornea_view.y)` boosted when `sad > 0.1`).

---

## 5. Verification Checklist (for `@rig-animator`, `@web-renderer`, `@verifier`)
- [ ] **Horns 100% Fur-Free**: Zero strands emitted on or crossing horn surfaces (`_fur_data.r == 0` on all horn vertices + triangle rejection).
- [ ] **Side Peek (`?pose=peek`, `t = 1.28s`)**: Character leans shyly past partition edge (`x ≈ -0.45m`) with zero cylinder intersection, eyes open & engaged, open-side ear perked, pillar-side ear softly tucked, cute head tilt.
- [ ] **Intro Sequence (`01_intro_peek_walk_greet`)**: Visible shy pause -> eye-leads-head scan -> discovery ear perk -> weight-shifted waddle -> joyful wave with forearm lag.
- [ ] **Wave (`?pose=wave`, `t = 1.10s`)**: Smooth shoulder without pinching (`Arm_R_1 <= +38°`, `Arm_R_2` carrying wave arc), happy Duchenne smile + open mouth/tongue, no double-mouth.
- [ ] **Sad Tears (`?pose=sad`, `t = 1.50s`)**: Plump seated legs forward with zero belly clipping, AU1+AU4 `/ \` brows, outer-lid droop, flush glistening tear meniscus + cheek teardrop, subtle sniffle & lip quiver, zero popping.
- [ ] **Cycles Portrait Parity (`?pose=happy` & `?pose=closeup`)**: Soft layered tapered fur (no coarse flat spikes), rich orbital/nose/smile/neck AO depth, glossy pink nose, matte ribbed ivory horns, luminous amber eyes with dual crisp window catchlights, face fur contrast `~2.4–2.9×`, smooth 60 FPS, zero console errors.

---

## 6. v5 Overhaul Spec — Real-Reference Side Peek, Natural Wave & Emotion-Driven Dynamic Mouths

> Addresses live v4 user feedback (#24) and locks the shared v5 contract between `@rig-animator` (#26) and `@web-renderer` (#25, #27).

### 6.1 Visual Root-Cause Audit of v4 + Real-World Animation References
1. **Side Peek (`pose_peek.png` v4 defect -> Real Doorway-Peek References)**:
   - *v4 defect*: Entire body stood out in the open (`Root.x = -0.45 m`) beside a flat backdrop strip (`x ≈ -0.86 m`), leaning diagonally with both legs & full belly exposed — reads as "leaning next to a wall", not "peeking around a corner".
   - *Real references applied*: Animation Mentor / SetPose doorway-peek breakdown (*hidden torso -> lateral weight shift -> leading ear/eye test peek -> paw bracing doorframe corner -> shy hesitation pullback -> full reveal*) + Grogu/cat cautious two-stage peek timing (*slow-out half-face check -> 2–3 frame eye saccade -> reaction beat -> step around corner*) + `assets/renders/ref_02_side_peek.png`.
2. **Wave Greeting (`live_intro_greet.png` v4 defect -> Pixar/Disney Chibi Wave References)**:
   - *v4 defects*: (a) `smile_big = 0.90` stretched the baked `:3` corners outward over `MonsterHappyMouth`, forming an unnatural wide "Joker" crease; (b) `Arm_R` lifted straight out sideways (~10 o'clock) with palm facing down/sideways while torso and head tilted in the same direction (falling-sideways silhouette).
   - *Real references applied*: Pixar/Disney chibi wave mechanics (*anticipation dip -> elbow-led upward-forward arc to cheek/ear height -> outward forearm twist showing paw pad -> loose 3-frame lagged wrist/paw wave -> balanced counter-curve away from raised shoulder -> soft un-distorted Duchenne cheek raise + compact `"D"` laugh mouth*) + `assets/renders/ref_03_greet_wave.png` & `plush_portrait/wave.png`.
3. **Sad & Emotion-Driven Mouths (`pose_sad.png` v4 defect -> Dynamic Stylized Mouth Architecture)**:
   - *v4 defect*: Baked dark `:3` smile remained painted in `COLOR_0` + sculpted crease underneath `MonsterSadMouth` and `MonsterHappyMouth`, creating double-mouth artifacts and a sharp inverted `^` bird-beak in `05_idle_sad`.
   - *Industry pattern applied*: Blendshape-driven shader mask erasure (Pixar/Nintendo hybrid stylized mouth method) paired with geometrically flattened morph creases and 4 mutually exclusive, single-emotion mouth states.

---

### 6.2 v5 Wall-Hugging Side Peek & Intro (`01_intro_peek_walk_greet` + `app.js` Shared Wall Contract)

#### Exact Shared Doorframe / Wall Coordinates (Three.js Y-Up, meters)
Replace the offset cylinder in `app.js` with a **solid rounded-edge cream architectural studio doorframe/wall** sitting **in front of** the character's hidden side so real 3D depth occlusion hides the concealed half of the body cleanly:

| Constant | Value (Three.js Y-up, m) | Blender Equivalent `(x, y, z)` | Meaning |
|---|---:|---|---|
| `WALL_EDGE_X` | `-0.44` | `x = -0.44` | Rightmost vertical tangent surface of the rounded doorway edge |
| `WALL_FRONT_Z` | `+0.18` | `y = -0.18` | Front face of wall toward camera (**in front of** hidden torso at `z_three = -0.04..-0.10`) |
| `WALL_BACK_Z` | `-0.14` | `y = +0.14` | Back face (`thickness = 0.32 m`, extending left to `x = -2.40 m`, height `y ∈ [0.0, 2.2]`) |
| `WALL_FILLET_R` | `0.045` | `r = 0.045` | Rounded vertical corner edge (`cylinder center x = -0.485, z = +0.135`) |
| `HERO_PEEK_T` | `1.28 s` | Frame `38` (at 30 fps) | Locked `?pose=peek` freeze timestamp (zero breaking change to `app.js`) |

- **Camera for `?pose=peek` (`app.js`)**: `camera.position.set(-0.20, 0.55, 2.08)`, `camera.lookAt(-0.34, 0.50, 0.04)` -> warm cream doorframe fills left ~35% of frame, adorable peeking monster wraps right around the vertical corner with soft vertical ambient contact shadow along `x = -0.44`!
- **Intro Wall Slide-Out (`app.js`)**: Keep the wall visible and locked at `WALL_EDGE_X = -0.44` during `t = 0.00..2.25 s`, then glide it smoothly left (`x: 0 -> -1.4 m` via `smootherstep`) over `t = 2.25..3.50 s` as the monster steps around the corner and waddles to center!

#### 5-Stage Peek-to-Walk-to-Wave Choreography (`01_intro_peek_walk_greet`, 6.80 s)
1. **Stage A (`0.00–0.32 s`) — Fully Concealed Behind Wall**:
   - `Root`: Blender `(-0.96, +0.10, 0.00)` (Three.js `x = -0.96, z = -0.10`) — 100% hidden behind `WALL_EDGE_X = -0.44`.
   - Coiled crouch anticipation (`Root.z_bl = -0.014 m`), `Eye_L/R` already darting right (`+10°` at `0.24 s`).
2. **Stage B (`0.32–0.98 s`) — Cautious Half-Face Test Peek + Shy Micro-Pullback**:
   - `0.32–0.78 s`: Slow-out slide to Blender `Root = (-0.59, +0.07, 0.00)` (`Spine` roll `+9°`, `Head` roll `+9°`, `Head` yaw `-10°`) -> **only the open-side ear (`Ear_L`), one big curious eye (`Eye_L`), and cheek edge** clear `WALL_EDGE_X = -0.44`! Eyes scan right (`+8°`) then dart back to camera (`-4°`) at `0.72 s`.
   - `0.78–0.98 s`: Adorable **shy hesitation pullback** (`Root.x: -0.59 -> -0.63`, ears dip `-4°`) before gathering courage.
3. **Stage C (`0.98–1.75 s`) — Brave Doorframe Peek Hold (`HERO_PEEK_T = 1.28 s`)**:
   - `Root`: Blender `(-0.47, +0.04, 0.00)` (Three.js `x = -0.47, z = -0.04`) — **true partial occlusion**: `Leg_R`, left half of cream belly, `Arm_R`, and wall-side `Ear_R` stay genuinely behind the cream wall (`x < -0.44, z < +0.18`), while the body forms a crisp curious C-curve out around the corner:
     - `Spine` roll `+11°`, `Chest` roll `+5°`, `Head` roll `+7°` (total `+23°` lean bringing face center to `x ≈ -0.335 m`, so **both sparkling eyes (`Eye_R` at `x ≈ -0.415`), pink nose, shy `:3` smile, and perked `Ear_L`** clear `WALL_EDGE_X = -0.44` cleanly!), `Head` pitch `-3°`, `Head` yaw `-8°` facing viewer.
     - **Doorframe-Bracing Paw (`Arm_L`, open-side arm reaching inward to doorframe corner)**: `Arm_L_1` (`fwd +36°`, `lift +14°`), `Arm_L_2` (`fwd +28°`, `lift +10°`), `Paw_L` (`fwd +10°`, soft inward curl) -> places the plush paw right next to/lightly touching the rounded corner edge (`x ≈ -0.40, y ≈ 0.36, z_three ≈ +0.17`), grounding the character physically to the wall! (Hide/relax `Arm_R` safely behind wall: `lift -6°, fwd +8°`.)
     - **Ears**: Open-side `Ear_L` perked curiously (`lift +12°`, tip `+6°`, `back -4°`); wall-side `Ear_R` softly tucked back behind doorframe (`lift -10°`, `back +14°`) so it never clips forward through the wall face.
     - **Face at `t = 1.28 s`**: Eyes wide & open (blink placed at `t = 1.54 s`, `65/35/115 ms`), gentle shy native `:3` smile (`uMouthHide = 0.0`, `smile_big = 0.28`, `brow_happy = 0.30`).
4. **Stage D (`1.75–2.25 s`) — Discovery Beat & Corner Step-Out**:
   - `1.75–1.92 s`: Spots user! Quick joyful micro-pop (`Root.z_bl +0.020 m`), `Ear_L/R` perk (`+15°`), `brow_happy -> 0.72`, `smile_big -> 0.42`.
   - `1.92–2.25 s`: Paw releases doorframe cleanly; character steps **out AND forward around the wall corner** (`Root.x: -0.47 -> -0.26`, `z_three: -0.04 -> 0.00`) into the open room.
5. **Stage E (`2.25–4.95 s` Waddle + `4.95–6.80 s` v5 Joyful Wave)**:
   - 5–6 weight-shifted chibi waddle steps from `x = -0.26 -> 0.00 m`, followed by the exact v5 Natural Joyful Wave (§6.3) and pillowy settle into `02_idle_happy`.

---

### 6.3 v5 Natural Joyful Wave (`11_react_wave`, 2.20 s; Hero Still `t = 1.10 s`)

Fixes both v4 defects (awkward low horizontal arm + stretched Joker smile):
- **Balanced Body Counter-Curve (Zero Falling-Sideways Look)**:
  - `0.00–0.20 s` (Anticipation): Micro crouch (`Root.z_bl -0.012 m`), weight shifts gently onto viewer's-right leg (`Pelvis` `loc_x +0.016 m`, `roll +3.5°`), waving arm `Arm_R` dips softly `-4°` inward to load energy.
  - `0.20–1.65 s` (Hero Wave): `Pelvis` holds warm weight-shift (`loc_x +0.018 m`, `roll +3.5°`), `Spine` stays upright-balanced (`roll +2.0°`, `pitch -2.0°`), `Head` tilts warmly **away from the raised waving shoulder** (`roll +6.5°`, `pitch -2.5°`, `yaw -3.5°`) — creating an open, radiant Disney C-curve with generous negative space between cheek and waving paw!
- **Cheek-Height Elbow-Anchored Paw Wave (`Arm_R`, viewer's left)**:
  - `Arm_R_1` (Shoulder): lifts smoothly to `lift +35°`, `fwd +22°` (within safe `<= 38°` A-pose shoulder cap!), carrying only a gentle `±4°` driving rhythm (`2.3 Hz`).
  - `Arm_R_2` (Forearm/Elbow, lags `Arm_R_1` by `0.10 s` / 3 frames): bends **upward & slightly inward-front** (`lift +36°`, `fwd +12°`, axial twist `pitch -14°` so the **tan paw pad faces the viewer!**) and drives the main wave arc (`±14°`, `Δφ = 1.0 rad`).
  - `Paw_R` (Wrist, lags `Arm_R_2` by another `0.06 s` / 2 frames): soft floppy follow-through (`±16°`, `Δφ = 1.6 rad`).
  - At **`t = 1.10 s`** (`?pose=wave` hero still): Paw sits high at cheek/ear level near the open outer wave apex, palm facing viewer, zero shoulder pinch.
  - Non-waving arm `Arm_L`: relaxed cute balance (`lift -5°`, `fwd +8°`, `Arm_L_2` `fwd +8°`, subtle counter-sway `±2.5°`).
  - `1.65–2.20 s`: Cushioned follow-through settle (`Arm_R_1` drops ahead of `Arm_R_2`/`Paw_R`), happy blink at `1.85 s`.
- **Sweet Un-Distorted Facial Expression**:
  - **Cap `smile_big <= 0.40`** during open-mouth wave (prevents Joker corner stretch!).
  - Pair with `cheek_puff = 0.36`, `brow_happy = 0.55`, soft `EyelidBot_L/R = -12°` (warm Duchenne smile eyes, big & sparkling, NOT squeezed shut), and compact `"D"` `MonsterHappyMouth` + `MonsterTongue` (`0.22–1.68 s` smooth ramp) while `_MOUTH_CLEAN` cleanly erases the baked `:3` smile line (`uMouthHide = 1.0`).

---

### 6.4 v5 Emotion-Driven Single-Mouth Architecture (`_MOUTH_CLEAN` Contract)

Locked between `@rig-animator` (#26) and `@web-renderer` (#25, #27):

1. **New GLB Point Attribute `_MOUTH_CLEAN` (`VEC4` float32 on `MonsterBody`)**:
   - `.rgb`: Laplacian-inpainted **mouthless `Coat` linear RGB** (identical to `COLOR_0` everywhere outside the smile/corners/lower philtrum; clean soft mint-cream muzzle fur color inside).
   - `.a`: `smile_mask` (`0.0 .. 1.0`, `1.0` on baked `:3` dark smile line, corners & lower philtrum stem; `0.0` outside muzzle).
2. **Real-Time Shader Erasure (`groom.js` + `furShader.js`)**:
   - `groom.js` samples `_mouth_clean` (`.rgb` + `.a`) per strand alongside `color` (`Coat`) so **both the undercoat AND all 155k fur strands** erase the baked `:3` smile seamlessly!
   - `face.js` / `app.js` updates scalar uniform every frame:
     `uMouthHide = clamp(1.4 * (w_mouth_frown_sad + w_mouth_open_laugh + w_mouth_ooh), 0.0, 1.0)`
   - In `furShader.js` (undercoat + strands):
     ```glsl
     float hide = clamp(uMouthHide * vSmileMask, 0.0, 1.0);
     vec3 dye = mix(vCoat, vMouthClean, hide);
     float ao = mix(vAO, max(vAO, 0.86), hide); // erases baked :3 groove AO!
     ```
3. **Geometrically Flattened Morph Targets (`export_round_web.py`)**:
   - `mouth_frown_sad`, `mouth_open_laugh`, and `mouth_ooh` each **first cancel `sculpt_plush_face.py`'s baked `:3` smile & corner indentation** before applying their target lip/cavity sculpt — guaranteeing zero residual `:3` shadow crease or inverted `^` beak!
4. **4 Mutually Exclusive, Cohesive Emotion Mouths (Zero Double-Mouth, Zero Overlap)**:

| Emotion State | Clips | `uMouthHide` | Active Mouth Mesh / Bone | Shape & Proportions |
|---|---|---:|---|---|
| **Default / Sweet Smile** | `02_idle_happy`, `03_idle_lonely_calm`, `01` peek & walk, `06_react_pet_happy` | `0.0` | Native Cycles `:3` smile (no overlay mesh) | 100% original `plush_portrait` `:3` smile; `smile_big <= 0.45` (or `0.55` max on pet) |
| **Sweet Open Laugh** | `11_react_wave`, `01` greet, `07_react_tickle_laugh`, `09_react_feed_chomp`, `10` joy | `1.0` | `MonsterHappyMouth` + `MonsterTongue` (`HappyMouth`) | Compact rounded `"D"` smile (`width ≈ 0.064 m`, `height ≈ 0.028 m`, smooth flat-curved upper lip, dark maroon inner cavity + plump rosy tongue flush inside flattened recess) |
| **Soft Baby Sad Pout** | `04_idle_lonely`, `05_idle_sad`, `10` sad start | `1.0` | `MonsterSadMouth` (`SadMouth`) | **NOT a sharp `^` chevron!** Soft rounded inverted-U plush pout (`⌒`, smooth `cos(s*π/2)` arch, `width ≈ 0.060 m`, slim tube `r = 0.0034 m` tapering `0.32×` at tips, positioned `z ≈ 0.556 m` leaving soft cream muzzle cushion under pink nose matching `ref_04_sad_tears.png`) |
| **Cute `o` Surprise** | `08_react_poke_surprise` | `1.0` | `MonsterOohMouth` (`OohMouth`, child of `Head`) | Small neat rounded vertical oval (`rx = 0.015 m, rz = 0.018 m`, dark maroon recessed interior + soft flush rim) scaling smoothly `0.01 -> 1.0` |

- **Transition Hygiene (`10_react_comfort_heal`, `11_react_wave`, etc.)**: Always crossfade `SadMouth -> 0` completely **before** ramping `HappyMouth -> 1` (minimum `0.15 s` gap through neutral), and ramp `uMouthHide` continuously so there is zero frame-popping.

---

### 6.5 v5 Verification Checklist Additions
- [ ] **Side Peek (`?pose=peek`, `t = 1.28 s` & `intro` `0.0–2.25 s`)**: Cream rounded-edge doorframe physically occludes hidden left half (`Leg_R`, left belly, `Arm_R`, `Ear_R`); open-side `Arm_L` paw braces near the rounded doorway edge; both sparkling eyes + tilted head + perked `Ear_L` peek out cleanly with soft wall contact shadow; intro shows two-stage test-peek -> shy pullback -> doorframe peek -> corner step-out -> waddle.
- [ ] **Wave Greeting (`?pose=wave`, `t = 1.10 s` & `intro` greet)**: Waving paw (`Arm_R`) lifted cleanly to cheek/ear height with tan paw pad facing viewer, loose elbow/wrist wave lag, balanced counter-curve, compact sweet `"D"` open smile + tongue with **zero** Joker corners and **zero** baked `:3` bleed-through.
- [ ] **Emotion-Driven Mouths (`?pose=sad`, `?pose=wave`, `08_react_poke_surprise`, `?pose=happy`)**: Default happy shows crisp `:3`; sad shows soft rounded `(⌒)` pout with **zero** `:3` ghosting and **zero** sharp `^` beak; laugh shows clean `"D"` mouth + tongue; poke surprise shows cute `"o"` mouth.

