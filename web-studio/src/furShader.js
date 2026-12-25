import * as THREE from 'three';

// Cycles-matched plush studio lighting (light_plush_portrait.py):
//   - Key softbox: azimuth 44 deg, elevation 50 deg (camera upper-right)
//   - Soft cool fill: camera left
//   - Dual rear rims: cool left rim + warm right rim for soft backlit fur halo
//   - Warm peach floor bounce + cool skylight hemisphere
//   - Physically-based multi-bounce AO (Jimenez / Filament) so crevices stay rich & saturated
const PLUSH_COMMON = /* glsl */ `
uniform float uBlushAmount;
uniform float uMouthHide;
uniform float uSadMouth;
uniform float uOpenLaugh;
uniform float uOpenOoh;
uniform vec3 uKeyLightDir;
uniform vec3 uFillLightDir;
uniform vec3 uCoolRimDir;
uniform vec3 uWarmRimDir;

float sq(float x) { return x * x; }

// Multi-bounce colored AO avoids muddy grey crevices, matching Cycles 3-bounce GI.
vec3 multiBounceAO(float ao, vec3 albedo) {
    vec3 a = 2.0404 * albedo - 0.3324;
    vec3 b = -4.7951 * albedo + 0.6417;
    vec3 c = 2.7552 * albedo + 0.6903;
    return max(vec3(ao), ((ao * a + b) * ao + c) * ao);
}

// Apply v12 anatomical cat-plush mouth shading (erasing baked :3 smile + outer corner dimple AO,
// and shading real recessed lip/cavity crevices).
// mouthEmote = vec4(sad_pout_seam, open_laugh_cavity, philtrum_soft, open_ooh_cavity)
void applyAnatomicalMouth(
    vec3 baseCol,
    vec4 mouthClean,
    vec4 mouthEmote,
    float baseAO,
    out vec3 outCol,
    out float outAO
) {
    // Full widened smile + outer upturned corner dimple color & AO erasure (0.45..0.60 corners reach 1.0 via 2.2x)
    float mouthErase = clamp(uMouthHide * mouthClean.a * 2.2, 0.0, 1.0);
    // Keep a delicate soft philtrum below the nose when sad so the plush muzzle stays connected
    float philtrumKeep = clamp(mouthEmote.b * uSadMouth * 0.55, 0.0, 0.55);
    float effErase = clamp(mouthErase * (1.0 - philtrumKeep * 0.65), 0.0, 1.0);

    vec3 col = mix(baseCol, mouthClean.rgb, effErase);
    // Strongly lift baked AO across the entire widened smile + upturned corner zone when erased
    float ao = mix(baseAO, max(baseAO, 0.95), effErase);

    // Real anatomical sad kitten downturned (⌒) lip crease — feathered warm cocoa plush shadow, zero wire/sticker!
    float sadCrease = clamp(uSadMouth * mouthEmote.r * 1.55, 0.0, 1.0);
    vec3 softCocoa = vec3(0.048, 0.014, 0.015);
    col = mix(col, softCocoa, sadCrease * 0.94);
    ao *= 1.0 - 0.68 * sadCrease;

    // Soft vertical philtrum shading under nose on sad/neutral
    float philShade = clamp(uSadMouth * mouthEmote.b * 0.55, 0.0, 0.55);
    col = mix(col, softCocoa * 1.35, philShade * 0.65);
    ao *= 1.0 - 0.28 * philShade;

    // Real anatomical open-mouth / chomp / giggle / surprise recessed cavity (ref_03_greet_wave.png):
    // Per-shape channel split (.g for D-laugh/chomp, .a for compact circular 'o' surprise)
    float openCav = clamp(mouthEmote.g * uOpenLaugh + mouthEmote.a * uOpenOoh, 0.0, 1.0);
    float rimRoll = smoothstep(0.04, 0.48, openCav);
    float deepCav = smoothstep(0.28, 0.88, openCav);
    vec3 lipShadow = vec3(0.175, 0.048, 0.062);
    vec3 deepBerry = vec3(0.042, 0.007, 0.014);
    col = mix(col, lipShadow, rimRoll * 0.72);
    col = mix(col, deepBerry, deepCav * 0.96);
    ao *= 1.0 - 0.76 * smoothstep(0.10, 0.85, openCav);

    outCol = col;
    outAO = clamp(ao, 0.14, 1.0);
}

// Coat vertex color already carries Cycles' resting rosy blush; boost gently only during petting/wave.
vec3 applyInteractiveBlush(vec3 restPos, vec3 base) {
    float extra = max(0.0, uBlushAmount - 0.30);
    if (extra <= 0.001) return base;
    float front = smoothstep(0.11, 0.18, restPos.z);
    float cheek = length(vec2((abs(restPos.x) - 0.127) / 0.048, (restPos.y - 0.577) / 0.045));
    float mask = front * (1.0 - smoothstep(0.65, 1.15, cheek));
    return mix(base, vec3(0.98, 0.19, 0.24), mask * min(0.55, extra * 1.1));
}

// GGX microfacet specular term for glossy pink nose, ribbed ivory horns & soft suede.
float ggxSpec(vec3 N, vec3 V, vec3 L, float rough) {
    vec3 H = normalize(V + L);
    float ndh = max(0.0, dot(N, H));
    float ndv = max(0.001, dot(N, V));
    float ndl = max(0.0, dot(N, L));
    float a = max(0.06, rough * rough);
    float a2 = a * a;
    float denom = ndh * ndh * (a2 - 1.0) + 1.0;
    float D = a2 / (3.14159265 * denom * denom + 1e-5);
    float k = (rough + 1.0) * (rough + 1.0) * 0.125;
    float G = (ndv / (ndv * (1.0 - k) + k)) * (ndl / (ndl * (1.0 - k) + k));
    return D * G / (4.0 * ndv * ndl + 1e-4) * ndl;
}

// Core diffuse + hemisphere + rim lighting shared by undercoat, eyelids, and strands.
// Includes gentle overhead softbox height gradient matching Cycles' close-range Key/Skylight falloff.
vec3 studioDiffuse(vec3 worldPos, vec3 N, vec3 V, vec3 albedo, float ao, float wrap) {
    float ndKey = clamp((dot(N, uKeyLightDir) + wrap) / (1.0 + wrap), 0.0, 1.0);
    float ndFill = clamp((dot(N, uFillLightDir) + 0.36) / 1.36, 0.0, 1.0);
    float ndCoolRim = max(0.0, dot(N, uCoolRimDir));
    float ndWarmRim = max(0.0, dot(N, uWarmRimDir));

    // Cycles overhead softbox (z=1.69m) & skylight naturally illuminate horns/crown brighter than feet
    float heightFalloff = mix(0.76, 1.24, smoothstep(0.02, 0.92, worldPos.y));

    // Skylight + warm peach studio sweep return (kept lean so face retains Cycles 2.4-2.9x shadow depth)
    vec3 sky = vec3(0.118, 0.145, 0.182) * heightFalloff;
    vec3 floorBounce = vec3(0.175, 0.118, 0.072);
    vec3 hemi = mix(floorBounce, sky, 0.5 + 0.5 * N.y);

    vec3 direct =
        vec3(0.98, 0.935, 0.895) * ndKey * heightFalloff +
        vec3(0.125, 0.152, 0.185) * ndFill +
        vec3(0.26, 0.285, 0.305) * ndCoolRim +
        vec3(0.25, 0.215, 0.165) * ndWarmRim;

    // Multi-bounce AO modulates ambient strongly and direct moderately for crisp orbital/chin/nose depth
    vec3 mbAO = multiBounceAO(ao, albedo);
    vec3 directAO = mix(mbAO, vec3(1.0), 0.18);
    return albedo * (hemi * mbAO + direct * directAO);
}
`;

