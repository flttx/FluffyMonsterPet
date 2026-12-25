import * as THREE from 'three';
import { createEyelidMaterial } from './furShader.js?v=cat_v12';

/**
 * Luminous Cycles-matched amber glass eye shader.
 * Matches `plush_portrait/portrait.png` & `comparison.png`:
 *   - Deep obsidian pupil + glowing honey-amber radial iris + dark limbal ring + warm-cream sclera
 *   - Dual studio catchlights (`Window` upper-right + `Bounce` upper-left) anchored in view space
 *     so catchlights glint naturally even as the eyes look around
 *   - Soft upper-lid contact shadow + lower-iris caustic glow + wet corneal Fresnel sheen
 */
function createGlassEyeMaterial(sideSign, sharedEyeUniforms) {
    return new THREE.ShaderMaterial({
        uniforms: {
            uSideSign: { value: sideSign },
            uSadWet: sharedEyeUniforms.uSadWet,
            uPupilScale: sharedEyeUniforms.uPupilScale,
        },
        vertexShader: /* glsl */ `
            #include <common>
            #include <skinning_pars_vertex>
            varying vec3 vIris;
            varying vec3 vCornea;
            varying vec3 vWorldNormal;
            varying vec3 vWorldPos;
            void main() {
                vec3 transformed = position;
                vec3 objectNormal = normal;
                vIris = normalize(normal);
                #include <skinbase_vertex>
                #include <skinnormal_vertex>
                #include <skinning_vertex>
                vCornea = normalize(normalMatrix * objectNormal);
                vWorldNormal = normalize(mat3(modelMatrix) * objectNormal);
                vWorldPos = (modelMatrix * vec4(transformed, 1.0)).xyz;
                gl_Position = projectionMatrix * viewMatrix * vec4(vWorldPos, 1.0);
            }
        `,
        fragmentShader: /* glsl */ `
            varying vec3 vIris;
            varying vec3 vCornea;
            varying vec3 vWorldNormal;
            varying vec3 vWorldPos;
            uniform float uSideSign;
            uniform float uSadWet;
            uniform float uPupilScale;

            // Smooth elliptical softbox reflection in spherical direction space (single crisp catchlight!)
            float dirSoftbox(vec3 R, vec3 L, vec2 halfSize, float roll) {
                float d = dot(R, L);
                if (d < 0.5) return 0.0;
                vec3 up = vec3(0.0, 1.0, 0.0);
                vec3 right = normalize(cross(up, L));
                vec3 top = cross(L, right);
                vec2 uv = vec2(dot(R, right), dot(R, top));
                float cs = cos(roll), sn = sin(roll);
                uv = mat2(cs, -sn, sn, cs) * uv;
                // Superellipse (squircle) studio softbox with smooth glossy edge
                vec2 q = abs(uv) / halfSize;
                float dist = pow(pow(q.x, 3.2) + pow(q.y, 3.2), 1.0 / 3.2);
                return 1.0 - smoothstep(0.74, 1.04, dist);
            }

            void main() {
                // Iris coordinates rotate with eyeball bone; matches sculpt_plush_face.py
                vec3 ir = normalize(vIris);
                vec2 p = ir.xy + vec2(-uSideSign * 0.016, 0.012);
                vec3 cn = normalize(vCornea);
                vec2 n = cn.xy;
                vec3 Nw = normalize(vWorldNormal);
                vec3 Vw = normalize(cameraPosition - vWorldPos);
                vec3 Rw = reflect(-Vw, Nw);

                float r = length(p);
                float a = atan(p.y, p.x);

                // Fine radial iris muscle fibers
                float fibers =
                    sin(a * 61.0 + r * 14.0) * 0.075 +
                    sin(a * 118.0 - r * 5.0) * 0.075 +
                    cos(a * 29.0 + r * 9.0) * 0.050;

                // Luminous golden-amber honey iris: deep warm chestnut at top under lid, vivid amber-gold at bottom
                float bottomGlow = 1.0 - smoothstep(-0.74, 0.36, p.y);
                vec3 deepAmber = vec3(0.085, 0.020, 0.003);
                vec3 warmHoney = vec3(0.96, 0.40, 0.028);
                vec3 brightGold = vec3(1.18, 0.56, 0.055);
                vec3 irisCol = mix(deepAmber, warmHoney, 0.28 + 0.72 * bottomGlow);
                // Cycles proportions with emotion-driven cat pupil dilation (uPupilScale):
                //   wide dilated pupils on curious peek / sad kitten / surprise; relaxed smaller pupils on purring slow-blink!
                float pInner = clamp(0.545 * uPupilScale, 0.455, 0.648);
                float pOuter = pInner + 0.043;
                float caustic = smoothstep(pInner + 0.005, 0.70, r) * (1.0 - smoothstep(0.70, 0.79, r)) * smoothstep(-0.02, -0.68, p.y);
                irisCol = mix(irisCol, brightGold, caustic * 0.65);
                irisCol *= 0.84 + fibers + 0.26 * smoothstep(pInner + 0.005, 0.74, r);

                vec3 pupilCol = vec3(0.0020, 0.0014, 0.0022);
                vec3 limbusCol = vec3(0.026, 0.009, 0.004);
                vec3 scleraCol = vec3(0.32, 0.265, 0.222) * (0.68 + 0.40 * clamp(cn.z, 0.0, 1.0));

                vec3 color = mix(pupilCol, irisCol, smoothstep(pInner, pOuter, r));
                color = mix(color, limbusCol, smoothstep(0.735, 0.805, r));
                color = mix(color, scleraCol, smoothstep(0.835, 0.888, r));

                // Deep soft upper-eyelid contact shadow grounding the eye in the plush orbital socket
                float lidShadow = smoothstep(0.16, 0.80, n.y);
                color *= 1.0 - 0.80 * lidShadow;

                // Orbital socket perimeter occlusion
                color = mix(color, vec3(0.018, 0.008, 0.006), smoothstep(0.80, 0.985, length(n)));

                // Subtle studio sky dome glaze across upper cornea
                float cornealMask = 1.0 - smoothstep(0.76, 0.94, length(n));
                color += vec3(0.038, 0.046, 0.062) * smoothstep(0.14, 0.82, n.y) * cornealMask;

                // Crisp physical studio window catchlights matching Cycles Window + Bounce (comparison.png):
                // Single clean curved softbox upper-right + softer smaller cool bounce upper-left
                vec3 winL = normalize(vec3(0.47, 0.54, 0.70));
                vec3 bncL = normalize(vec3(-0.56, 0.42, 0.71));
                vec3 lowL = normalize(vec3(-0.34, -0.48, 0.81));

                float winMain = dirSoftbox(Rw, winL, vec2(0.155, 0.215), -0.18);
                float winHalo = pow(max(0.0, dot(Rw, winL)), 22.0);
                float bounceSpot = dirSoftbox(Rw, bncL, vec2(0.110, 0.140), 0.16);
                float lowerPin = dirSoftbox(Rw, lowL, vec2(0.055, 0.045), 0.0);

                color += vec3(1.26, 1.21, 1.15) * winMain;
                color += vec3(0.095, 0.098, 0.112) * winHalo;
                color += vec3(0.56, 0.65, 0.80) * bounceSpot;
                color += vec3(0.24, 0.20, 0.15) * lowerPin;

                // Delicate glassy lower-lid wet meniscus glint (subtle at rest, watery when sad)
                float meniscus = smoothstep(-0.76, -0.56, n.y) * (1.0 - smoothstep(-0.56, -0.40, n.y)) * smoothstep(0.52, 0.14, abs(n.x));
                color += vec3(0.65, 0.74, 0.80) * meniscus * (0.06 + 0.30 * uSadWet);

                // Crisp wet corneal grazing Fresnel
                float fresnel = pow(1.0 - clamp(cn.z, 0.0, 1.0), 3.8);
                color += vec3(0.10, 0.12, 0.14) * fresnel * (1.0 - 0.55 * lidShadow);

                gl_FragColor = vec4(color, 1.0);
                #include <colorspace_fragment>
            }
        `,
    });
}

