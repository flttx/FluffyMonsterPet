# FluffyMonsterPet — Precision Blender Cat Rig & Feline Motion Spec (v6)

> Master Editable Rig: `assets/blender/fluffy_monster_cat_rig.blend` (non-destructive; `assets/tripo/round_apose/plush_portrait/round_plush.blend` stays READ-ONLY)  
> Exported Real-Time Asset: `web-studio/assets/fluffy_monster_round.glb` (`?v=cat_v6`, HUD `猫系精绑 v6`)  
> Ethological & Animation References: **Feline Grimace Scale (FGS) / CatFACS** (ear cartilage rotation, mystacial/whisker pad droop, orbital tightening), **DreamWorks *Puss in Boots* sad-kitten rig mechanics** (dilated pupils + lowered head looking UP + airplane ears + soft muzzle pad compression), **real cat body language** (doorway crouch & radar-ear peek, maneki-neko kitten paw-beckon, upright `?` question-mark greeting tail, affectionate cat slow-blink, kitten kneading/"making biscuits"), and **Blender Python precision IK/Track-To/Bezier rig pipeline**.

---

## 1. Root-Cause Diagnosis of v5 ("Why It Still Felt Stiff / Pasted-On")

1. **Coarse skeleton lacked feline articulation**: Missing `Neck`, `Clavicle_L/R`, 3-segment `Ear` (couldn't swivel like cat radar or fold into true **airplane ears**), 3-segment `Tail` (couldn't form the cat **`?` greeting hook**), Leg IK (feet drifted during crouches), and anatomical facial deform bones (`Jaw`, `MuzzlePad_L/R`, `MouthCorner_L/R`, `UpperLip`, `LowerLip`, `NoseTip`, `Cheek_L/R`, `BrowIn/Out_L/R`).
2. **Mouths looked glued on**: In v5 close-ups, `MonsterSadMouth` read like a rigid brown plastic wire stuck below the muzzle, and `MonsterHappyMouth` read like a flat maroon sticker pasted onto the chin. Real plush cat mouths must deform the actual furred muzzle/lips and shade recessed creases **through the plush fur & undercoat** — zero glued tubes/patches!
3. **Human-stiff acting instead of feline-cute**:
   - v5 `peek` leaned a rigid log torso sideways with `Arm_L` twisting awkwardly onto its own belly instead of a crouched cat stretching its neck, swiveling its radar ear first, and resting a soft paw on the corner.
   - v5 `wave` thrust a rigid arm out with a wide open-mouth grin instead of a soft kitten **paw-beckon** (bent elbow near cheek/chest, softly drooped wrist nodding gently, sweet plump cat smile / slow-blink, upright `?` greeting tail).

---

## 2. Precision Blender Cat Rig Blueprint (`@rig-animator`)

### 2.1 Dual-Artifact Pipeline
- **Save Editable Master Rig (`assets/blender/fluffy_monster_cat_rig.blend`)**:
  - Contains full deform skeleton + **non-deform control/IK/Track-To bones** (`use_deform = False`):
    - `IK_Foot_L/R` (`IK` constraint on `Shin_L/R`, `chain_count=2`, `Pole_Knee_L/R` ahead of knees) — keeps paws grounded during crouch/peek/weight-shift with zero foot slip.
    - `EyeTarget_Root` at `(0, -0.85, 0.644)` + child `EyeTarget_L/R` (`TRACK_TO` constraint on `Eye_L/R`, `TRACK_Y`, `UP_Z`) — single gaze target with natural binocular convergence.
  - Native **Bezier F-Curves** (`interpolation='BEZIER'`, `handle_type='AUTO_CLAMPED'` on key acting beats, custom ease handles on holds/anticipation) so an artist can open `.blend` and refine any cat pose interactively.
- **Export Clean Runtime GLB (`web-studio/assets/fluffy_monster_round.glb`)**:
  - Export with `export_def_bones=True`, `export_force_sampling=True` (30 fps, 1-frame baked transforms), `export_all_influences=False` (strict **4 normalized influences/vertex**, `sum == 1.0`), `enforce_glb_quaternion_continuity` (**0 antipodal flips**), `0` horn fur, outward single-prim eyes, Y-up `_FUR_FLOW`.