/**
 * Undercoat & exposed-anatomy shader (glossy pink nose, ribbed matte ivory horns,
 * velvety inner ears, dark smile/eye rims, and deep plush skin under fur).
 */
export function createUndercoat(uniforms) {
    return new THREE.ShaderMaterial({
        uniforms,
        vertexShader: /* glsl */ `
            attribute vec4 color;
            attribute vec4 _fur_data;
            attribute vec4 _mouth_clean;
            attribute vec4 _mouth_emote;
            varying vec3 vRest, vNormal, vWorld, vDye;
            varying vec4 vFurData, vMouthClean, vMouthEmote;
            #include <common>
            #include <morphtarget_pars_vertex>
            #include <skinning_pars_vertex>
            void main() {
                vec3 objectNormal = normal;
                #include <morphnormal_vertex>
                #include <skinbase_vertex>
                #include <skinnormal_vertex>
                vec3 transformed = position;
                #include <morphtarget_vertex>
                #include <skinning_vertex>
                vRest = position;
                vDye = color.rgb;
                vFurData = _fur_data;
                vMouthClean = _mouth_clean;
                vMouthEmote = _mouth_emote;
                vNormal = mat3(modelMatrix) * objectNormal;
                vWorld = (modelMatrix * vec4(transformed, 1.0)).xyz;
                gl_Position = projectionMatrix * viewMatrix * vec4(vWorld, 1.0);
            }
        `,
        fragmentShader: /* glsl */ `
            varying vec3 vRest, vNormal, vWorld, vDye;
            varying vec4 vFurData, vMouthClean, vMouthEmote;
            ${PLUSH_COMMON}

            // Procedural fine suede tooth micro-grain matching Cycles' Scale=590 bump.
            float hash31(vec3 p) {
                p = fract(p * 0.1031);
                p += dot(p, p.yzx + 33.33);
                return fract((p.x + p.y) * p.z);
            }
            float valueNoise(vec3 p) {
                vec3 i = floor(p);
                vec3 f = fract(p);
                f = f * f * (3.0 - 2.0 * f);
                return mix(
                    mix(mix(hash31(i), hash31(i + vec3(1,0,0)), f.x),
                        mix(hash31(i + vec3(0,1,0)), hash31(i + vec3(1,1,0)), f.x), f.y),
                    mix(mix(hash31(i + vec3(0,0,1)), hash31(i + vec3(1,0,1)), f.x),
                        mix(hash31(i + vec3(0,1,1)), hash31(i + vec3(1,1,1)), f.x), f.y),
                    f.z
                );
            }

            void main() {
                float furLen = vFurData.x;
                float openCavMask = clamp(vMouthEmote.g * uOpenLaugh + vMouthEmote.a * uOpenOoh, 0.0, 1.0);
                // At rest (uMouthHide=0), crisp :3 smile seam (mouthClean.a > 0.6) keeps clean bare reflectance;
                // during poke/sad/tickle/feed (uMouthHide=1), erased smile zone blends into surrounding plush bed depth!
                float smileTrim = smoothstep(0.48, 0.88, vMouthClean.a) * (1.0 - uMouthHide);
                float effFurLen = furLen * (1.0 - 0.88 * smileTrim) * (1.0 - smoothstep(0.15, 0.65, openCavMask));
                vec3 baseDye;
                float ao;
                applyAnatomicalMouth(vDye, vMouthClean, vMouthEmote, clamp(vFurData.y, 0.22, 1.0), baseDye, ao);
                float rough = mix(clamp(vFurData.w, 0.18, 0.96), 0.54, smoothstep(0.32, 0.85, openCavMask));

                vec3 N = normalize(vNormal);
                vec3 V = normalize(cameraPosition - vWorld);

                // Subtle fine suede tooth normal grain on matte exposed areas (inner ears, horns, skin; suppressed inside moist mouth cavity)
                float grainMask = smoothstep(0.45, 0.85, rough) * (1.0 - smoothstep(0.02, 0.18, effFurLen)) * (1.0 - smoothstep(0.20, 0.65, openCavMask));
                if (grainMask > 0.01) {
                    vec3 gp = vRest * 240.0;
                    float g0 = valueNoise(gp);
                    float gx = valueNoise(gp + vec3(0.35, 0.0, 0.0)) - g0;
                    float gy = valueNoise(gp + vec3(0.0, 0.35, 0.0)) - g0;
                    float gz = valueNoise(gp + vec3(0.0, 0.0, 0.35)) - g0;
                    vec3 grad = vec3(gx, gy, gz);
                    grad -= N * dot(grad, N);
                    N = normalize(N - grad * (0.28 * grainMask));
                }

                vec3 albedo = applyInteractiveBlush(vRest, baseDye);

                // Exposed ribbed ivory horns (rough ~0.56, furLen == 0, upper head) sit directly under
                // Cycles' overhead softbox/rim lights and desaturate toward creamy alabaster ivory under AgX.
                float hornMask = (1.0 - smoothstep(0.005, 0.04, furLen))
                    * smoothstep(0.42, 0.50, rough) * (1.0 - smoothstep(0.62, 0.70, rough))
                    * smoothstep(0.70, 0.80, vRest.y);
                albedo = mix(albedo, mix(albedo, vec3(0.92, 0.82, 0.70), 0.52) * 1.02, hornMask);

                // Undercoat sits slightly deeper where long fur covers it; bare features (horns, nose,
                // inner ears, toe tips, smile seam, open mouth cavity) keep full calibrated reflectance!
                float bedDepth = mix(1.0, 0.70, smoothstep(0.015, 0.22, effFurLen));

                // Bare hard/matte features use tighter diffuse wrap for crisp sculptural modeling
                float wrap = mix(0.20, 0.30, smoothstep(0.02, 0.20, effFurLen));
                vec3 color = studioDiffuse(vWorld, N, V, albedo, ao, wrap) * bedDepth;

                // Specular response driven by per-vertex roughness:
                //   - Glossy pink nose (rough ~0.24): crisp bright studio highlight
                //   - Ribbed ivory horns (rough ~0.56): soft satin ceramic luster
                //   - Suede inner ears (rough ~0.86): gentle velvet grazing sheen
                float ndv = clamp(dot(N, V), 0.0, 1.0);
                float fresnel = 0.04 + 0.96 * pow(1.0 - ndv, 5.0);
                float specScale = mix(0.42, 0.08, smoothstep(0.20, 0.88, rough)) * (1.0 - 0.75 * smoothstep(0.02, 0.20, furLen));

                vec3 winDir = normalize(vec3(0.46, 0.68, 0.57));
                vec3 bounceDir = normalize(vec3(-0.56, 0.58, 0.58));
                float sKey = ggxSpec(N, V, uKeyLightDir, rough);
                float sWin = ggxSpec(N, V, winDir, max(0.16, rough * 0.85));
                float sBounce = ggxSpec(N, V, bounceDir, max(0.24, rough));

                vec3 spec =
                    vec3(1.0, 0.97, 0.93) * (sKey * 0.55 + sWin * 0.75) +
                    vec3(0.78, 0.88, 1.0) * (sBounce * 0.28);
                color += spec * specScale * (0.35 + 0.65 * fresnel) * mix(ao, 1.0, 0.4);

                // Velvet / suede grazing sheen on bare inner ears & horns
                float grazing = sq(1.0 - ndv);
                float suedeSheen = smoothstep(0.65, 0.90, rough) * (1.0 - smoothstep(0.02, 0.16, furLen));
                color += (albedo * 0.45 + vec3(0.18, 0.15, 0.13)) * grazing * suedeSheen * 0.22 * ao;

                // Subtle backlit rim edge on bare horns & toes
                float rimMask = grazing * (0.45 * max(0.0, dot(N, uCoolRimDir)) + 0.45 * max(0.0, dot(N, uWarmRimDir)));
                color += vec3(0.95, 0.90, 0.82) * rimMask * (1.0 - smoothstep(0.02, 0.20, furLen)) * 0.24 * ao;

                gl_FragColor = vec4(color, 1.0);
                #include <colorspace_fragment>
            }
        `,
    });
}

