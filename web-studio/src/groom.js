import * as THREE from 'three';

const V = THREE.Vector3;

function getAttr(geom, ...names) {
    for (const n of names) {
        if (geom.attributes[n]) return geom.attributes[n];
    }
    return null;
}

/**
 * Data-driven Cycles-matched groom generator.
 * Reads per-vertex `color` (Coat), `_fur_data` [length_norm, baked_ao, lift_norm, roughness],
 * and `_fur_flow` (Cycles tangent comb vector) directly from `MonsterBody`.
 * Zero hardcoded legacy coordinates; guarantees 0 stray strands on horns, nose, eyes, smile line & toe tips.
 */
export function buildCoat(body, density = 128000) {
    const geom = body.geometry;
    const { position, normal, skinIndex, skinWeight, color } = geom.attributes;
    const furData = getAttr(geom, '_fur_data', '_FUR_DATA');
    const furFlow = getAttr(geom, '_fur_flow', '_FUR_FLOW');
    const mouthClean = getAttr(geom, '_mouth_clean', '_MOUTH_CLEAN');
    const mouthEmote = getAttr(geom, '_mouth_emote', '_MOUTH_EMOTE');
    const count = position.count;
    const index = geom.index ? geom.index.array : null;

    if (!furData || !furFlow) {
        console.warn('[groom] Missing _fur_data or _fur_flow on MonsterBody; falling back to defaults.');
    }

    // Auto-detect whether _fur_flow is already in glTF Y-up or still in Blender Z-up (x, y, z) -> (x, z, -y).
    let swizzleZUp = false;
    if (furFlow) {
        let absRaw = 0;
        let absYup = 0;
        let samplesChecked = 0;
        const stepStride = Math.max(1, Math.floor(count / 1200));
        for (let i = 0; i < count; i += stepStride) {
            const nx = normal.getX(i), ny = normal.getY(i), nz = normal.getZ(i);
            const fx = furFlow.getX(i), fy = furFlow.getY(i), fz = furFlow.getZ(i);
            const flen = Math.hypot(fx, fy, fz);
            if (flen < 1e-4) continue;
            absRaw += Math.abs(nx * fx + ny * fy + nz * fz) / flen;
            absYup += Math.abs(nx * fx + ny * fz + nz * -fy) / flen;
            samplesChecked++;
        }
        if (samplesChecked > 0 && absYup + 0.05 < absRaw) {
            swizzleZUp = true;
        }
    }

    const comb = new Float32Array(count * 3);
    const lengths = new Float32Array(count); // meters (1.0 norm = 60mm = 0.06m)
    const aos = new Float32Array(count);
    const lifts = new Float32Array(count);
    const roughs = new Float32Array(count);

    for (let i = 0; i < count; i++) {
        const nx = normal.getX(i), ny = normal.getY(i), nz = normal.getZ(i);
        const lenNorm = furData ? furData.getX(i) : 0.4;
        const ao = furData ? furData.getY(i) : 0.9;
        const lift = furData ? furData.getZ(i) : 0.55;
        const rough = furData ? furData.getW(i) : 0.74;

        lengths[i] = lenNorm * 0.06;
        aos[i] = ao;
        lifts[i] = lift;
        roughs[i] = rough;

        let fx = 0, fy = -1, fz = 0;
        if (furFlow) {
            const rx = furFlow.getX(i), ry = furFlow.getY(i), rz = furFlow.getZ(i);
            if (swizzleZUp) {
                fx = rx;
                fy = rz;
                fz = -ry;
            } else {
                fx = rx;
                fy = ry;
                fz = rz;
            }
        }
        // Orthonormalize comb flow onto the vertex tangent plane
        const dot = fx * nx + fy * ny + fz * nz;
        fx -= nx * dot;
        fy -= ny * dot;
        fz -= nz * dot;
        const mag = Math.hypot(fx, fy, fz);
        if (mag > 1e-5) {
            comb[i * 3] = fx / mag;
            comb[i * 3 + 1] = fy / mag;
            comb[i * 3 + 2] = fz / mag;
        } else {
            // Safe tangent fallback
            const tx = Math.abs(ny) < 0.9 ? 0 : 1;
            const ty = Math.abs(ny) < 0.9 ? -1 : 0;
            const d2 = tx * nx + ty * ny;
            const bx = tx - nx * d2, by = ty - ny * d2, bz = -nz * d2;
            const bm = Math.hypot(bx, by, bz) || 1;
            comb[i * 3] = bx / bm;
            comb[i * 3 + 1] = by / bm;
            comb[i * 3 + 2] = bz / bm;
        }
    }

    // Seeded deterministic PRNG for flicker-free stills & animation
    let seed = 17329;
    function random() {
        seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
        return seed / 4294967296;
    }

    const triCount = index ? index.length / 3 : count / 3;
    const roots = [];
    const weights = [];
    const samples = [];
    const dyes = [];
    const cleanDyes = [];
    const mouthEmotes = [];

    const pA = new V(), e1 = new V(), e2 = new V(), cross = new V();

    for (let t = 0; t < triCount; t++) {
        const a = index ? index[t * 3] : t * 3;
        const b = index ? index[t * 3 + 1] : t * 3 + 1;
        const c = index ? index[t * 3 + 2] : t * 3 + 2;

        const la = lengths[a], lb = lengths[b], lc = lengths[c];
        // Strictly exclude any triangle touching bald features (horns, nose, eyes, smile line, toe tips).
        if (la <= 0.0005 || lb <= 0.0005 || lc <= 0.0005) continue;

        pA.fromBufferAttribute(position, a);
        e1.fromBufferAttribute(position, b).sub(pA);
        e2.fromBufferAttribute(position, c).sub(pA);
        const area = 0.5 * cross.crossVectors(e1, e2).length();
        if (area < 1e-10) continue;

        const meanLen = (la + lb + lc) * (1 / 3);
        // Match Cycles density boost on short velvety facial pile (<15mm) and fluffy outer rims (>28mm)
        const shortBoost = meanLen < 0.015 ? 1.62 : 1.0;
        const rimBoost = meanLen > 0.028 ? 1.18 : 1.0;
        const hairs = Math.floor(area * density * shortBoost * rimBoost + random());

        for (let j = 0; j < hairs; j++) {
            const u = Math.sqrt(random());
            const v = u * random();
            const wa = 1 - u;
            const wb = u - v;
            const wc = v;

            const len = la * wa + lb * wb + lc * wc;
            if (len < 0.0012) continue;

            const r1 = random(); // layer selector + length variation
            const r2 = random(); // width + frizz + tone jitter

            roots.push(a, b, c);
            weights.push(wb, wc, len, r1);
            samples.push(
                pA.x + e1.x * wb + e2.x * wc,
                pA.y + e1.y * wb + e2.y * wc,
                pA.z + e1.z * wb + e2.z * wc,
                r2
            );

            // Interpolate Coat linear RGB with subtle Cycles-style per-fiber warmth/value jitter
            const rCol = color ? color.getX(a) * wa + color.getX(b) * wb + color.getX(c) * wc : 0.25;
            const gCol = color ? color.getY(a) * wa + color.getY(b) * wb + color.getY(c) * wc : 0.52;
            const bCol = color ? color.getZ(a) * wa + color.getZ(b) * wb + color.getZ(c) * wc : 0.54;

            const undercoat = r1 < 0.42 ? 1 : 0;
            const guard = r1 > 0.928 && len > 0.009 ? 1 : 0;
            // Softer tonal jitter on bright cream belly so it reads velvety-smooth like Cycles
            const luma = 0.2126 * rCol + 0.7152 * gCol + 0.0722 * bCol;
            const jitterAmp = luma > 0.65 ? 0.14 : 0.20;
            const fiberTone = Math.max(0.70, Math.min(1.38, 1.02 + (r2 - 0.5) * jitterAmp + 0.15 * guard - 0.14 * undercoat));

            dyes.push(rCol * fiberTone, gCol * fiberTone, bCol * fiberTone);

            // v5 Dynamic Mouth: clean mouthless muzzle color + smile_mask (same fiberTone so transition is seamless)
            if (mouthClean) {
                const cr = mouthClean.getX(a) * wa + mouthClean.getX(b) * wb + mouthClean.getX(c) * wc;
                const cg = mouthClean.getY(a) * wa + mouthClean.getY(b) * wb + mouthClean.getY(c) * wc;
                const cb = mouthClean.getZ(a) * wa + mouthClean.getZ(b) * wb + mouthClean.getZ(c) * wc;
                const cm = mouthClean.getW(a) * wa + mouthClean.getW(b) * wb + mouthClean.getW(c) * wc;
                cleanDyes.push(cr * fiberTone, cg * fiberTone, cb * fiberTone, cm);
            } else {
                cleanDyes.push(rCol * fiberTone, gCol * fiberTone, bCol * fiberTone, 0.0);
            }

            // v11 Anatomical Cat Mouth: VEC4 [sad_pout_seam, open_laugh_cavity, philtrum_soft, open_ooh_cavity]
            if (mouthEmote) {
                const er = mouthEmote.getX(a) * wa + mouthEmote.getX(b) * wb + mouthEmote.getX(c) * wc;
                const eg = mouthEmote.getY(a) * wa + mouthEmote.getY(b) * wb + mouthEmote.getY(c) * wc;
                const eb = mouthEmote.getZ(a) * wa + mouthEmote.getZ(b) * wb + mouthEmote.getZ(c) * wc;
                const ea = mouthEmote.getW(a) * wa + mouthEmote.getW(b) * wb + mouthEmote.getW(c) * wc;
                mouthEmotes.push(er, eg, eb, ea);
            } else {
                mouthEmotes.push(0.0, 0.0, 0.0, 0.0);
            }
        }
    }

    // 4-segment smoothly curved, finely tapered strand ribbon (9 verts, 7 tris)
    // position.x in [-1, 1] is cross-fiber U, position.y in [0, 1] is root-to-tip H.
    const strips = new THREE.InstancedBufferGeometry();
    strips.setAttribute(
        'position',
        new THREE.Float32BufferAttribute(
            [
                -1, 0.00, 0,  1, 0.00, 0,
                -1, 0.24, 0,  1, 0.24, 0,
                -1, 0.50, 0,  1, 0.50, 0,
                -1, 0.77, 0,  1, 0.77, 0,
                 0, 1.00, 0,
            ],
            3
        )
    );
    strips.setIndex([
        0, 1, 2,  2, 1, 3,
        2, 3, 4,  4, 3, 5,
        4, 5, 6,  6, 5, 7,
        6, 7, 8,
    ]);

    const RootArray = count <= 65535 ? Uint16Array : Float32Array;
    strips.setAttribute('aRoot', new THREE.InstancedBufferAttribute(new RootArray(roots), 3));
    strips.setAttribute('aWeights', new THREE.InstancedBufferAttribute(new Float32Array(weights), 4));
    strips.setAttribute('aSample', new THREE.InstancedBufferAttribute(new Float32Array(samples), 4));
    strips.setAttribute('aDye', new THREE.InstancedBufferAttribute(new Float32Array(dyes), 3));
    strips.setAttribute('aCleanDye', new THREE.InstancedBufferAttribute(new Float32Array(cleanDyes), 4));
    strips.setAttribute('aMouthEmote', new THREE.InstancedBufferAttribute(new Float32Array(mouthEmotes), 4));
    strips.instanceCount = roots.length / 3;

    // Skin source vertices once per frame into a 3-texel-per-vertex RGBA Float DataTexture:
    //   texel 3*i + 0: (worldPos.xyz, bakedAO)
    //   texel 3*i + 1: (worldNorm.xyz, lift)
    //   texel 3*i + 2: (worldComb.xyz, roughness)
    const width = 512;
    const height = Math.ceil((count * 3) / width);
    const pixels = new Float32Array(width * height * 4);
    const surface = new THREE.DataTexture(pixels, width, height, THREE.RGBAFormat, THREE.FloatType);
    surface.magFilter = THREE.NearestFilter;
    surface.minFilter = THREE.NearestFilter;
    surface.generateMipmaps = false;

    // Pre-fill static W channels (AO, lift, roughness)
    for (let i = 0; i < count; i++) {
        const base = i * 12;
        pixels[base + 3] = aos[i];
        pixels[base + 7] = lifts[i];
        pixels[base + 11] = roughs[i];
    }

    // Fast flat-array skinning buffers (zero per-vertex Vector3/Matrix4 allocations)
    const posArr = position.array;
    const normArr = normal.array;
    const idxArr = skinIndex.array;
    const wgtArr = skinWeight.array;
    const morphAttrs = geom.morphAttributes.position || [];
    const morphArrs = morphAttrs.map((m) => m.array);
    const morphNormAttrs = geom.morphAttributes.normal || [];
    const morphNormArrs = morphNormAttrs.map((m) => m.array);

    const joints = body.skeleton.bones.map(() => new THREE.Matrix4());
    const jointElems = joints.map((m) => m.elements);
    const activeMorphs = [];
    const activeMorphW = [];
    const boundsMin = new THREE.Vector3();
    const boundsMax = new THREE.Vector3();
    const boundsBox = new THREE.Box3();
    const hitPoint = new THREE.Vector3();
    const hitRest = new THREE.Vector3();
    const hitNormal = new THREE.Vector3();

    function update() {
        const { bones, boneInverses } = body.skeleton;
        const bindMatrix = body.bindMatrix;
        for (let j = 0; j < bones.length; j++) {
            joints[j].multiplyMatrices(bones[j].matrixWorld, boneInverses[j]).multiply(bindMatrix);
        }

        // Gather only non-zero morph targets this frame
        activeMorphs.length = 0;
        activeMorphW.length = 0;
        const influences = body.morphTargetInfluences;
        if (influences) {
            for (let k = 0; k < morphArrs.length; k++) {
                const inf = influences[k];
                if (inf && Math.abs(inf) > 1e-4) {
                    activeMorphs.push(k);
                    activeMorphW.push(inf);
                }
            }
        }
        const mCount = activeMorphs.length;
        let minX = Infinity, minY = Infinity, minZ = Infinity;
        let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;

        for (let i = 0; i < count; i++) {
            const i3 = i * 3;
            const i4 = i * 4;

            let px = posArr[i3], py = posArr[i3 + 1], pz = posArr[i3 + 2];
            let nx = normArr[i3], ny = normArr[i3 + 1], nz = normArr[i3 + 2];

            for (let m = 0; m < mCount; m++) {
                const k = activeMorphs[m];
                const inf = activeMorphW[m];
                const ma = morphArrs[k];
                px += ma[i3] * inf;
                py += ma[i3 + 1] * inf;
                pz += ma[i3 + 2] * inf;
                const mn = morphNormArrs[k];
                if (mn) {
                    nx += mn[i3] * inf;
                    ny += mn[i3 + 1] * inf;
                    nz += mn[i3 + 2] * inf;
                }
            }

            const w0 = wgtArr[i4], w1 = wgtArr[i4 + 1], w2 = wgtArr[i4 + 2], w3 = wgtArr[i4 + 3];
            const j0 = jointElems[idxArr[i4]];
            let m0 = w0 * j0[0], m1 = w0 * j0[1], m2 = w0 * j0[2];
            let m4 = w0 * j0[4], m5 = w0 * j0[5], m6 = w0 * j0[6];
            let m8 = w0 * j0[8], m9 = w0 * j0[9], m10 = w0 * j0[10];
            let m12 = w0 * j0[12], m13 = w0 * j0[13], m14 = w0 * j0[14];

            if (w1 > 0) {
                const j1 = jointElems[idxArr[i4 + 1]];
                m0 += w1 * j1[0]; m1 += w1 * j1[1]; m2 += w1 * j1[2];
                m4 += w1 * j1[4]; m5 += w1 * j1[5]; m6 += w1 * j1[6];
                m8 += w1 * j1[8]; m9 += w1 * j1[9]; m10 += w1 * j1[10];
                m12 += w1 * j1[12]; m13 += w1 * j1[13]; m14 += w1 * j1[14];
            }
            if (w2 > 0) {
                const j2 = jointElems[idxArr[i4 + 2]];
                m0 += w2 * j2[0]; m1 += w2 * j2[1]; m2 += w2 * j2[2];
                m4 += w2 * j2[4]; m5 += w2 * j2[5]; m6 += w2 * j2[6];
                m8 += w2 * j2[8]; m9 += w2 * j2[9]; m10 += w2 * j2[10];
                m12 += w2 * j2[12]; m13 += w2 * j2[13]; m14 += w2 * j2[14];
            }
            if (w3 > 0) {
                const j3 = jointElems[idxArr[i4 + 3]];
                m0 += w3 * j3[0]; m1 += w3 * j3[1]; m2 += w3 * j3[2];
                m4 += w3 * j3[4]; m5 += w3 * j3[5]; m6 += w3 * j3[6];
                m8 += w3 * j3[8]; m9 += w3 * j3[9]; m10 += w3 * j3[10];
                m12 += w3 * j3[12]; m13 += w3 * j3[13]; m14 += w3 * j3[14];
            }

            const base = i * 12;
            // World position
            const wx = m0 * px + m4 * py + m8 * pz + m12;
            const wy = m1 * px + m5 * py + m9 * pz + m13;
            const wz = m2 * px + m6 * py + m10 * pz + m14;
            pixels[base] = wx;
            pixels[base + 1] = wy;
            pixels[base + 2] = wz;
            if (wx < minX) minX = wx;
            if (wy < minY) minY = wy;
            if (wz < minZ) minZ = wz;
            if (wx > maxX) maxX = wx;
            if (wy > maxY) maxY = wy;
            if (wz > maxZ) maxZ = wz;

            // World normal
            let wnx = m0 * nx + m4 * ny + m8 * nz;
            let wny = m1 * nx + m5 * ny + m9 * nz;
            let wnz = m2 * nx + m6 * ny + m10 * nz;
            const nLen = Math.hypot(wnx, wny, wnz) || 1;
            pixels[base + 4] = wnx / nLen;
            pixels[base + 5] = wny / nLen;
            pixels[base + 6] = wnz / nLen;

            // World comb tangent
            const cx = comb[i3], cy = comb[i3 + 1], cz = comb[i3 + 2];
            let wcx = m0 * cx + m4 * cy + m8 * cz;
            let wcy = m1 * cx + m5 * cy + m9 * cz;
            let wcz = m2 * cx + m6 * cy + m10 * cz;
            const cLen = Math.hypot(wcx, wcy, wcz) || 1;
            pixels[base + 8] = wcx / cLen;
            pixels[base + 9] = wcy / cLen;
            pixels[base + 10] = wcz / cLen;
        }
        boundsMin.set(minX - 0.03, minY - 0.03, minZ - 0.03);
        boundsMax.set(maxX + 0.03, maxY + 0.03, maxZ + 0.03);
        boundsBox.set(boundsMin, boundsMax);
        surface.needsUpdate = true;
    }

    /**
     * Exact zero-allocation raycast directly against the live skinned world vertices in `pixels`.
     * Works accurately in every pose (peek, intro, seated sad, airborne poke) and from any 360-deg orbit angle,
     * returning both the world hit point and bind-space `restPos` (for head vs belly tap zones).
     */
    function raycast(ray) {
        if (!ray.intersectsBox(boundsBox)) return null;
        const ox = ray.origin.x, oy = ray.origin.y, oz = ray.origin.z;
        const dx = ray.direction.x, dy = ray.direction.y, dz = ray.direction.z;
        let bestT = Infinity;
        let bestA = -1, bestB = -1, bestC = -1;
        let bestU = 0, bestV = 0;

        for (let t = 0; t < triCount; t++) {
            const a = index ? index[t * 3] : t * 3;
            const b = index ? index[t * 3 + 1] : t * 3 + 1;
            const c = index ? index[t * 3 + 2] : t * 3 + 2;
            const a12 = a * 12, b12 = b * 12, c12 = c * 12;

            const v0x = pixels[a12], v0y = pixels[a12 + 1], v0z = pixels[a12 + 2];
            const e1x = pixels[b12] - v0x, e1y = pixels[b12 + 1] - v0y, e1z = pixels[b12 + 2] - v0z;
            const e2x = pixels[c12] - v0x, e2y = pixels[c12 + 1] - v0y, e2z = pixels[c12 + 2] - v0z;

            const hx = dy * e2z - dz * e2y;
            const hy = dz * e2x - dx * e2z;
            const hz = dx * e2y - dy * e2x;
            const det = e1x * hx + e1y * hy + e1z * hz;
            if (det < 1e-7) continue;

            const invDet = 1.0 / det;
            const sx = ox - v0x, sy = oy - v0y, sz = oz - v0z;
            const u = invDet * (sx * hx + sy * hy + sz * hz);
            if (u < 0.0 || u > 1.0) continue;

            const qx = sy * e1z - sz * e1y;
            const qy = sz * e1x - sx * e1z;
            const qz = sx * e1y - sy * e1x;
            const v = invDet * (dx * qx + dy * qy + dz * qz);
            if (v < 0.0 || u + v > 1.0) continue;

            const dist = invDet * (e2x * qx + e2y * qy + e2z * qz);
            if (dist > 1e-4 && dist < bestT) {
                bestT = dist;
                bestA = a; bestB = b; bestC = c;
                bestU = u; bestV = v;
            }
        }
        if (bestA < 0) return null;

        const wA = 1.0 - bestU - bestV;
        hitPoint.set(ox + dx * bestT, oy + dy * bestT, oz + dz * bestT);
        const a3 = bestA * 3, b3 = bestB * 3, c3 = bestC * 3;
        hitRest.set(
            posArr[a3] * wA + posArr[b3] * bestU + posArr[c3] * bestV,
            posArr[a3 + 1] * wA + posArr[b3 + 1] * bestU + posArr[c3 + 1] * bestV,
            posArr[a3 + 2] * wA + posArr[b3 + 2] * bestU + posArr[c3 + 2] * bestV
        );
        const a12 = bestA * 12 + 4, b12 = bestB * 12 + 4, c12 = bestC * 12 + 4;
        hitNormal
            .set(
                pixels[a12] * wA + pixels[b12] * bestU + pixels[c12] * bestV,
                pixels[a12 + 1] * wA + pixels[b12 + 1] * bestU + pixels[c12 + 1] * bestV,
                pixels[a12 + 2] * wA + pixels[b12 + 2] * bestU + pixels[c12 + 2] * bestV
            )
            .normalize();
        return { point: hitPoint, restPos: hitRest, normal: hitNormal, distance: bestT };
    }

    return { strips, surface, update, raycast, boundsBox, swizzleZUp };
}