### 2.2 Complete 56-Joint Deform Hierarchy (`MonsterRig`, Blender Z-up meters)
Preserves **100% of existing bone names** (`Root`, `Pelvis`, `Spine`, `Chest`, `Head`, `Arm_*_1/2`, `Paw_*`, `Leg_*`, `Shin_*`, `Foot_*`, `Ear_*_1/2`, `Eye_*`, `Eyelid*`, `Tear_*`, `HappyMouth`, `SadMouth`, `OohMouth`, `Tail`, `Tail_2`) while adding precision feline deform chains:

| Chain | Parent -> Children (Blender Z-up Head Coordinates) | Cat Biomechanical Purpose |
|---|---|---|
| **Core & Neck** | `Root (0,0,0)` -> `Pelvis (0,-.015,.155)` -> `Spine (0,-.015,.249)` -> `Chest (0,-.015,.355)` -> **`Neck (0,-.015,.432)`** -> `Head (0,-.015,.485)` | `Neck` enables feline crouch-stretch peek & chin-tuck without bending torso like a rigid stick |
| **Clavicles & Arms** | `Chest` -> **`Clavicle_L/R (±.072,-.014,.412)`** -> `Arm_L/R_1 (±.151,-.014,.408)` -> `Arm_L/R_2 (±.237,-.019,.351)` -> `Paw_L/R (±.282,-.025,.298)` | Soft shoulder tuck (sad), forward corner reach (peek), gentle lift (paw-beckon & kneading) |
| **Legs (IK-Driven)** | `Pelvis` -> `Leg_L/R (±.105,-.006,.165)` -> `Shin_L/R (±.105,-.018,.106)` -> `Foot_L/R (±.108,-.005,.056)` | Grounded feline crouch, light paw-step walk, plump forward-splayed sit |
| **3-Seg Radar Ears** | `Head` -> `Ear_L/R_1 (±.198,.003,.668)` -> `Ear_L/R_2 (±.280,.024,.686)` -> **`Ear_L/R_3 (±.348,.035,.698)`** | Independent **radar swivel** (peek/idle) + multi-axis **airplane ear flatten** (sad/startle) |
| **3-Seg Cat Tail** | `Pelvis` -> `Tail (0,.102,.197)` -> `Tail_2 (0,.165,.205)` -> **`Tail_3 (0,.224,.218)`** | Upright **`?` question-mark greeting hook** with tip quiver, low curl when sad, walk balance |
| **Anatomical Cat Face** *(all children of `Head`, except `LowerLip` child of `Jaw`)* | **`Jaw (0,-.085,.568)`** -> **`LowerLip (0,-.202,.550)`**;<br>**`UpperLip (0,-.205,.576)`**, **`MuzzlePad_L/R (±.038,-.190,.580)`**, **`MouthCorner_L/R (±.072,-.182,.568)`**, **`NoseTip (0,-.218,.608)`**, **`Cheek_L/R (±.125,-.165,.578)`**, **`BrowIn_L/R (±.052,-.175,.742)`**, **`BrowOut_L/R (±.128,-.155,.732)`** | Real plush whisker-pad droop/plump, soft lip corner shaping, micro **cat nose sniff/twitch**, Duchenne cheeks, CatFACS / Puss-in-Boots sad brows |
| **Eyes & Expression Aux** | `Head` -> `Eye_L/R`, `EyelidTop/Bot_L/R`, `Tear_L/R`, `HappyMouth`, `SadMouth` *(parked hidden)*, `OohMouth` | Smooth eyes/lids/tears; `HappyMouth` & `OohMouth` act only as deep recessed inner mouth pockets when `Jaw` opens |

