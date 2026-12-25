import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { createUndercoat, createStrandMaterial } from './furShader.js?v=cat_v12';
import { buildCoat } from './groom.js?v=cat_v12';
import { styleFace } from './face.js?v=cat_v12';

const params = new URLSearchParams(window.location.search);
const cleanMode = params.get('clean') === '1';
const initialPose = params.get('pose') || 'happy';
if (cleanMode) document.body.classList.add('clean-mode');

const wrap = document.getElementById('canvas-wrap');
const renderer = new THREE.WebGLRenderer({
    antialias: true,
    alpha: false,
    powerPreference: 'high-performance',
    preserveDrawingBuffer: cleanMode,
});
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
renderer.setSize(window.innerWidth, window.innerHeight);
renderer.outputColorSpace = THREE.SRGBColorSpace;
// Match Blender Cycles' AgX view transform for creamy pastel plush & rich amber highlights
renderer.toneMapping = THREE.AgXToneMapping;
renderer.toneMappingExposure = 1.04;
wrap.appendChild(renderer.domElement);

const scene = new THREE.Scene();

// Warm seamless sand-peach studio sweep matching Cycles `plush_portrait/portrait.png`
const bgSceneGeo = new THREE.PlaneGeometry(2, 2);
const bgSceneMat = new THREE.ShaderMaterial({
    depthTest: false,
    depthWrite: false,
    vertexShader: /* glsl */ `
        varying vec2 vUv;
        void main() { vUv = uv; gl_Position = vec4(position.xy, 0.9999, 1.0); }
    `,
    fragmentShader: /* glsl */ `
        varying vec2 vUv;
        void main() {
            float y = vUv.y;
            vec3 lower = vec3(0.805, 0.655, 0.495);
            vec3 mid = vec3(0.790, 0.635, 0.470);
            vec3 upper = vec3(0.455, 0.315, 0.195);
            vec3 color = mix(lower, mid, smoothstep(0.0, 0.28, y));
            color = mix(color, upper, smoothstep(0.24, 1.12, y));
            vec2 c = vUv - vec2(0.50, 0.44);
            color += vec3(0.115, 0.098, 0.072) * exp(-4.8 * dot(c, c));
            color *= 1.0 - 0.065 * (1.0 - smoothstep(0.0, 0.09, y));
            gl_FragColor = vec4(color, 1.0);
            #include <colorspace_fragment>
        }
    `,
});
const bgQuad = new THREE.Mesh(bgSceneGeo, bgSceneMat);
bgQuad.frustumCulled = false;
bgQuad.renderOrder = -100;
scene.add(bgQuad);

// Soft studio IBL for wet glossy teardrops & mouth speculars
const pmrem = new THREE.PMREMGenerator(renderer);
const room = new RoomEnvironment();
const envTex = pmrem.fromScene(room, 0.04).texture;
room.dispose();
pmrem.dispose();
scene.environment = envTex;
scene.environmentIntensity = 0.42;

// Portrait telephoto FOV (26 deg) matches Cycles ortho/tele plush proportions with zero wide-angle distortion
const CANON_CAM_Z = 2.74;
const camera = new THREE.PerspectiveCamera(26, window.innerWidth / window.innerHeight, 0.08, 30);
function fitCamera() {
    camera.zoom = Math.min(1, camera.aspect / 0.85);
    camera.updateProjectionMatrix();
}
fitCamera();
camera.position.set(0.0, 0.56, 2.72);

// Smooth OrbitControls for 360-degree inspection (yields to direct drag-to-pet on the monster surface!)
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.dampingFactor = 0.08;
controls.enablePan = false;
controls.minDistance = 0.95;
controls.maxDistance = 4.6;
controls.minPolarAngle = 0.25;
controls.maxPolarAngle = Math.PI * 0.54;
controls.target.set(0.0, 0.50, 0.0);
controls.update();

// Cycles `light_plush_portrait.py` exact directions in glTF Y-up (MOTION_EXPRESSION_SPEC §4.1):
const keyDir = new THREE.Vector3(0.4465, 0.7660, 0.4624).normalize();
const fillDir = new THREE.Vector3(-0.7714, 0.1908, 0.6071).normalize();
const coolRimDir = new THREE.Vector3(-0.5997, 0.5563, -0.5753).normalize();
const warmRimDir = new THREE.Vector3(0.6448, 0.6129, -0.4563).normalize();

const keyLight = new THREE.DirectionalLight(0xfff5e8, 1.35);
keyLight.position.copy(keyDir).multiplyScalar(3.0);
scene.add(keyLight);

const fillLight = new THREE.DirectionalLight(0xd9eeff, 0.36);
fillLight.position.copy(fillDir).multiplyScalar(3.0);
scene.add(fillLight);

const rimLight = new THREE.DirectionalLight(0xfff1d4, 0.55);
rimLight.position.copy(warmRimDir).multiplyScalar(3.0);
scene.add(rimLight);

const hemiLight = new THREE.HemisphereLight(0xf6f8ff, 0xdfb98f, 0.42);
scene.add(hemiLight);