/**
 * Matching plush shader for eyelids so blinks & sad droop blend seamlessly with the round teal face.
 */
export function createEyelidMaterial(uniforms) {
    return new THREE.ShaderMaterial({
        uniforms,
        vertexShader: /* glsl */ `
            varying vec3 vRest, vNormal, vWorld;
            #include <common>
            #include <skinning_pars_vertex>
            void main() {
                vec3 transformed = position;
                vec3 objectNormal = normal;
                #include <skinbase_vertex>
                #include <skinnormal_vertex>
                #include <skinning_vertex>
                vRest = position;
                vNormal = mat3(modelMatrix) * objectNormal;
                vWorld = (modelMatrix * vec4(transformed, 1.0)).xyz;
                gl_Position = projectionMatrix * viewMatrix * vec4(vWorld, 1.0);
            }
        `,
        fragmentShader: /* glsl */ `
            varying vec3 vRest, vNormal, vWorld;
            ${PLUSH_COMMON}
            float lidHash(vec3 p) {
                p = fract(p * 0.1031);
                p += dot(p, p.yzx + 33.33);
                return fract((p.x + p.y) * p.z);
            }
            void main() {
                vec3 N = normalize(vNormal);
                vec3 V = normalize(cameraPosition - vWorld);
                // Matches surrounding orbital teal plush with fine velvet tooth & subtle soft lash-rim crease
                float tooth = (lidHash(floor(vRest * 360.0)) - 0.5) * 0.045;
                vec3 albedo = vec3(0.245, 0.485, 0.505) * (1.0 + tooth);
                // Delicate dark-cocoa velvety lash shadow where upper/lower lids meet during cat slow-blink
                float lashRim = smoothstep(-0.08, -0.52, N.y) * smoothstep(0.1, 0.85, N.z);
                albedo = mix(albedo, vec3(0.042, 0.032, 0.036), lashRim * 0.72);
                float ao = 0.84 * (1.0 - 0.35 * lashRim);
                float ndv = clamp(dot(N, V), 0.0, 1.0);
                vec3 color = studioDiffuse(vWorld, N, V, albedo, ao, 0.28);
                color += (albedo * 0.5 + vec3(0.15, 0.19, 0.19)) * sq(1.0 - ndv) * 0.18;
                gl_FragColor = vec4(color, 1.0);
                #include <colorspace_fragment>
            }
        `,
    });
}