### 2.3 4-Bone GPU Skinning Budget Rule (Facial Deform Safety)
- On the face (`z > 0.485 m`, outside ears), `MonsterBody` originally uses only **1 bone (`Head = 1.0`)**.
- Assign smooth Gaussian falloff weights to each facial deform bone (`max local weight <= 0.82`, remainder stays on `Head`) so every facial vertex uses `Head` + at most 3 neighboring facial bones -> **strictly <= 4 influences/vertex** after normalization (`WEIGHTS_0 sum == 1.0`, zero distortion on neck/shoulder/ear seams!).
- Keep Tripo-hybrid neural skin weights (`tripo_rigged.glb`) intact on `Pelvis/Spine/Chest/Arm/Leg`, only blending a smooth shoulder-bridge band onto `Clavicle_L/R` and neck band onto `Neck`.

---

## 3. Zero-Sticker Plush Anatomical Mouth Architecture (`@rig-animator` + `@web-renderer`)

> **Core Rule**: NO glued-on dark wire (`MonsterSadMouth` permanently hidden at `scale = 0.001`) and NO flat pasted maroon sticker on the chin! Every closed/pout mouth lives **inside `MonsterBody`'s own sculpted fur & undercoat**, and any open mouth sits **deep inside physically parted plush lips**.

### 3.1 Locked GLB Vertex Attribute Contract (`MonsterBody`)
Keep `_MOUTH_CLEAN` and add **`_MOUTH_EMOTE` (`VEC4` float32, point domain)**:
- **`_MOUTH_CLEAN`** (`_mouth_clean` in Three.js):
  - `.rgb`: Laplacian-inpainted mouthless `Coat` RGB (pink nose strictly untouched).
  - `.a`: `smile_mask` (`0..1`, `1.0` on baked `:3` smile groove & corners; lower philtrum kept gentle).
- **`_MOUTH_EMOTE`** (`_mouth_emote` in Three.js):
  - `.r`: `sad_pout_seam` (`0..1`): soft Gaussian-feathered baby-kitten downturned `(⌒)` lip crevice painted directly onto `MonsterBody` along the flattened lower muzzle (`z ≈ 0.556 - 0.011*(1 - cos(s*π/2))`, width `|x| <= 0.056 m`, feather `σ = 0.0032 m`, tapering smoothly to `0` at corners — matching `ref_04_sad_tears.png`!).
  - `.g`: `open_cavity_mask` (`0..1`): feathered inner-lip recess mask centered between `UpperLip` and `LowerLip` (`|x| <= 0.036 m`, `z ∈ [0.546, 0.572]`) that smoothly darkens the real parted lip rim into the deep internal mouth pocket.
  - `.b`: `philtrum_soft` (`0..1`): delicate short vertical philtrum stem directly under the pink nose (`|x| < 0.006 m`, `z ∈ [0.562, 0.592]`) so the cat muzzle stays organically tied to the nose in both smile and sad pout.
  - `.a`: `nose_blush` (`0..1`, optional subtle warm tint on nose/muzzle bridge during purr/sniff).

### 3.2 Real-Time Shader Blending (`groom.js` + `furShader.js` — BOTH Undercoat & 155k Strands)
Sample `_mouth_emote` per strand alongside `_mouth_clean` (`aEmoteMask` vec3/vec4). Drive smooth uniforms every frame in `face.js` from live `morphTargetInfluences`:
- `uSadMouth = clamp(inf('mouth_frown_sad'), 0.0, 1.0)`
- `uOpenMouth = clamp(inf('mouth_open_laugh') + inf('mouth_ooh'), 0.0, 1.0)`
- `uMouthHide = clamp(1.35 * (uSadMouth + uOpenMouth), 0.0, 1.0)`

```glsl
// 1. Erase baked :3 smile color & crease AO seamlessly
float hide = clamp(uMouthHide * vSmileMask, 0.0, 1.0);
vec3 dye = mix(vCoat, vMouthClean, hide);
float ao = mix(vAO, max(vAO, 0.87), hide);

// 2. Real plush sad pout crevice (zero glued wire!)
float sadCrease = uSadMouth * vEmote.r;
dye = mix(dye, vec3(0.068, 0.022, 0.024), sadCrease * 0.82);
ao *= 1.0 - 0.50 * sadCrease;

// 3. Soft philtrum continuity below pink nose
float phil = uSadMouth * vEmote.b * 0.55;
dye = mix(dye, vec3(0.09, 0.032, 0.034), phil);

// 4. Feathered inner-lip darkening when Jaw truly parts open
float openShadow = uOpenMouth * vEmote.g;
dye = mix(dye, vec3(0.065, 0.018, 0.024), openShadow * 0.88);
ao *= 1.0 - 0.65 * openShadow;
```