// Dynamic bone-driven ground contact shadow (tracks live Foot_L, Foot_R, and Pelvis world positions & heights)
const floorUniforms = {
    uFootL: { value: new THREE.Vector3(0.112, 0.056, 0.025) },
    uFootR: { value: new THREE.Vector3(-0.112, 0.056, 0.025) },
    uPelvis: { value: new THREE.Vector3(0.0, 0.155, 0.015) },
    uFootRestY: { value: 0.056 },
    uPelvisRestY: { value: 0.155 },
};
const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(8.0, 4.0),
    new THREE.ShaderMaterial({
        uniforms: floorUniforms,
        depthWrite: false,
        blending: THREE.CustomBlending,
        blendSrc: THREE.SrcAlphaFactor,
        blendDst: THREE.OneMinusSrcAlphaFactor,
        vertexShader: /* glsl */ `
            varying vec3 vWorld;
            void main() {
                vWorld = (modelMatrix * vec4(position, 1.0)).xyz;
                gl_Position = projectionMatrix * viewMatrix * vec4(vWorld, 1.0);
            }
        `,
        fragmentShader: /* glsl */ `
            varying vec3 vWorld;
            uniform vec3 uFootL;
            uniform vec3 uFootR;
            uniform vec3 uPelvis;
            uniform float uFootRestY;
            uniform float uPelvisRestY;

            float blob(vec2 p, vec2 c, vec2 size) {
                vec2 d = (p - c) / size;
                return exp(-dot(d, d));
            }
            void main() {
                vec2 p = vWorld.xz;

                // Pelvis height above/below standing rest: negative when seated (sad), positive when airborne (poke)
                float pelDelta = uPelvis.y - uPelvisRestY;
                float airLift = max(0.0, pelDelta);
                float sitLow = clamp(-pelDelta / 0.055, 0.0, 1.0);

                // Broad ambient shadow cast slightly left (-X) away from 44-deg upper-right key light
                vec2 bodyCenter = uPelvis.xz + vec2(-0.075, -0.018);
                float bodySpread = 1.0 + airLift * 3.2;
                float bodyAlpha = mix(0.24, 0.34, sitLow) * exp(-airLift * 5.5);
                float a = bodyAlpha * blob(p, bodyCenter, vec2(0.42, 0.16) * bodySpread);

                // Core grounded bottom shadow (tight & cozy under plush rump when sitting in sad!)
                float coreAlpha = mix(0.32, 0.56, sitLow) * exp(-airLift * 6.5);
                a += coreAlpha * blob(p, uPelvis.xz + vec2(-0.015, 0.01), vec2(0.22, 0.13) * (1.0 + airLift * 2.8));

                // Independent Foot_L & Foot_R contact shadows (soften & expand naturally when lifted in wave/poke!)
                float hL = max(0.0, uFootL.y - uFootRestY);
                float hR = max(0.0, uFootR.y - uFootRestY);
                float aL = 0.44 * exp(-hL * 9.5) * (1.0 - 0.35 * sitLow);
                float aR = 0.44 * exp(-hR * 9.5) * (1.0 - 0.35 * sitLow);
                a += aL * blob(p, uFootL.xz + vec2(0.0, 0.015), vec2(0.095, 0.092) * (1.0 + hL * 4.5));
                a += aR * blob(p, uFootR.xz + vec2(0.0, 0.015), vec2(0.095, 0.092) * (1.0 + hR * 4.5));

                gl_FragColor = vec4(0.10, 0.048, 0.018, min(0.76, a));
                #include <colorspace_fragment>
            }
        `,
    })
);
floor.rotation.x = -Math.PI / 2;
floor.position.set(0, 0.004, 0);
floor.renderOrder = -90;
scene.add(floor);

// Canonical virtual screen-left edge in `01_intro_peek_walk_greet` (mapped dynamically to viewport left edge)
const ANIM_EDGE_X = -1.0;

const furUniforms = {
    uTime: { value: 0 },
    uWindStrength: { value: 0.0042 },
    uWindDir: { value: new THREE.Vector3(0.92, 0.1, 0.34).normalize() },
    uInertiaOffset: { value: new THREE.Vector3(0, 0, 0) },
    uPetWorldPos: { value: new THREE.Vector3(0, -10, 0) },
    uPetDir: { value: new THREE.Vector3(0, 0, 0) },
    uPetStrength: { value: 0.0 },
    uBlushAmount: { value: 0.25 },
    uMouthHide: { value: 0.0 },
    uSadMouth: { value: 0.0 },
    uOpenLaugh: { value: 0.0 },
    uOpenOoh: { value: 0.0 },
    uKeyLightDir: { value: keyDir.clone() },
    uFillLightDir: { value: fillDir.clone() },
    uCoolRimDir: { value: coolRimDir.clone() },
    uWarmRimDir: { value: warmRimDir.clone() },
};

let coat = null;
let updateFace = null;
let mixer = null;
let actions = {};
let activeAction = null;
let modelRef = null;
let rootBone = null;
let headBone = null;
let pelvisBone = null;
let footLBone = null;
let footRBone = null;
let bodyMeshRef = null;

let gustBoost = 0;
let freezeClipMode = false;
let inspectMode = false; // false = drag monster to pet / tap to react / drag bg to orbit; true = always orbit & preserve camera

// 2nd-order Spring-Damper fur motion inertia state
const prevRootPos = new THREE.Vector3();
const rootVel = new THREE.Vector3();
const inertiaPos = new THREE.Vector3();
const inertiaVel = new THREE.Vector3();
let hasPrevRoot = false;
let prevHeadYaw = 0;
let inertiaSuppressTimer = 0;

// Real-time raycast petting, tap-to-react & gentle eye look-at state
const raycaster = new THREE.Raycaster();
const pointerNDC = new THREE.Vector2();
const hoverNDC = new THREE.Vector2();
let hasHover = false;
let isPetting = false;
let lastPointer = new THREE.Vector2();
let downClientX = 0;
let downClientY = 0;
let downTimeMs = 0;
let downHitRestY = 0.5;
let downHitRestZ = 0.1;
let downHitMonster = false;
let pointerMovedPx = 0;
let tapTimer = null;
let lastTapUpMs = 0;
let suppressNextTap = false;

function clearPendingTap() {
    if (tapTimer !== null) {
        clearTimeout(tapTimer);
        tapTimer = null;
    }
}

// Mood label & semantic accent color sync (drives porcelain dot, glow, active pill, and focus rings)
let activeMoodText = '开心 · 微风拂动';
let activeMoodColor = '#3EB8A0';
let breezeLabelTimer = null;

// Lightweight GPU-composited tactile micro-particles (pointer-events: none, capped <= 16 nodes, disabled in cleanMode)
const fxLayer = document.getElementById('fx-layer');
const reduceMotionQuery = window.matchMedia?.('(prefers-reduced-motion: reduce)');
let lastPetFxMs = 0;

function markInteracted() {
    if (!document.body.classList.contains('has-interacted')) {
        document.body.classList.add('has-interacted');
    }
}