/**
 * Cycles-matched fragment-shaded multi-segment curved plush fur strands.
 * Implements:
 *   - 3-layer coat (undercoat + combed main coat + wispy guard hairs)
 *   - Cycles quadratic spline lift/comb/curl + live wind, spring-damper inertia & raycast petting
 *   - Cycles `pile_normals` (0.57 body normal mix + 0.43 rounded fiber cylinder normal)
 *   - Cycles root-to-tip tonal ramp (0.48 -> 1.44) + multi-bounce baked AO
 *   - Dual-lobe Kajiya-Kay / Marschner satin fiber sheen (R + TRT)
 *   - Cycles 0.19 translucent backlit rim scattering for soft plush halo
 */
export function createStrandMaterial(uniforms, surface) {
    return new THREE.ShaderMaterial({
        side: THREE.DoubleSide,
        uniforms: { ...uniforms, uSurface: { value: surface } },
        vertexShader: /* glsl */ `
            attribute vec3 aRoot;
            attribute vec3 aDye;
            attribute vec4 aCleanDye;   // (cleanR, cleanG, cleanB, smileMask)
            attribute vec4 aMouthEmote; // (sadPoutSeam, openLaughCavity, philtrumSoft, openOohCavity)
            attribute vec4 aWeights;    // (wb, wc, lenMeters, r1)
            attribute vec4 aSample;     // (restX, restY, restZ, r2)

            uniform sampler2D uSurface;
            uniform float uTime, uWindStrength, uPetStrength;
            uniform vec3 uWindDir, uInertiaOffset, uPetWorldPos, uPetDir;

            varying float vH;
            varying float vU;
            varying float vAO;
            varying float vGuard;
            varying vec3 vWorldPos;
            varying vec3 vSurfN;
            varying vec3 vTangent;
            varying vec3 vView;
            varying vec3 vDye;

            ${PLUSH_COMMON}

            vec4 fetchTexel(int i) {
                int width = textureSize(uSurface, 0).x;
                return texelFetch(uSurface, ivec2(i % width, i / width), 0);
            }

            vec4 interpSurface(int channel) {
                ivec3 idx = ivec3(aRoot) * 3 + channel;
                float wa = 1.0 - aWeights.x - aWeights.y;
                return fetchTexel(idx.x) * wa + fetchTexel(idx.y) * aWeights.x + fetchTexel(idx.z) * aWeights.y;
            }

            void main() {
                vec4 sPosAO = interpSurface(0);
                vec4 sNrmLift = interpSurface(1);
                vec3 root = sPosAO.xyz;
                vec3 N = normalize(sNrmLift.xyz);
                vec3 V = normalize(cameraPosition - root);

                // Real-time v12 per-shape fur retraction & dynamic smile-trench fill:
                //   - Active open mouth cavity (_MOUTH_EMOTE.g laugh / .a ooh): smoothly shrinks & culls strands
                //     so ZERO hairs poke through the open mouth/tongue.
                //   - Rest-pose :3 smile seam (aCleanDye.a + dark pigment, when uMouthHide=0): shortens strands
                //     just like Cycles (1 - 0.88 * smile) so happy/pet keep their crisp :3 smile;
                //     when uMouthHide=1 (poke/sad/tickle/feed), strands grow right back to 1.0x plump muzzle nap!
                float openMask = clamp(aMouthEmote.g * uOpenLaugh + aMouthEmote.a * uOpenOoh, 0.0, 1.0);
                float cavRetract = smoothstep(0.12, 0.58, openMask);
                if (dot(N, V) < -0.38 || cavRetract > 0.92) {
                    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
                    vH = 0.0; vU = 0.0; vAO = 1.0; vGuard = 0.0;
                    vWorldPos = root;
                    vSurfN = N; vTangent = vec3(0.0, 1.0, 0.0); vView = V; vDye = vec3(0.0);
                    return;
                }

                // Dynamic smile-line fur trim (#89 contract):
                //   - At rest / happy / pet (uMouthHide=0): only narrows the crisp :3 smile seam (aCleanDye.a ~ 0.88..1.0),
                //     leaving feathered outer corner dimples (0.45..0.60) plush and velvety.
                //   - During poke / sad / tickle / feed (uMouthHide=1): smileTrim -> 0, so the entire old smile arc
                //     fills back in with 1.0x continuous plush muzzle nap!
                float smileTrim = smoothstep(0.48, 0.88, aCleanDye.a) * (1.0 - uMouthHide);

                vec4 sCombRough = interpSurface(2);
                vec3 comb = sCombRough.xyz;
                comb = normalize(comb - N * dot(comb, N) + vec3(1e-5));
                vec3 bitangent = normalize(cross(N, comb) + vec3(1e-5));

                float baseLen = aWeights.z * (1.0 - cavRetract) * (1.0 - 0.88 * smileTrim);
                float r1 = aWeights.w;
                float r2 = aSample.w;
                float h = position.y;

                // 3-layer coat matching Cycles build_round_plush.py (42% undercoat / 50.8% main / 7.2% guard)
                float undercoat = step(r1, 0.42);
                float guard = step(0.928, r1) * smoothstep(0.008, 0.022, baseLen);

                float len = baseLen * (0.76 + 0.36 * r2) * (1.0 - 0.37 * undercoat + 0.34 * guard);
                float lift = clamp(
                    sNrmLift.w * 1.16 + 0.16 * undercoat + 0.12 * guard + (r2 - 0.5) * 0.16,
                    0.28,
                    1.18
                );

                // Broad organic wave + subtle per-fiber splay (stronger on wispy guard hairs)
                vec3 rest = aSample.xyz;
                float w1 = sin(rest.x * 90.0 + rest.y * 70.0 + rest.z * 81.0);
                float w2 = cos(rest.x * 130.0 - rest.y * 75.0);
                float splay = ((r2 - 0.5) * (0.28 + 0.34 * guard) + w1 * 0.09);
                vec3 flow = normalize(comb + bitangent * splay + N * (w2 * 0.06 * guard));

                // Live breeze + 2nd-order motion inertia + direct raycast petting brush
                float phase = dot(root, uWindDir) * 5.2 + root.y * 2.4;
                float gust = 0.52 + 0.31 * sin(uTime * 2.25 - phase) + 0.17 * sin(uTime * 4.7 - phase * 1.6);
                vec3 deltaPet = root - uPetWorldPos;
                float pet = exp(-dot(deltaPet, deltaPet) / 0.022) * uPetStrength;
                vec3 extBend = uWindDir * (gust * uWindStrength) + uInertiaOffset + uPetDir * (pet * 0.024);
                extBend -= N * min(0.0, dot(N, extBend));
                vec3 bendTerm = extBend * min(1.0, len * 36.0);

                // Exact Cycles curved spline trajectory (embed root -0.03*N so roots never float)
                float curl = (0.045 * (r2 - 0.5) + 0.06 * w2) * h * h;
                vec3 offset =
                    N * (lift * (1.33 * h - 0.76 * h * h) - 0.03) * len +
                    flow * (0.53 * h + 0.35 * h * h) * len +
                    bitangent * (curl * len) +
                    bendTerm * (h * h);

                vec3 tangent =
                    N * (lift * (1.33 - 1.52 * h)) * len +
                    flow * (0.53 + 0.70 * h) * len +
                    bitangent * (2.0 * curl / max(h, 0.001) * len) +
                    bendTerm * (2.0 * h);
                vec3 T = normalize(tangent + vec3(1e-6));

                vec3 center = root + offset;
                vec3 sideDir = normalize(cross(V, T) + vec3(1e-6));

                // Fine silky tapered wool fiber width matching Cycles (1 - 0.925 * h^1.47)
                float baseWidth = (0.00057 + 0.00036 * r2)
                    * (1.0 + 0.18 * undercoat - 0.20 * guard)
                    * (0.78 + 0.22 * smoothstep(0.003, 0.018, baseLen))
                    * (1.0 - 0.85 * cavRetract)
                    * (1.0 - 0.55 * smileTrim);
                float taper = max(0.0, 1.0 - 0.925 * pow(h, 1.47));
                vec3 world = center + sideDir * (position.x * baseWidth * taper);

                vec3 strandCol;
                float strandAO;
                applyAnatomicalMouth(aDye, aCleanDye, aMouthEmote, clamp(sPosAO.w, 0.22, 1.0), strandCol, strandAO);
                vH = h;
                vU = position.x;
                vAO = strandAO;
                vGuard = guard;
                vWorldPos = world;
                vSurfN = N;
                vTangent = T;
                vView = normalize(cameraPosition - world);
                vDye = applyInteractiveBlush(rest, strandCol);

                gl_Position = projectionMatrix * viewMatrix * vec4(world, 1.0);
            }
        `,
        fragmentShader: /* glsl */ `
            varying float vH;
            varying float vU;
            varying float vAO;
            varying float vGuard;
            varying vec3 vWorldPos;
            varying vec3 vSurfN;
            varying vec3 vTangent;
            varying vec3 vView;
            varying vec3 vDye;

            ${PLUSH_COMMON}

            // Kajiya-Kay / Marschner longitudinal specular helper
            float strandSpec(vec3 T, vec3 V, vec3 L, float power) {
                vec3 H = normalize(V + L);
                float tdH = dot(T, H);
                float sinTH = sqrt(max(0.0, 1.0 - tdH * tdH));
                return pow(sinTH, power);
            }

            void main() {
                vec3 Nsurf = normalize(vSurfN);
                vec3 T = normalize(vTangent);
                vec3 V = normalize(vView);

                // Cylindrical cross-section fiber normal (eliminates flat-strip appearance!)
                vec3 binorm = normalize(cross(V, T) + vec3(1e-5));
                vec3 nCyl = normalize(cross(T, binorm) + binorm * (vU * 0.58));

                // Cycles light_plush_portrait.py: 0.57 body surface normal mix for unified 3D facial form
                vec3 Nshade = normalize(mix(nCyl, Nsurf, 0.57));

                // Cycles root-to-tip tonal ramp (0.46 -> 1.36): rich deep plush roots, silky soft tips
                float rootTip = mix(0.46, 1.36, pow(vH, 0.88));

                // AO is strongest at the root bed and lifts gently toward sunlit tips
                float effAO = mix(vAO * 0.74, mix(vAO, 1.0, 0.42), vH);

                // Diffuse studio lighting with Cycles softbox wrap (0.26 preserves rich cheek/chin shading)
                vec3 color = studioDiffuse(vWorldPos, Nshade, V, vDye, effAO, 0.26) * rootTip;

                // Dual-lobe Kajiya-Kay / Marschner satin sheen (inspired by ShellFurURP_Marschner.hlsl):
                //   R-lobe: primary warm-white cuticle sheen
                //   TRT-lobe: secondary colored internal fiber luster
                float ndKeyGate = smoothstep(-0.25, 0.45, dot(Nsurf, uKeyLightDir));
                vec3 T_R = normalize(T - 0.08 * Nsurf);
                vec3 T_TRT = normalize(T + 0.14 * Nsurf);
                float rLobe = strandSpec(T_R, V, uKeyLightDir, 38.0);
                float trtLobe = strandSpec(T_TRT, V, uKeyLightDir, 12.0);
                float tipGate = 0.25 + 0.75 * vH;
                color += ndKeyGate * tipGate * (
                    vec3(0.095, 0.090, 0.082) * rLobe +
                    vDye * vec3(0.14, 0.135, 0.125) * trtLobe
                ) * mix(vAO, 1.0, 0.45);

                // Cycles 0.19 ShaderNodeBsdfTranslucent backlit scattering & soft plush silhouette halo
                float grazing = pow(1.0 - clamp(dot(Nsurf, V), 0.0, 1.0), 2.1);
                float backCool = pow(clamp(dot(-V, uCoolRimDir) * 0.5 + 0.5, 0.0, 1.0), 1.6) *
                                 smoothstep(-0.2, 0.75, dot(Nsurf, uCoolRimDir));
                float backWarm = pow(clamp(dot(-V, uWarmRimDir) * 0.5 + 0.5, 0.0, 1.0), 1.6) *
                                 smoothstep(-0.2, 0.75, dot(Nsurf, uWarmRimDir));
                float backKey = max(0.0, dot(Nsurf, uKeyLightDir)) * grazing;

                vec3 haloTint = mix(vDye, vec3(1.0), 0.36);
                vec3 rimLight =
                    vec3(0.32, 0.36, 0.39) * (backCool + grazing * 0.35 * max(0.0, dot(Nsurf, uCoolRimDir))) +
                    vec3(0.34, 0.30, 0.22) * (backWarm + grazing * 0.35 * max(0.0, dot(Nsurf, uWarmRimDir))) +
                    vec3(0.24, 0.22, 0.19) * backKey;
                color += haloTint * rimLight * (0.28 + 0.72 * vH) * (1.0 + 0.28 * vGuard) * mix(vAO, 1.0, 0.55);

                // Subtle cylindrical cross-section darkening at ribbon edges for organic wool fiber depth
                float fiberRound = 0.87 + 0.13 * sqrt(max(0.0, 1.0 - vU * vU));
                color *= fiberRound;

                gl_FragColor = vec4(color, 1.0);
                #include <colorspace_fragment>
            }
        `,
    });
}