### 3.3 Real Recessed Open Mouth Geometry (Only When `Jaw` Opens!)
- When `Jaw` rotates open (`+12°..+22°` X) + `LowerLip` drops + `mouth_open_laugh` / `mouth_ooh` activates:
  - Sculpt a genuine concave inner pocket into `MonsterBody` (`+0.022 m` inward `+Y` Blender) so the outer plush lip fur naturally frames the opening!
  - Nest `MonsterHappyMouth` (dark recessed velvet interior) + soft curved `MonsterTongue` **inside** that real concave pocket (NEVER flush/proud in front of the muzzle!).
  - **Crucial for `11_react_wave` (Cat Greeting)**: Keep the mouth **sweetly closed `:3` with plumped `MuzzlePad_L/R` & raised `Cheek_L/R`** (or at most a tiny `0.18` soft kitten `"ω"` micro-meow beat — ZERO big dark patch on the hero wave still `t = 1.10 s`!).

---

## 4. Emotion-Driven Cat Pupil Dilation (`uPupilScale` in `web-studio/src/face.js`)

Real cats communicate huge emotional contrast through **pupil dilation** (see *Puss in Boots* & CatFACS). Add uniform `uPupilScale` to `glassEye()` in `face.js`, scaling the radial pupil boundary `pupilR = 0.49 * uPupilScale` (clamped `[0.38, 0.62]` so a luminous golden-amber iris crescent ALWAYS glows around the edge!):

| Emotion / Clip | Target `uPupilScale` | Biological Cat Meaning & Visual Read |
|---|---:|---|
| **`05_idle_sad`** (Sad Kitten Tears) | **`1.20`** | Huge *Puss-in-Boots* watery pleading pupils (~76% of iris, luminous thin amber halo) |
| **`08_react_poke_surprise`** | **`1.18`** | Instant startle dilation (fast attack `tau = 0.06 s`) |
| **`01_intro_peek`** (`t < 2.25 s` peek) | **`1.16`** | High-focus curious stalking/peeking dilation |
| **`07_react_tickle_laugh`**, **`09_react_feed_chomp`** | **`1.12`** | Playful excitement / treat anticipation |
| **`02_idle_happy`**, **`11_react_wave`** | **`1.03`** | Warm bright welcoming gaze showing rich golden-amber iris fibers |
| **`03_idle_lonely_calm`**, **`04_idle_lonely`** | **`0.98–1.08`** | Calm neutral (`0.98`) -> wistful (`1.08`) |
| **`06_react_pet_happy`** (Purr & Slow-Blink) | **`0.88`** | Deeply relaxed, sleepy content kitten pupils |

- Smooth transitions with exponential damping (`tau = 0.14 s`, faster `0.06 s` when dilating on surprise) + subtle biological **hippus micro-pulse** (`±0.014 * sin(t * 1.85)`) when live (disabled in `cleanMode`/`freezeClipMode`).

---

## 5. Real Cat Choreography Blueprint (All 11 Clips — Precision Rig Controls)

### 5.1 Cat Doorway Peek -> Light Feline Walk -> Cat Paw-Beckon (`01_intro_peek_walk_greet`, 6.80 s)
> **Shared Doorframe Wall (unchanged exact coordinates)**: Three.js `WALL_EDGE_X = -0.44 m`, `WALL_FRONT_Z = +0.18 m`, `WALL_BACK_Z = -0.14 m`, `WALL_FILLET_R = 0.045 m`. Hero freeze lock **`HERO_PEEK_T = 1.28 s`**.

1. **Stage A — Concealed Cat Crouch (`0.00–0.28 s`)**:
   - `Root`: Blender `(-0.96, +0.10, -0.025)` (low feline stealth crouch via Leg IK!).