function canSpawnFx() {
    return Boolean(fxLayer && !cleanMode && !(reduceMotionQuery && reduceMotionQuery.matches) && fxLayer.childElementCount < 16);
}

function appendFxNode(el, ttlMs) {
    if (!fxLayer) return;
    fxLayer.appendChild(el);
    const cleanup = () => {
        if (el.parentNode) el.parentNode.removeChild(el);
    };
    el.addEventListener('animationend', cleanup, { once: true });
    setTimeout(cleanup, ttlMs);
}

function spawnHeartFx(x, y, count = 1) {
    if (!canSpawnFx()) return;
    const palette = ['#F07A96', '#F4997A', '#F6B86C', '#67CBB6'];
    for (let i = 0; i < count; i++) {
        if (fxLayer.childElementCount >= 16) break;
        const el = document.createElement('div');
        el.className = 'fx-particle fx-heart';
        const dx = (Math.random() - 0.5) * 84;
        const ox = count > 1 ? (i - (count - 1) * 0.5) * 58 + (Math.random() - 0.5) * 18 : (Math.random() - 0.5) * 26;
        const oy = (Math.random() - 0.5) * 20;
        const r0 = `${((Math.random() - 0.5) * 20).toFixed(1)}deg`;
        const r1 = `${((Math.random() - 0.5) * 14).toFixed(1)}deg`;
        const r2 = `${((Math.random() - 0.5) * 26).toFixed(1)}deg`;
        const fill = palette[(Math.random() * palette.length) | 0];
        el.style.setProperty('--x', `${(x + ox - 11).toFixed(1)}px`);
        el.style.setProperty('--y', `${(y + oy - 11).toFixed(1)}px`);
        el.style.setProperty('--dx', `${dx.toFixed(1)}px`);
        el.style.setProperty('--r0', r0);
        el.style.setProperty('--r1', r1);
        el.style.setProperty('--r2', r2);
        el.style.animationDelay = `${(i * 75).toFixed(0)}ms`;
        el.innerHTML = `<svg viewBox="0 0 24 24" fill="${fill}" width="22" height="22"><path d="M12 20s-6.8-4.3-8.6-8.4C2 8.4 4.1 5 7.4 5c1.9 0 3.4 1 4.6 2.6C13.2 6 14.7 5 16.6 5c3.3 0 5.4 3.4 4 6.6C18.8 15.7 12 20 12 20Z"/></svg>`;
        appendFxNode(el, 1450);
    }
}

function spawnSparkleBurst(x, y, count = 4) {
    if (!canSpawnFx()) return;
    const palette = ['#F7C46C', '#7FD8C4', '#F58FA8', '#FFFDF8'];
    for (let i = 0; i < count; i++) {
        if (fxLayer.childElementCount >= 16) break;
        const el = document.createElement('div');
        el.className = 'fx-particle fx-sparkle';
        const ang = (Math.PI * 2 * i) / count + (Math.random() - 0.5) * 0.55;
        const dist = 28 + Math.random() * 26;
        const fill = palette[i % palette.length];
        el.style.setProperty('--x', `${(x - 9).toFixed(1)}px`);
        el.style.setProperty('--y', `${(y - 9).toFixed(1)}px`);
        el.style.setProperty('--dx', `${(Math.cos(ang) * dist).toFixed(1)}px`);
        el.style.setProperty('--dy', `${(Math.sin(ang) * dist - 10).toFixed(1)}px`);
        el.innerHTML = `<svg viewBox="0 0 24 24" fill="${fill}" width="18" height="18"><path d="M12 2l2.2 6.8L21 11l-6.8 2.2L12 20l-2.2-6.8L3 11l6.8-2.2L12 2Z"/></svg>`;
        appendFxNode(el, 850);
    }
}

function spawnWindWisps() {
    if (!canSpawnFx()) return;
    const w = window.innerWidth;
    const h = window.innerHeight;
    for (let i = 0; i < 3; i++) {
        if (fxLayer.childElementCount >= 16) break;
        const el = document.createElement('div');
        el.className = 'fx-particle fx-wisp';
        const y = h * (0.28 + i * 0.17 + (Math.random() - 0.5) * 0.05);
        const x0 = w * (0.10 + i * 0.06);
        const x1 = w * (0.64 + i * 0.08);
        el.style.setProperty('--x0', `${x0.toFixed(0)}px`);
        el.style.setProperty('--x1', `${x1.toFixed(0)}px`);
        el.style.setProperty('--y', `${y.toFixed(0)}px`);
        el.style.animationDelay = `${i * 110}ms`;
        el.innerHTML = `<svg viewBox="0 0 130 34" fill="none" stroke="rgba(255,252,246,0.72)" stroke-width="2.2" stroke-linecap="round"><path d="M4 22 C36 22, 54 10, 88 12 C104 13, 118 8, 122 14 C126 19, 118 24, 110 21"/></svg>`;
        appendFxNode(el, 1750);
    }
}

function setCameraView(pos, target) {
    camera.position.set(pos[0], pos[1], pos[2]);
    controls.target.set(target[0], target[1], target[2]);
    camera.lookAt(controls.target);
    controls.update();
    needsStill = true;
}

function applyMoodDisplay(text, color) {
    const moodLabel = document.getElementById('mood-label');
    if (moodLabel) moodLabel.textContent = text;
    if (color) {
        document.documentElement.style.setProperty('--mood-color', color);
    }
}