/**
 * Crystal-clear glistening teardrop shader so sad tears sparkle clearly against pink cheeks & teal fur.
 */
function createTearMaterial() {
    return new THREE.ShaderMaterial({
        transparent: true,
        depthWrite: false,
        vertexShader: /* glsl */ `
            #include <common>
            #include <skinning_pars_vertex>
            varying vec3 vWorldNormal;
            varying vec3 vWorldPos;
            void main() {
                vec3 transformed = position;
                vec3 objectNormal = normal;
                #include <skinbase_vertex>
                #include <skinnormal_vertex>
                #include <skinning_vertex>
                vWorldNormal = normalize(mat3(modelMatrix) * objectNormal);
                vWorldPos = (modelMatrix * vec4(transformed, 1.0)).xyz;
                gl_Position = projectionMatrix * viewMatrix * vec4(vWorldPos, 1.0);
            }
        `,
        fragmentShader: /* glsl */ `
            varying vec3 vWorldNormal;
            varying vec3 vWorldPos;
            void main() {
                vec3 N = normalize(vWorldNormal);
                vec3 V = normalize(cameraPosition - vWorldPos);
                vec3 R = reflect(-V, N);
                float ndv = clamp(dot(N, V), 0.0, 1.0);
                float fresnel = pow(1.0 - ndv, 2.0);

                // Studio reflections matching the eyes (Window upper-right + Bounce upper-left)
                vec3 winL = normalize(vec3(0.47, 0.54, 0.70));
                vec3 bncL = normalize(vec3(-0.56, 0.42, 0.71));
                float specMain = pow(max(0.0, dot(R, winL)), 42.0);
                float specBroad = pow(max(0.0, dot(R, winL)), 9.0);
                float specBounce = pow(max(0.0, dot(R, bncL)), 22.0);

                // Subtle cool watery refraction body + bright lower-caustic crystal rim
                float lowerCaustic = smoothstep(0.15, -0.75, N.y) * (0.45 + 0.55 * ndv);
                vec3 bodyCol = mix(vec3(0.42, 0.66, 0.78), vec3(0.86, 0.96, 1.0), fresnel * 0.75 + lowerCaustic * 0.45);
                vec3 col = bodyCol
                    + vec3(1.35, 1.38, 1.42) * specMain
                    + vec3(0.32, 0.42, 0.48) * specBroad
                    + vec3(0.65, 0.78, 0.95) * specBounce;

                float alpha = clamp(0.46 + 0.48 * fresnel + 0.80 * specMain + 0.30 * lowerCaustic, 0.0, 0.96);
                gl_FragColor = vec4(col, alpha);
                #include <colorspace_fragment>
            }
        `,
    });
}