2. **Stage B — Radar Ear First + Half-Face Stalking Peek (`0.28–0.92 s`)**:
   - **`0.28–0.52 s` (Radar Ear Lead!)**: Open-side `Ear_L_1` swivels forward-and-out (`yaw -18°, lift +14°`) so the **fluffy ear tip pokes around the doorframe edge BEFORE the eyes appear**, giving a tiny curious ear flick (`+6°`)!
   - **`0.52–0.80 s` (Neck-Extended 1-Eye Peek)**: `Root` glides to `(-0.56, +0.06, -0.028)`; **`Neck` stretches sideways/forward** (`roll +10°, pitch -4°`) + `Head` tilts (`roll +8°, yaw -10°`) so one wide dilated eye (`uPupilScale = 1.16`) + pink nose edge peek cautiously around `x = -0.44`. `EyeTarget` scans right -> darts to viewer (`2 frames`).
   - **`0.80–0.98 s` (Shy Kitten Pullback)**: Quick timid `-0.04 m` tuck back with tiny nose sniff (`NoseTip +0.002 m`).
3. **Stage C — Hero Cat Doorframe Peek (`0.98–1.75 s`, locked at `t = 1.28 s`)**:
   - `Root`: Blender `(-0.44, +0.04, -0.026)` (grounded feline crouch with soft knee bend via Leg IK!).
   - **Cat Neck & Head Curve**: `Spine` stays gently tucked behind the doorframe (`roll +7°`), **`Neck` extends out past the corner (`roll +11°, pitch -5°`)**, `Head` tilts with unmistakable kitten curiosity (`roll +10°, yaw -9°, pitch -2°`) -> wall physically occludes `Leg_R`, left half of belly, `Arm_R`, and tucked `Ear_R`, while **both big dilated sparkling eyes, pink nose, sweet `:3` muzzle, and forward-swiveled radar `Ear_L`** frame the doorframe cleanly!
   - **Fix v5 Awkward Arm — Soft Kitten Paw on Doorframe Edge (`Arm_L`)**: Instead of twisting `Arm_L` backward onto its belly, bring `Clavicle_L` gently forward (`+10°`), raise `Arm_L_1` softly forward-inward (`lift +10°, fwd +34°`), bend `Arm_L_2` (`lift +14°, fwd +26°`), and droop `Paw_L` softly (`pitch +20°`) so the cute plush paw **rests naturally on/beside the rounded cream doorframe edge** (`x ≈ -0.43, y ≈ 0.36, z_three ≈ +0.19`)!
   - **Face & Tail at `1.28 s`**: Wide open curious eyes (blink at `1.54 s`), native `:3` shy smile (`uMouthHide = 0`), delicate `NoseTip` twitch at `1.12 s`; hidden `Tail` sways softly low behind wall.
4. **Stage D — Recognition Ear Perk & `?` Tail Rise (`1.75–2.25 s`)**:
   - Recognizes you! `Ear_L/R` both perk forward (`+15°`), `Root` rises out of crouch (`-0.026 -> 0.00 m`), **`Tail -> Tail_2 -> Tail_3` lifts upright into the happy cat `?` greeting hook**, paw lifts softly off doorframe as the cat steps around the corner (`x: -0.44 -> -0.24, z_three: -0.04 -> 0.00`).
5. **Stage E — Light Feline Steps (`2.25–4.95 s`) -> Cat Paw-Beckon Greeting (`4.95–6.80 s`)**:
   - Soft, springy feline steps with Leg IK foot-plant holds (zero foot sliding!), subtle hip sway, upright `?` tail swaying happily behind, smoothly transitioning into the §5.2 Cat Paw-Beckon!