function playClip(clipName, { fade = 0.35, loop = true, freezeAt = null, startAt = null } = {}) {
    if (!mixer) return;
    const act = actions[clipName];
    if (!act) return;
    if (updateFace?.clearGaze) updateFace.clearGaze();

    // Prevent velocity spikes into fur inertia across clip switches or teleports
    hasPrevRoot = false;
    rootVel.setScalar(0);

    if (!fade || freezeAt !== null) {
        mixer.stopAllAction();
        inertiaPos.setScalar(0);
        inertiaVel.setScalar(0);
        furUniforms.uInertiaOffset.value.setScalar(0);
    } else {
        // Stop any stale fading actions from rapid 3-way switching (P2 #9)
        for (const other of Object.values(actions)) {
            if (other !== activeAction && other !== act) other.stop();
        }
        inertiaVel.multiplyScalar(0.25);
        inertiaSuppressTimer = 0.22;
        if (activeAction && activeAction !== act) {
            activeAction.fadeOut(fade);
        }
    }

    const isReclick = activeAction === act && fade > 0 && freezeAt === null;
    act.enabled = true;
    act.reset();
    act.setLoop(loop ? THREE.LoopRepeat : THREE.LoopOnce, loop ? Infinity : 1);
    act.clampWhenFinished = !loop;
    if (freezeAt === null && fade > 0 && (isReclick || (activeAction && activeAction !== act))) {
        act.fadeIn(isReclick ? Math.min(fade, 0.2) : fade);
    }
    act.play();
    activeAction = act;

    if (freezeAt !== null) {
        freezeClipMode = true;
        act.time = freezeAt;
        mixer.update(0);
    } else {
        freezeClipMode = false;
        if (startAt !== null) {
            act.time = startAt;
            mixer.update(0);
        }
    }
}

const POSE_CONFIGS = {
    happy: {
        clip: '02_idle_happy',
        cam: [0.0, 0.56, 2.72],
        target: [0.0, 0.50, 0.0],
        blush: 0.25,
        pupil: 1.03,
        fade: 0.35,
        loop: true,
        cleanFreeze: 0.15,
        mood: '开心 · 微风拂动',
        dot: '#48C9B0',
    },
    peek: {
        clip: '01_intro_peek_walk_greet',
        cam: [0.0, 0.56, 2.74],
        target: [0.0, 0.50, 0.0],
        blush: 0.28,
        pupil: 1.16,
        fade: 0,
        loop: false,
        alwaysFreeze: 1.28,
        mood: '好奇 · 屏幕侧边探头',
        dot: '#5BC0EB',
    },
    wave: {
        clip: '11_react_wave',
        cam: [0.0, 0.56, 2.76],
        target: [0.0, 0.50, 0.0],
        blush: 0.42,
        pupil: 1.03,
        fade: 0.25,
        loop: true,
        cleanFreeze: 1.1,
        mood: '软萌 · 猫爪招手',
        dot: '#FF9F68',
    },
    sad: {
        clip: '05_idle_sad',
        cam: [0.03, 0.52, 2.70],
        target: [0.0, 0.455, 0.0],
        blush: 0.18,
        pupil: 1.20,
        fade: 0.45,
        loop: true,
        cleanFreeze: 1.5,
        mood: '委屈 · 飞机耳落泪',
        dot: '#7E98D4',
    },
    pet: {
        clip: '06_react_pet_happy',
        cam: [0.0, 0.56, 2.74],
        target: [0.0, 0.50, 0.0],
        blush: 0.68,
        pupil: 0.88,
        fade: 0.25,
        loop: false,
        cleanFreeze: 1.05,
        mood: '享受 · 呼噜踩奶',
        dot: '#FF7B9C',
    },
    tickle: {
        clip: '07_react_tickle_laugh',
        cam: [0.0, 0.56, 2.76],
        target: [0.0, 0.50, 0.0],
        blush: 0.62,
        pupil: 1.12,
        fade: 0.22,
        loop: false,
        cleanFreeze: 1.0,
        mood: '咯咯笑 · 怕痒打滚',
        dot: '#FF92A5',
    },
    poke: {
        clip: '08_react_poke_surprise',
        cam: [0.0, 0.56, 2.72],
        target: [0.0, 0.52, 0.0],
        blush: 0.34,
        pupil: 1.18,
        fade: 0.18,
        loop: false,
        cleanFreeze: 0.38,
        mood: '惊讶 · 戳戳小怪兽',
        dot: '#FFB347',
    },
    feed: {
        clip: '09_react_feed_chomp',
        cam: [0.0, 0.56, 2.74],
        target: [0.0, 0.50, 0.0],
        blush: 0.45,
        pupil: 1.12,
        fade: 0.25,
        loop: false,
        cleanFreeze: 0.46,
        mood: '啊呜 · 开心吃零食',
        dot: '#F5B041',
    },
    comfort: {
        clip: '10_react_comfort_heal',
        cam: [0.0, 0.55, 2.72],
        target: [0.0, 0.49, 0.0],
        blush: 0.54,
        pupil: 1.06,
        fade: 0.30,
        loop: false,
        cleanFreeze: 2.35,
        mood: '被安慰 · 破涕为笑',
        dot: '#F78FB3',
    },
    calm: {
        clip: '03_idle_lonely_calm',
        cam: [0.0, 0.56, 2.72],
        target: [0.0, 0.50, 0.0],
        blush: 0.22,
        pupil: 1.04,
        fade: 0.35,
        loop: true,
        cleanFreeze: 0.5,
        mood: '乖巧 · 东张西望',
        dot: '#63CDDA',
    },
    lonely: {
        clip: '04_idle_lonely',
        cam: [0.0, 0.54, 2.72],
        target: [0.0, 0.48, 0.0],
        blush: 0.18,
        pupil: 1.14,
        fade: 0.40,
        loop: true,
        cleanFreeze: 1.2,
        mood: '想你 · 轻轻叹气',
        dot: '#8395A7',
    },
    closeup: {
        clip: '02_idle_happy',
        cam: [0.0, 0.64, 1.32],
        target: [0.0, 0.618, 0.06],
        blush: 0.28,
        pupil: 1.03,
        fade: 0,
        loop: true,
        alwaysFreeze: 0.15,
        mood: '面部特写 · 绒毛细节',
        dot: '#48C9B0',
    },
    angle: {
        clip: '02_idle_happy',
        cam: [1.48, 0.62, 2.24],
        target: [0.0, 0.51, 0.0],
        blush: 0.25,
        pupil: 1.03,
        fade: 0,
        loop: true,
        alwaysFreeze: 0.15,
        mood: '35° 侧颜观察',
        dot: '#48C9B0',
    },
    intro: {
        clip: '01_intro_peek_walk_greet',
        cam: [0.0, 0.56, 2.74],
        target: [0.0, 0.50, 0.0],
        blush: 0.28,
        pupil: 1.15,
        fade: 0,
        loop: false,
        mood: '屏幕探头 -> 走来 -> 招手',
        dot: '#48C9B0',
    },
};