function applyMaterialRecursive(obj, mat) {
    if (!obj) return;
    if (obj.isMesh) {
        obj.material = mat;
    } else {
        obj.traverse((child) => {
            if (child.isMesh) child.material = mat;
        });
    }
}

/**
 * Style eyes, eyelids, tears, and expression mouths for the round high-poly model.
 * Works cleanly on both single-primitive eyes (v2) and multi-primitive eye groups (v1),
 * and handles optional legacy meshes without crashing.
 */
export function styleFace(model, furUniforms) {
    const cocoa = new THREE.MeshStandardMaterial({
        color: 0x3b1718,
        roughness: 0.86,
        envMapIntensity: 0.1,
    });

    const sharedEyeUniforms = {
        uSadWet: { value: 0.0 },
        uPupilScale: { value: 1.0 },
    };

    for (const side of [-1, 1]) {
        const suffix = side > 0 ? 'L' : 'R';
        const eyeObj = model.getObjectByName('MonsterEye_' + suffix);
        applyMaterialRecursive(eyeObj, createGlassEyeMaterial(side, sharedEyeUniforms));
        const browObj = model.getObjectByName('Brow_' + suffix);
        if (browObj) applyMaterialRecursive(browObj, cocoa);
    }

    // Legacy separate meshes (not present on round model where painted directly on MonsterBody)
    const nose = model.getObjectByName('Nose');
    if (nose) {
        nose.material = new THREE.MeshStandardMaterial({
            color: 0xf15363,
            roughness: 0.24,
            envMapIntensity: 0.25,
        });
    }
    const smile = model.getObjectByName('Smile');
    const philtrum = model.getObjectByName('Philtrum');
    if (smile) smile.material = cocoa;
    if (philtrum) philtrum.material = cocoa;

    // Matching Cycles-lit plush material for eyelids
    const lidMat = createEyelidMaterial(furUniforms);
    for (const suffix of ['L', 'R']) {
        for (const part of ['Top', 'Bot']) {
            const lidMesh = model.getObjectByName('MonsterEyelid' + part + '_' + suffix);
            if (lidMesh) applyMaterialRecursive(lidMesh, lidMat);
        }
    }

    // Crystal-clear glistening tears (rendered above fur strands so tears read clearly)
    const tearMat = createTearMaterial();
    const tears = ['L', 'R']
        .map((s) => model.getObjectByName('MonsterTear_' + s))
        .filter(Boolean);
    for (const tear of tears) {
        tear.castShadow = false;
        tear.renderOrder = 3;
        applyMaterialRecursive(tear, tearMat);
    }

    // Soft velvety recessed mouth interior + moist translucent kitten tongue (never flat dark stickers!)
    const mouth = model.getObjectByName('MonsterHappyMouth');
    const tongue = model.getObjectByName('MonsterTongue');
    const pout = model.getObjectByName('MonsterSadMouth');
    const ooh = model.getObjectByName('MonsterOohMouth');
    const mouthInnerMat = new THREE.ShaderMaterial({
        vertexShader: /* glsl */ `
            #include <common>
            #include <skinning_pars_vertex>
            varying vec3 vNormal;
            varying vec3 vWorld;
            void main() {
                vec3 transformed = position;
                vec3 objectNormal = normal;
                #include <skinbase_vertex>
                #include <skinnormal_vertex>
                #include <skinning_vertex>
                vNormal = normalize(mat3(modelMatrix) * objectNormal);
                vWorld = (modelMatrix * vec4(transformed, 1.0)).xyz;
                gl_Position = projectionMatrix * viewMatrix * vec4(vWorld, 1.0);
            }
        `,
        fragmentShader: /* glsl */ `
            varying vec3 vNormal;
            varying vec3 vWorld;
            void main() {
                vec3 N = normalize(vNormal);
                vec3 V = normalize(cameraPosition - vWorld);
                float ndv = clamp(dot(N, V), 0.0, 1.0);
                // Deep cherry-berry velvet cavity matching ref_03_greet_wave.png:
                // darkest under the overhanging upper lip, softening to warm berry along inner walls
                float upperShadow = smoothstep(-0.35, 0.65, N.y);
                vec3 deepCol = vec3(0.028, 0.005, 0.010);
                vec3 wallCol = vec3(0.145, 0.022, 0.036);
                vec3 col = mix(wallCol, deepCol, clamp(pow(ndv, 0.65) * 0.72 + upperShadow * 0.35, 0.0, 1.0));
                gl_FragColor = vec4(col, 1.0);
                #include <colorspace_fragment>
            }
        `,
    });
    const tongueMat = new THREE.ShaderMaterial({
        vertexShader: /* glsl */ `
            #include <common>
            #include <skinning_pars_vertex>
            varying vec3 vNormal;
            varying vec3 vWorld;
            void main() {
                vec3 transformed = position;
                vec3 objectNormal = normal;
                #include <skinbase_vertex>
                #include <skinnormal_vertex>
                #include <skinning_vertex>
                vNormal = normalize(mat3(modelMatrix) * objectNormal);
                vWorld = (modelMatrix * vec4(transformed, 1.0)).xyz;
                gl_Position = projectionMatrix * viewMatrix * vec4(vWorld, 1.0);
            }
        `,
        fragmentShader: /* glsl */ `
            varying vec3 vNormal;
            varying vec3 vWorld;
            void main() {
                vec3 N = normalize(vNormal);
                vec3 V = normalize(cameraPosition - vWorld);
                vec3 L = normalize(vec3(0.45, 0.77, 0.46));
                vec3 H = normalize(V + L);
                float wrap = clamp((dot(N, L) + 0.50) / 1.50, 0.0, 1.0);
                // Soft upper-lip overhang shadow at top/rear of tongue so it sits naturally INSIDE the cavity
                float lipOcc = 1.0 - 0.52 * smoothstep(0.15, 0.85, N.y) * (1.0 - smoothstep(0.10, 0.75, N.z));
                float spec = pow(max(0.0, dot(N, H)), 32.0) * smoothstep(0.05, 0.75, N.z);
                vec3 shadowCol = vec3(0.38, 0.085, 0.14);
                vec3 coralCol = vec3(0.95, 0.34, 0.42);
                vec3 base = mix(shadowCol, coralCol, wrap) * lipOcc;
                vec3 col = base + vec3(0.28, 0.21, 0.22) * spec;
                gl_FragColor = vec4(col, 1.0);
                #include <colorspace_fragment>
            }
        `,
    });
    if (mouth) applyMaterialRecursive(mouth, mouthInnerMat);
    if (ooh) applyMaterialRecursive(ooh, mouthInnerMat);
    if (tongue) applyMaterialRecursive(tongue, tongueMat);
    if (pout) applyMaterialRecursive(pout, cocoa);

    const openBone = model.getObjectByName('HappyMouth');
    const frownBone = model.getObjectByName('SadMouth');
    const oohBone = model.getObjectByName('OohMouth');
    const tearBones = ['L', 'R'].map((s) => model.getObjectByName('Tear_' + s));
    const bodyMesh = model.getObjectByName('MonsterBody');

    const lids = ['L', 'R']
        .flatMap((s) =>
            ['Top', 'Bot'].map((part) => {
                const name = 'Eyelid' + part + '_' + s;
                const bone = model.getObjectByName(name);
                const mesh = model.getObjectByName('Monster' + name);
                if (!bone || !mesh) return null;
                return { bone, mesh, rest: bone.quaternion.clone() };
            })
        )
        .filter(Boolean);

    // Subtle organic eye micro-saccades & cursor gaze in Head parent Y-up space.
    // Undo the prior frame's gaze delta BEFORE mixer.update() so STEP-interpolated clips never accumulate drift!
    const eyeBones = ['L', 'R'].map((s) => model.getObjectByName('Eye_' + s)).filter(Boolean);
    const gazeQuat = new THREE.Quaternion();
    const lastGazeInv = new THREE.Quaternion();
    const gazeEuler = new THREE.Euler(0, 0, 0, 'YXZ');
    let gazeApplied = false;
    let saccadeYaw = 0, saccadePitch = 0;
    let targetYaw = 0, targetPitch = 0;
    let nextSaccadeTime = 1.6;

    function clearGaze() {
        if (!gazeApplied) return;
        for (const eb of eyeBones) {
            eb.quaternion.premultiply(lastGazeInv);
        }
        gazeApplied = false;
    }

    function getMorph(name) {
        if (!bodyMesh || !bodyMesh.morphTargetDictionary || !bodyMesh.morphTargetInfluences) return 0;
        const idx = bodyMesh.morphTargetDictionary[name];
        return idx !== undefined ? bodyMesh.morphTargetInfluences[idx] || 0 : 0;
    }

    let currentPupilScale = 1.0;

    function updateFace(dt = 0, elapsed = 0, gazeTarget = null, allowLiveGaze = false, targetPupilScale = 1.0) {
        const sad = frownBone ? frownBone.scale.x : 0;
        const joy = openBone ? openBone.scale.x : 0;
        const oohScale = oohBone ? oohBone.scale.x : 0;

        const mFrown = getMorph('mouth_frown_sad');
        const mLaugh = getMorph('mouth_open_laugh');
        const mOoh = getMorph('mouth_ooh');

        sharedEyeUniforms.uSadWet.value = THREE.MathUtils.clamp(Math.max(sad, mFrown), 0, 1);

        // Smooth cat pupil dilation with natural living hippus (snaps cleanly in frozen cleanMode stills)
        let desiredPupil = targetPupilScale;
        if (mOoh > 0.25) desiredPupil = Math.max(desiredPupil, 1.18);
        else if (mFrown > 0.35 || sad > 0.35) desiredPupil = Math.max(desiredPupil, 1.20);
        if (dt > 0 && allowLiveGaze) {
            const hippus = 0.014 * Math.sin(elapsed * 2.1 + 0.5 * Math.sin(elapsed * 0.8));
            const tau = desiredPupil > currentPupilScale + 0.08 ? 0.06 : 0.14;
            currentPupilScale += (desiredPupil + hippus - currentPupilScale) * (1 - Math.exp(-dt / tau));
        } else {
            currentPupilScale = desiredPupil;
        }
        sharedEyeUniforms.uPupilScale.value = currentPupilScale;

        // Drive v6 anatomical mouth shading uniforms from live morphTargetInfluences + mouth bone scales
        if (furUniforms?.uMouthHide) {
            const hide = Math.max(
                mFrown * 1.45,
                mLaugh * 1.45,
                mOoh * 1.45,
                sad > 0.04 ? sad * 1.35 : 0,
                joy > 0.04 ? joy * 1.35 : 0,
                oohScale > 0.04 ? oohScale * 1.35 : 0
            );
            furUniforms.uMouthHide.value = THREE.MathUtils.clamp(hide, 0.0, 1.0);
        }
        if (furUniforms?.uSadMouth) {
            furUniforms.uSadMouth.value = THREE.MathUtils.clamp(mFrown * 1.15, 0.0, 1.0);
        }
        if (furUniforms?.uOpenLaugh) {
            furUniforms.uOpenLaugh.value = THREE.MathUtils.clamp(
                Math.max(mLaugh * 1.15, joy > 0.04 ? joy : 0),
                0.0,
                1.0
            );
        }
        if (furUniforms?.uOpenOoh) {
            furUniforms.uOpenOoh.value = THREE.MathUtils.clamp(
                Math.max(mOoh * 1.15, oohScale > 0.04 ? oohScale : 0),
                0.0,
                1.0
            );
        }

        // Low threshold (0.045 rad ~ 2.6 deg) lets eyelids glide out smoothly without popping
        for (const { bone, mesh, rest } of lids) {
            mesh.visible = bone.quaternion.angleTo(rest) > 0.045;
        }

        if (mouth) mouth.visible = joy > 0.02;
        if (tongue) tongue.visible = joy > 0.02;
        if (pout) pout.visible = sad > 0.02;
        if (ooh) ooh.visible = oohScale > 0.02;
        if (smile) smile.visible = sad < 0.4 && joy < 0.4;
        if (philtrum) philtrum.visible = joy < 0.45;

        for (let i = 0; i < tears.length; i++) {
            const tb = tearBones[i];
            const tScale = tb ? tb.scale.x : sad;
            tears[i].visible = tScale > 0.02 || sad > 0.04;
        }

        // Apply subtle non-accumulating eye saccades & pointer gaze in Head parent space
        if (allowLiveGaze && eyeBones.length > 0 && dt > 0) {
            if (elapsed >= nextSaccadeTime) {
                nextSaccadeTime = elapsed + 1.8 + Math.random() * 2.4;
                targetYaw = (Math.random() - 0.5) * 0.095;
                targetPitch = (Math.random() - 0.5) * 0.055;
            }
            const ptrYaw = gazeTarget ? THREE.MathUtils.clamp(gazeTarget.x * 0.11, -0.11, 0.11) : 0;
            const ptrPitch = gazeTarget ? THREE.MathUtils.clamp(-gazeTarget.y * 0.07, -0.07, 0.07) : 0;
            const alpha = 1 - Math.exp(-8.5 * dt);
            saccadeYaw += (targetYaw + ptrYaw - saccadeYaw) * alpha;
            saccadePitch += (targetPitch + ptrPitch - saccadePitch) * alpha;

            const clampedYaw = THREE.MathUtils.clamp(saccadeYaw, -0.14, 0.14);
            const clampedPitch = THREE.MathUtils.clamp(saccadePitch, -0.09, 0.09);
            gazeEuler.set(clampedPitch, clampedYaw, 0);
            gazeQuat.setFromEuler(gazeEuler);
            lastGazeInv.copy(gazeQuat).invert();
            for (const eb of eyeBones) {
                eb.quaternion.premultiply(gazeQuat);
            }
            gazeApplied = true;
        } else {
            saccadeYaw = 0;
            saccadePitch = 0;
        }
    }

    updateFace.clearGaze = clearGaze;
    return updateFace;
}