### 5.2 Kawaii Cat Paw-Beckon Greeting (`11_react_wave`, 2.20 s; Hero Still `t = 1.10 s`)
> Replaces stiff human paddle-wave + pasted dark mouth with an unmistakable **affectionate kitten / maneki-neko paw beckon**:
- **Body & Weight**:
  - `0.00–0.22 s` (Soft Feline Anticipation): Tiny cushioned dip (`Root.z_bl -0.010 m`), gentle weight shift onto viewer's-right leg (`Pelvis loc_x +0.014 m, roll +3°`), `Clavicle_R` drops `-3°` to load the lift.
  - `0.22–1.65 s` (Kitten Beckon): `Spine` upright & relaxed (`roll +2°, pitch -2°`), `Neck` (`roll +4°`) + `Head` (`roll +7°, pitch -3°, yaw -4°`) tilt warmly & affectionately!
- **Soft Kitten Paw-Beckon Arm (`Arm_R`, viewer's left)**:
  - `Clavicle_R` lifts gently (`+7°`).
  - `Arm_R_1`: lifts **forward & comfortably up** (`lift +26°, fwd +28°` — cozy, rounded kitten posture, NOT stuck straight out sideways!).
  - `Arm_R_2` (lags 3 frames): bends smoothly upward toward cheek/chest height (`lift +34°, fwd +18°, pitch -10°` turning paw pads gently forward/downward).
  - **`Paw_R` (lags 2 frames — THE MAGIC)**: Instead of stiff side-to-side windshield-wiper flapping, the wrist **droops softly (`pitch +22°` base) and performs 2.5 adorable kitten beckoning nods** (`pitch +12° <-> +44°` + gentle `roll ±8°` sway, 2.2 Hz)! At **`t = 1.10 s`**, the soft paw sits cleanly near cheek height in a mid-beckon curve showing cute tan toe beans!
  - `Arm_L`: softly relaxed down-forward near belly (`lift -5°, fwd +10°, Paw_L pitch +10°`).
- **Upright `?` Question-Mark Greeting Tail**:
  - `Tail` rises high (`pitch -52°`), `Tail_2` arches smoothly (`pitch -20°`), `Tail_3` curls forward/sideways into a classic cat `?` hook (`pitch +36°, yaw ±16°` playful happy tip quiver!).
- **Affectionate Cat Face (Zero Weird Grin / Zero Dark Sticker!)**:
  - **Mouth**: Sweet, warm, plump **native `:3` cat smile** (`uMouthHide = 0.0`, `MuzzlePad_L/R` lifted gently `+0.003 m`, `MouthCorner_L/R` lifted `+0.004 m`, `Cheek_L/R` raised `+0.005 m` — ZERO wide dark patch, ZERO stretched corners!). Optional tiny affectionate `"mew"` chirp (`Jaw +6°`, `uOpenMouth = 0.22`) only briefly at `t = 0.55–0.78 s`, returning to crisp sweet `:3` by **`t = 1.10 s`**!
  - **Eyes**: Bright, loving eyes (`uPupilScale = 1.04`, soft `EyelidBot -10°` Duchenne warmth) at `t = 1.10 s`, followed by an affectionate **mini cat slow-blink** at `t = 1.55–1.92 s` (`130ms` close, `90ms` hold, `150ms` open)!

### 5.3 Sad Kitten Tears — Airplane Ears, Puss-in-Boots Gaze & Plush Pout (`05_idle_sad`, 4.50 s; Hero Still `t = 1.50 s`)
- **Vulnerable Kitten Seated Posture**:
  - `Root.z_bl = -0.052 m`, `Pelvis` pitch `+6°`, `Leg/Shin/Foot` seated forward with outward splay `±14°` (tan paw pads up, zero belly clipping).
  - **Hunched Clavicles & Timid Paws**: `Clavicle_L/R` rolled forward & down (`fwd +12°, lift -5°`), `Arm_*_1` (`lift -7°, fwd +24°`), `Arm_*_2` (`fwd +22°, lift -4°`), `Paw_*` softly curled inward together in front of the cream belly!
- **True Cat Airplane Ears (`Ear_L/R_1/2/3`)**:
  - `Ear_1`: flattened sideways (`lift -25°`), **rotated backward** (`yaw ±24°, back_pitch +16°`); `Ear_2` (`lift -14°, back +8°`); `Ear_3` (`lift -8°`) — unmistakable submissive sad kitten airplane ears!
- **Puss-in-Boots Head-Down / Eyes-Up + Huge Dilated Pupils**:
  - `Neck` (`pitch +6°`) & `Head` (`pitch +9°`) droop softly, while `EyeTarget` stays fixed **UP at the viewer** (`Eye_L/R` pitch `-12°`) with **`uPupilScale = 1.20`**!
  - `BrowIn_L/R` lifted (`+0.008 m Z`) + `BrowOut_L/R` lowered (`-0.006 m Z`) + `brow_sad = 0.95` + outer-lid droop (`EyelidTop` pitch `+18°`, roll `±18°`) leaving big, round, glistening watery eyes.
  - `Tear_L/R` meniscus + cheek tear glistening steadily (slow sniffle pulse at `t = 1.15 s` & `3.15 s`).
- **Real Plush Kitten Sad Pout + Nose Sniff (Zero Glued Wire!)**:
  - `MonsterSadMouth` stays **hidden (`scale = 0.001`)**.
  - `MuzzlePad_L/R` droop softly downward/inward (`z -0.004 m`), `MouthCorner_L/R` pull down (`z -0.008 m`), `mouth_frown_sad = 1.0`, driving `_MOUTH_EMOTE.r` (`sad_pout_seam`) + `_MOUTH_EMOTE.b` (`philtrum_soft`) directly through the plush fur shader!
  - On each sniffle (`t = 1.15 s, 3.15 s`): adorable micro **`NoseTip` twitch (`z +0.003 m, y -0.002 m`)**, tiny `MuzzlePad` quiver (`6 Hz`), shoulder hitch `+3°`, and slow heavy blink at `t = 2.40 s` (clearing `t = 1.50 s`!).
  - `Tail/Tail_2/Tail_3`: curled low and gently tucked beside the hip.

### 5.4 Cat Petting — Slow-Blink, Cheek Bunt & Kitten Kneading (`06_react_pet_happy`, 2.60 s)
- **Cat Slow-Blink ("Cat Kiss")**: `0.22–0.44 s` weighted dreamy close (`EyelidTop +46°, EyelidBot -34°`, `uPupilScale = 0.88`), `0.44–1.85 s` blissful crescent purr hold (slight dreamy peek at `1.20 s`), `1.85–2.25 s` slow affectionate un-squint!
- **Cheek Bunt & Head Lean**: `Neck` (`pitch -5°`) & `Head` (`pitch -8°`, slow sensual figure-8 rub `roll ±9°, yaw ±6°`) lean warmly into the petting hand; ears softly half-lowered & relaxed back (`Ear_1 lift -10°, back +14°`).
- **Kitten Kneading ("Making Biscuits")**: Alternating soft rhythmic front paw knead (`1.6 Hz`, `Arm_L/R` tucked cuddly forward `fwd +20°, lift +2°..+8°`, `Paw_L/R` alternating soft flexion `pitch +8° <-> +34°`!) + rhythmic `6.5 Hz` chest purr (`Chest` pitch `±0.6°`, `belly_breathe ±0.12`) + happy upright `?` tail swaying slowly!
- **Face**: Plump happy `:3` smile (`MuzzlePad_L/R +0.004 m`, `Cheek_L/R +0.006 m`, `uMouthHide = 0.0`).

### 5.5 Feline Polish for Remaining 7 Clips (`02, 03, 04, 07, 08, 09, 10`)
- **`02_idle_happy` (3.20 s)**: Relaxed breathing (`Chest` + `belly_breathe`), subtle **`?` tail gentle sway**, one natural quick blink (`1.65 s`), one brief independent **radar ear twitch** (`Ear_L` at `2.35 s`), micro `EyeTarget` saccades, crisp `:3` smile (`uPupilScale = 1.03`).
- **`03_idle_lonely_calm` (4.00 s)**: **Radar ear swivels FIRST** toward a sound (`0.45 s` `Ear_L`, `1.85 s` `Ear_R`) -> `EyeTarget` darts `0.08 s` later -> `Neck` + `Head` follow `0.10 s` later!
- **`04_idle_lonely` (4.20 s)**: Soft half-airplane ears (`-14°, back +12°`), heavy sigh (`Neck` & `Clavicle` drop), hopeful Puss-in-Boots upward eye glance (`2.55 s`, `uPupilScale = 1.12`), gentle plush sad pout (`uSadMouth = 0.65`, zero wire!).
- **`07_react_tickle_laugh` (2.40 s)**: Playful kitten belly-squirm (`Spine` twist, `Clavicle` shrug), alternating kitten paw-bats (`Paw_L/R` floppy curl), `Jaw` opens playfully (`+14°`) with recessed pocket + tongue (`uOpenMouth = 0.85`), happy crescent eyes, dilated `1.12×` pupils, floppy ear bounce!
- **`08_react_poke_surprise` (1.60 s)**: Classic **cat startle**: micro coil (`0.08 s`) -> springy arched-back hop (`Spine` arch, `Tail` shoots straight up!) -> instant **`uPupilScale = 1.18`** dilation + brief startle airplane-ear flash -> curious forward radar-ear swivel + `Neck`/`Head` tilt looking at poke point + neat recessed `"o"` mouth (`Jaw +10°, uOpenMouth = 0.85`).
- **`09_react_feed_chomp` (2.60 s)**: Eager kitten **`NoseTip` double-sniff** (`0.00–0.28 s`) -> 3 rhythmic `Jaw` chomps (`+18° -> 0°`, recessed inner pocket + tongue, puffed `MuzzlePad_L/R` & `Cheek_L/R` chew) -> happy swallow & celebratory `?` tail hop!
- **`10_react_comfort_heal` (3.20 s)**: Seated sad kitten (`airplane ears`, `uSadMouth = 1.0`, `uPupilScale = 1.20`) -> ears slowly unfold upright & forward (`0.65–1.40 s`) -> tears & plush sad pout fade smoothly into native `:3` (`0.95–1.55 s`) -> light Leg-IK push-off stand-up -> grateful **cat slow-blink** + upright `?` greeting tail rise!

---

## 6. v6 Strict QA Acceptance Criteria (for `@verifier`)
- [ ] **Editable Master Rig**: `assets/blender/fluffy_monster_cat_rig.blend` exists, opens cleanly in Blender with IK legs, `EyeTarget` Track-To, 56+ deform bones (`Neck`, `Clavicle`, 3-seg `Ear`, 3-seg `Tail`, facial bones), and Bezier F-Curves; `round_plush.blend` remains untouched.
- [ ] **Zero Pasted Mouths**: `closeup_mouth_sad` shows a soft, fur-integrated plush `(⌒)` pout with ZERO glued dark wire and ZERO `:3` ghosting; `pose_wave` shows a sweet plump cat smile with ZERO dark chin sticker and ZERO Joker corners; open-mouth clips (`tickle`/`feed`/`poke`) show a genuinely recessed cavity inside parted lips.
- [ ] **Unmistakably Feline Acting**:
  - `peek` / `intro`: Radar ear peeks first -> crouched neck-stretched cat peek -> soft paw on doorframe corner (NOT twisted onto belly!) -> light feline step-out with `?` tail.
  - `wave`: Cozy kitten **paw-beckon** (bent elbow, softly drooped nodding wrist, warm head tilt, upright `?` greeting tail, sweet cat expression — zero stiff sideways paddle!).
  - `sad`: True **airplane ears** (flattened & swept back) + hunched clavicles + timid tucked paws + Puss-in-Boots head-down / **eyes-up huge dilated pupils (`1.20×`)** + plush pout + nose sniff.
  - `pet`: Affectionate **cat slow-blink** + cheek bunt + subtle alternating kitten paw kneading + relaxed pupils (`0.88×`).
- [ ] **Technical Hygiene**: `圆脸 v6` / `猫系精绑 v6` (`?v=cat_v6`), 4-bone normalized `WEIGHTS_0 == 1.0`, `0` horn fur, `0` antipodal quaternion flips, outward eye normals, 50+ FPS, zero console/HTTP errors.