let needsStill = true;
let currentPoseName = initialPose in POSE_CONFIGS ? initialPose : 'happy';
let targetPupilScale = 1.03;

function triggerBreezeOverlay() {
    needsStill = true;
    gustBoost = 0.026;
    inertiaVel.x += 0.26;
    spawnWindWisps();
    applyMoodDisplay('微风拂过 · 毛发摇曳', '#4BB8A8');
    if (breezeLabelTimer) clearTimeout(breezeLabelTimer);
    breezeLabelTimer = setTimeout(() => {
        breezeLabelTimer = null;
        applyMoodDisplay(activeMoodText, activeMoodColor);
    }, 1600);
}

const POPOVER_ACTIONS = new Set(['peek', 'feed', 'tickle', 'poke', 'comfort']);

function syncActionButtons(resolvedName) {
    document.querySelectorAll('button.act').forEach((b) => {
        if (b.dataset.action === 'breeze') return;
        const isActive = b.dataset.action === resolvedName;
        b.classList.toggle('active', isActive);
        b.setAttribute('aria-pressed', String(isActive));
    });
    const moreBtn = document.getElementById('btn-more');
    if (moreBtn) {
        moreBtn.classList.toggle('has-active', POPOVER_ACTIONS.has(resolvedName));
    }
}

function setPosePreset(poseName, { keepCamera = false, startAt = null, freezeAt: freezeOverride = undefined, moodOverride = null } = {}) {
    // `breeze` is a pure overlay effect: never hijacks active button, currentPoseName, or permanent mood label (P1 #3)
    if (poseName === 'breeze') {
        triggerBreezeOverlay();
        return;
    }

    clearPendingTap();
    const cfg = POSE_CONFIGS[poseName] || POSE_CONFIGS.intro;
    const resolvedName = poseName in POSE_CONFIGS ? poseName : 'intro';

    needsStill = true;
    currentPoseName = resolvedName;
    if (breezeLabelTimer) {
        clearTimeout(breezeLabelTimer);
        breezeLabelTimer = null;
    }

    syncActionButtons(resolvedName);

    // Preserve user's 360-deg orbited camera when in inspectMode (P1 #5)
    if (!keepCamera && !inspectMode) {
        setCameraView(cfg.cam, cfg.target);
    }

    furUniforms.uBlushAmount.value = cfg.blush;
    targetPupilScale = cfg.pupil;
    activeMoodText = moodOverride || cfg.mood;
    activeMoodColor = cfg.dot;
    applyMoodDisplay(activeMoodText, activeMoodColor);

    const freezeAt =
        freezeOverride !== undefined
            ? freezeOverride
            : cfg.alwaysFreeze !== undefined
              ? cfg.alwaysFreeze
              : cleanMode && cfg.cleanFreeze !== undefined
                ? cfg.cleanFreeze
                : null;
    const fade = cleanMode || startAt !== null || freezeOverride !== undefined ? 0 : cfg.fade;
    const loop = (cleanMode || freezeOverride !== undefined) && freezeAt !== null ? false : cfg.loop;
    playClip(cfg.clip, { fade, loop, freezeAt, startAt });
}

window.__setPose = setPosePreset;
window.__setCamera = setCameraView;

const loader = new GLTFLoader();
loader.load(
    './assets/fluffy_monster_round.glb?v=cat_v12',
    (gltf) => {
        const model = gltf.scene;
        modelRef = model;
        scene.add(model);

        model.traverse((obj) => {
            if (obj.isBone) {
                if (obj.name === 'Root') rootBone = obj;
                if (obj.name === 'Head') headBone = obj;
                if (obj.name === 'Pelvis') pelvisBone = obj;
                if (obj.name === 'Foot_L') footLBone = obj;
                if (obj.name === 'Foot_R') footRBone = obj;
            }
            if (!obj.isMesh) return;
            obj.frustumCulled = false;

            if (obj.name.includes('MonsterBody')) {
                bodyMeshRef = obj;
                const cnt = obj.geometry.attributes.position.count;
                if (!obj.geometry.attributes._mouth_clean && !obj.geometry.attributes._MOUTH_CLEAN) {
                    obj.geometry.setAttribute('_mouth_clean', new THREE.BufferAttribute(new Float32Array(cnt * 4), 4));
                }
                if (!obj.geometry.attributes._mouth_emote && !obj.geometry.attributes._MOUTH_EMOTE) {
                    obj.geometry.setAttribute('_mouth_emote', new THREE.BufferAttribute(new Float32Array(cnt * 4), 4));
                }
                obj.material = createUndercoat(furUniforms);
            }
        });

        // Measure exact bind-pose foot & pelvis rest heights for dynamic floor shadow calibration
        model.updateMatrixWorld(true);
        const restPosTmp = new THREE.Vector3();
        if (footLBone) {
            footLBone.getWorldPosition(restPosTmp);
            floorUniforms.uFootRestY.value = restPosTmp.y;
        }
        if (pelvisBone) {
            pelvisBone.getWorldPosition(restPosTmp);
            floorUniforms.uPelvisRestY.value = restPosTmp.y;
        }

        updateFace = styleFace(model, furUniforms);

        // Build data-driven Cycles-matched curved layered plush strands directly from MonsterBody
        coat = buildCoat(bodyMeshRef, 96000);
        const hair = new THREE.Mesh(coat.strips, createStrandMaterial(furUniforms, coat.surface));
        hair.name = 'PlushStrands';
        hair.frustumCulled = false;
        hair.renderOrder = 1;
        scene.add(hair);

        mixer = new THREE.AnimationMixer(model);
        for (const clip of gltf.animations) {
            actions[clip.name] = mixer.clipAction(clip);
        }
        mixer.addEventListener('finished', ({ action }) => {
            if (!freezeClipMode && activeAction === action && action !== actions['02_idle_happy']) {
                setPosePreset('happy', { keepCamera: inspectMode });
            }
        });

        // Honor any pose button clicked before GLB finished loading (P1 #2)
        setPosePreset(currentPoseName, { keepCamera: inspectMode });
        window.__sceneReady = true;
    },
    undefined,
    (err) => {
        console.error('Failed to load GLB:', err);
        const ml = document.getElementById('mood-label');
        if (ml) ml.textContent = '加载模型失败，请检查资源路径';
    }
);

// UI Controls: Dock actions, More popover tray, Segmented Pet/Orbit toggle, Reset View & Pure-View mode
const moreBtn = document.getElementById('btn-more');
const morePopover = document.getElementById('more-popover');

function setMoreOpen(open) {
    if (!moreBtn || !morePopover) return;
    morePopover.classList.toggle('open', open);
    moreBtn.classList.toggle('open', open);
    moreBtn.setAttribute('aria-expanded', String(open));
}

if (moreBtn && morePopover) {
    moreBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        markInteracted();
        setMoreOpen(!morePopover.classList.contains('open'));
    });
    document.addEventListener('pointerdown', (e) => {
        if (!morePopover.classList.contains('open')) return;
        if (!morePopover.contains(e.target) && !moreBtn.contains(e.target)) {
            setMoreOpen(false);
        }
    });
}

document.querySelectorAll('button.act').forEach((btn) => {
    btn.addEventListener('click', () => {
        markInteracted();
        const act = btn.dataset.action;
        setMoreOpen(false);
        setPosePreset(act, { keepCamera: inspectMode });
        const cx = window.innerWidth * 0.5;
        const cy = window.innerHeight * 0.29;
        if (act === 'pet' || act === 'comfort' || act === 'feed') spawnHeartFx(cx, cy, 4);
        else if (act === 'tickle' || act === 'poke') spawnSparkleBurst(cx, window.innerHeight * 0.34, 5);
    });
});

// Segmented Pet / Orbit mode toggle (never restarts active animation or snaps orbited camera!)
const segBtns = document.querySelectorAll('#mode-segment .seg-btn');
function setInspectMode(nextInspect) {
    inspectMode = nextInspect;
    segBtns.forEach((b) => {
        const active = (b.dataset.mode === 'inspect') === inspectMode;
        b.classList.toggle('active', active);
        b.setAttribute('aria-pressed', String(active));
    });
}
segBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
        markInteracted();
        setInspectMode(btn.dataset.mode === 'inspect');
    });
});

// Reset view button
const resetViewBtn = document.getElementById('btn-reset-view');
if (resetViewBtn) {
    resetViewBtn.addEventListener('click', () => {
        markInteracted();
        const cfg = POSE_CONFIGS[currentPoseName] || POSE_CONFIGS.happy;
        setCameraView(cfg.cam, cfg.target);
    });
}

// Pure-view / Photo mode toggle
const pureViewBtn = document.getElementById('btn-pure-view');
const exitPureBtn = document.getElementById('btn-exit-pure');
function setPureView(enabled) {
    document.body.classList.toggle('pure-view', enabled);
    if (pureViewBtn) pureViewBtn.setAttribute('aria-pressed', String(enabled));
    if (enabled) setMoreOpen(false);
}
if (pureViewBtn) {
    pureViewBtn.addEventListener('click', () => {
        markInteracted();
        setPureView(!document.body.classList.contains('pure-view'));
    });
}
if (exitPureBtn) {
    exitPureBtn.addEventListener('click', () => setPureView(false));
}

// Escape closes popover or exits Pure-View cleanly
window.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    if (morePopover?.classList.contains('open')) setMoreOpen(false);
    else if (document.body.classList.contains('pure-view')) setPureView(false);
});

// Double-click canvas to smoothly reset camera back to the current pose's default view (cancels any pending tap!)
renderer.domElement.addEventListener('dblclick', () => {
    clearPendingTap();
    suppressNextTap = true;
    if (!coat) return;
    const cfg = POSE_CONFIGS[currentPoseName] || POSE_CONFIGS.happy;
    setCameraView(cfg.cam, cfg.target);
});

// Direct 3D live-skinned raycast petting & tap-to-react (works in peek, sad, poke, and any 360-deg orbit angle!)
function updatePointer(e) {
    const rect = renderer.domElement.getBoundingClientRect();
    pointerNDC.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
    pointerNDC.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
}

const camRight = new THREE.Vector3();
const camUp = new THREE.Vector3();
const camFwd = new THREE.Vector3();

renderer.domElement.addEventListener(
    'pointerdown',
    (e) => {
        updatePointer(e);
        lastPointer.copy(pointerNDC);
        downClientX = e.clientX;
        downClientY = e.clientY;
        downTimeMs = performance.now();
        pointerMovedPx = 0;
        downHitMonster = false;

        // If this is the 2nd click of a double-click, cancel pending 1st-click tap immediately (P1 #1)
        if (e.detail >= 2 || downTimeMs - lastTapUpMs < 260) {
            clearPendingTap();
            suppressNextTap = true;
        } else {
            suppressNextTap = false;
        }

        if (inspectMode || e.button !== 0 || !coat) {
            isPetting = false;
            controls.enabled = true;
            return;
        }
        raycaster.setFromCamera(pointerNDC, camera);
        const hit = coat.raycast(raycaster.ray);
        if (hit) {
            // Pointer landed on live deformed monster surface: brush fur (or detect short tap!) and pause OrbitControls
            isPetting = true;
            downHitMonster = true;
            downHitRestY = hit.restPos.y;
            downHitRestZ = hit.restPos.z;
            controls.enabled = false;
            furUniforms.uPetWorldPos.value.copy(hit.point);
        } else {
            // Pointer landed on background: let OrbitControls smoothly rotate camera!
            isPetting = false;
            controls.enabled = true;
        }
    },
    { capture: true }
);

renderer.domElement.addEventListener('pointermove', (e) => {
    updatePointer(e);
    hoverNDC.copy(pointerNDC);
    hasHover = true;

    if (!isPetting || !coat) return;
    pointerMovedPx = Math.max(pointerMovedPx, Math.hypot(e.clientX - downClientX, e.clientY - downClientY));
    const dx = pointerNDC.x - lastPointer.x;
    const dy = pointerNDC.y - lastPointer.y;
    const spd = Math.hypot(dx, dy);
    lastPointer.copy(pointerNDC);

    raycaster.setFromCamera(pointerNDC, camera);
    const hit = coat.raycast(raycaster.ray);
    if (hit) {
        furUniforms.uPetWorldPos.value.copy(hit.point);
        if (spd > 0.001) {
            markInteracted();
            // Project screen brush delta onto live camera world right/up basis so 90°/180° orbits never invert (P1 #4)!
            camera.updateMatrixWorld();
            camRight.setFromMatrixColumn(camera.matrixWorld, 0).normalize();
            camUp.setFromMatrixColumn(camera.matrixWorld, 1).normalize();
            camFwd.setFromMatrixColumn(camera.matrixWorld, 2).normalize();
            furUniforms.uPetDir.value
                .copy(camRight)
                .multiplyScalar(dx / spd)
                .addScaledVector(camUp, dy / spd)
                .addScaledVector(camFwd, 0.22)
                .normalize();
            furUniforms.uPetStrength.value = Math.min(1.5, furUniforms.uPetStrength.value + spd * 14.0);
            const nowMs = performance.now();
            if (spd > 0.012 && nowMs - lastPetFxMs > 180) {
                lastPetFxMs = nowMs;
                spawnHeartFx(e.clientX, e.clientY, 1);
            }
        }
    } else if (spd > 0.025) {
        gustBoost = Math.min(0.024, gustBoost + spd * 0.20);
    }
});

function releaseBrush(e) {
    const isPointerUp = e?.type === 'pointerup';
    if (!isPointerUp) {
        clearPendingTap();
    } else if (downHitMonster && !inspectMode && !suppressNextTap && coat) {
        const now = performance.now();
        const dtMs = now - downTimeMs;
        // Short tap (< 6px drag, < 280ms), debounced 230ms so double-click resets camera without accidental tap (P1 #1)
        if (pointerMovedPx < 6 && dtMs < 280) {
            lastTapUpMs = now;
            const hitY = downHitRestY;
            const hitZ = downHitRestZ;
            const tapX = downClientX;
            const tapY = downClientY;
            const poseAtTap = currentPoseName;
            clearPendingTap();
            tapTimer = setTimeout(() => {
                tapTimer = null;
                markInteracted();
                if (poseAtTap === 'peek') {
                    // Tapping peeking kitten naturally triggers discovery & walk-out from t=1.72s (P2 #4)
                    spawnSparkleBurst(tapX, tapY, 4);
                    setPosePreset('intro', {
                        keepCamera: true,
                        startAt: 1.72,
                        moodOverride: '发现你啦 · 走过来打招呼',
                    });
                } else if (poseAtTap === 'intro' && activeAction === actions['01_intro_peek_walk_greet'] && activeAction.time < 1.72) {
                    spawnSparkleBurst(tapX, tapY, 4);
                    setPosePreset('intro', {
                        keepCamera: true,
                        startAt: 1.72,
                        moodOverride: '发现你啦 · 走过来打招呼',
                    });
                } else if (hitY <= 0.44 && hitZ > 0.03) {
                    spawnSparkleBurst(tapX, tapY, 5);
                    setPosePreset('tickle', { keepCamera: true });
                } else if (poseAtTap === 'sad' || poseAtTap === 'lonely') {
                    spawnHeartFx(tapX, tapY, 3);
                    setPosePreset('comfort', { keepCamera: true });
                } else {
                    spawnSparkleBurst(tapX, tapY, 4);
                    setPosePreset('poke', { keepCamera: true });
                }
            }, 230);
        }
    }
    downHitMonster = false;
    isPetting = false;
    controls.enabled = true;
}
window.addEventListener('pointerup', releaseBrush);
window.addEventListener('pointercancel', releaseBrush);
window.addEventListener('blur', releaseBrush);
window.addEventListener('resize', () => {
    camera.aspect = window.innerWidth / window.innerHeight;
    fitCamera();
    needsStill = true;
    renderer.setSize(window.innerWidth, window.innerHeight);
});

// Real-time animation + wind + 2nd-order motion inertia loop
const clock = new THREE.Clock();
let fpsFrames = 0;
let fpsAcc = 0;
const tmpWorld = new THREE.Vector3();
const tmpHeadFwd = new THREE.Vector3();
const tmpFootL = new THREE.Vector3();
const tmpFootR = new THREE.Vector3();
const tmpPelvis = new THREE.Vector3();

function animate() {
    requestAnimationFrame(animate);
    if (cleanMode && freezeClipMode && !needsStill) return;
    const elapsed = clock.getDelta();
    const dt = Math.min(elapsed, 0.05);
    const t = cleanMode && freezeClipMode ? 0 : clock.elapsedTime;
    furUniforms.uTime.value = t;

    if (!cleanMode) controls.update();

    // Undo previous frame's additive eye gaze BEFORE mixer.update so STEP tracks never accumulate drift
    if (updateFace?.clearGaze) updateFace.clearGaze();

    if (mixer && !freezeClipMode) {
        mixer.update(dt);
    }

    // Responsive viewport-left-edge alignment anchored to the CANONICAL front camera (dist = 2.74, camX = 0):
    //   1. Orbiting or zooming during `peek`/`intro` NEVER drags the monster off-screen (P0 #1)!
    //   2. Driven continuously by `rootBone.position.x` even during crossfades out of `peek`/`intro`,
    //      eliminating the 1-frame teleport when switching `peek`/`intro` -> `happy`/`sad`/`wave` (P1 #2)!
    if (modelRef && rootBone) {
        const rxLocal = rootBone.position.x;
        if (rxLocal < -0.001) {
            const canonHalfH = (Math.tan(THREE.MathUtils.degToRad(camera.fov * 0.5)) * CANON_CAM_Z) / camera.zoom;
            const leftEdgeX = -canonHalfH * camera.aspect;
            const edgeFactor = THREE.MathUtils.clamp(-rxLocal / Math.abs(ANIM_EDGE_X), 0.0, 1.0);
            modelRef.position.x = (leftEdgeX - ANIM_EDGE_X) * edgeFactor;
        } else {
            modelRef.position.x = 0.0;
        }
    }

    // Travelling gentle breeze + decaying wind gust (always live in interactive mode, even during frozen `peek`!)
    gustBoost *= Math.exp(-1.5 * dt);
    const ambientBreeze = cleanMode && freezeClipMode ? 0.0 : 0.0038 + 0.0018 * Math.sin(t * 0.65);
    furUniforms.uWindStrength.value = ambientBreeze + gustBoost;
    const windAng = Math.sin(t * 0.28) * 0.42;
    furUniforms.uWindDir.value.set(Math.cos(windAng), 0.12, Math.sin(windAng)).normalize();

    // Smooth petting brush rebound
    if (!isPetting) {
        furUniforms.uPetStrength.value *= Math.exp(-4.5 * dt);
    }

    // 2nd-order Spring-Damper motion inertia:
    //   Steps even during frozen `peek` so `breeze` sways & rebounds cleanly (P1 #3),
    //   while suppressing discontinuous root jumps on clip transitions (P1 #2).
    if (!(cleanMode && freezeClipMode) && dt > 0.0005) {
        let tgtX = 0, tgtY = 0, tgtZ = 0;
        if (inertiaSuppressTimer > 0) {
            inertiaSuppressTimer = Math.max(0, inertiaSuppressTimer - dt);
            if (rootBone) rootBone.getWorldPosition(prevRootPos);
            if (headBone) {
                headBone.getWorldDirection(tmpHeadFwd);
                prevHeadYaw = tmpHeadFwd.x;
            }
            hasPrevRoot = true;
        } else if (rootBone && !freezeClipMode) {
            rootBone.getWorldPosition(tmpWorld);
            let headYaw = 0;
            if (headBone) {
                headBone.getWorldDirection(tmpHeadFwd);
                headYaw = tmpHeadFwd.x;
            }
            if (hasPrevRoot && dt > 0.002) {
                const vx = THREE.MathUtils.clamp((tmpWorld.x - prevRootPos.x) / dt, -2.5, 2.5);
                const vy = THREE.MathUtils.clamp((tmpWorld.y - prevRootPos.y) / dt, -2.5, 2.5);
                const vz = THREE.MathUtils.clamp((tmpWorld.z - prevRootPos.z) / dt, -2.5, 2.5);
                const hyVel = THREE.MathUtils.clamp((headYaw - prevHeadYaw) / dt, -4.5, 4.5);
                const ax = THREE.MathUtils.clamp((vx - rootVel.x) / dt, -18, 18);
                const ay = THREE.MathUtils.clamp((vy - rootVel.y) / dt, -18, 18);
                const az = THREE.MathUtils.clamp((vz - rootVel.z) / dt, -18, 18);
                rootVel.set(vx, vy, vz);

                tgtX = THREE.MathUtils.clamp(-vx * 0.014 - hyVel * 0.009 - ax * 0.0006, -0.022, 0.022);
                tgtY = THREE.MathUtils.clamp(-vy * 0.016 - ay * 0.0008, -0.022, 0.022);
                tgtZ = THREE.MathUtils.clamp(-vz * 0.014 - az * 0.0006, -0.018, 0.018);
            }
            prevRootPos.copy(tmpWorld);
            prevHeadYaw = headYaw;
            hasPrevRoot = true;
        }

        const k = 68.0;
        const c = 9.4;
        inertiaVel.x += ((tgtX - inertiaPos.x) * k - inertiaVel.x * c) * dt;
        inertiaVel.y += ((tgtY - inertiaPos.y) * k - inertiaVel.y * c) * dt;
        inertiaVel.z += ((tgtZ - inertiaPos.z) * k - inertiaVel.z * c) * dt;
        inertiaPos.addScaledVector(inertiaVel, dt).clampLength(0, 0.026);
        furUniforms.uInertiaOffset.value.copy(inertiaPos);
    }

    if (coat) {
        let livePupil = targetPupilScale;
        if (currentPoseName === 'intro' && activeAction === actions['01_intro_peek_walk_greet']) {
            const ct = activeAction.time;
            livePupil = ct < 2.2 ? 1.16 : ct < 4.9 ? 1.08 : 1.04;
        }
        if (furUniforms.uPetStrength.value > 0.12) {
            livePupil = Math.min(livePupil, 0.90);
        }
        updateFace(dt, t, hasHover ? hoverNDC : null, !cleanMode && !freezeClipMode, livePupil);
        if (modelRef) modelRef.updateMatrixWorld(true);
        else rootBone.updateWorldMatrix(true, true);
        coat.update();

        // Update dynamic bone-driven floor contact shadow (P2 #8)
        if (footLBone) {
            footLBone.getWorldPosition(tmpFootL);
            floorUniforms.uFootL.value.copy(tmpFootL);
        }
        if (footRBone) {
            footRBone.getWorldPosition(tmpFootR);
            floorUniforms.uFootR.value.copy(tmpFootR);
        }
        if (pelvisBone) {
            pelvisBone.getWorldPosition(tmpPelvis);
            floorUniforms.uPelvis.value.copy(tmpPelvis);
        }
    }
    renderer.render(scene, camera);
    needsStill = false;

    fpsFrames++;
    fpsAcc += elapsed;
    if (fpsAcc >= 0.5) {
        const el = document.getElementById('fps-label');
        if (el) {
            const fps = Math.round(fpsFrames / fpsAcc);
            el.textContent = window.innerWidth <= 640 ? `v12 · ${fps}` : `v12 · ${fps} FPS`;
        }
        fpsFrames = 0;
        fpsAcc = 0;
    }
}
animate();
