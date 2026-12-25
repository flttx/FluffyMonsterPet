import * as THREE from 'three';

const { smoothstep, lerp } = THREE.MathUtils;
const step = (a, b, x) => smoothstep(x, a, b);
const V = THREE.Vector3;

// The A-pose asset is one metre tall, Y up, face towards +Z. Work in bind
// space so markings and hair roots stay on the skin during all eleven clips.
function groomAt(p, n, d, ear, inner) {
    const { x, y, z } = p,
        ax = Math.abs(x);
    const front = step(0.025, 0.12, z);
    const head = step(0.43, 0.505, y);
    const cheek = Math.hypot(ax - 0.164, y - 0.578);
    const muzzle = Math.hypot(x, (y - 0.57) * 1.4);
    const eye = Math.hypot(ax - 0.106, y - 0.641);
    const brow = Math.hypot((ax - 0.109) * 0.39, y - 0.737);
    const arm = step(0.205, 0.265, ax) * step(0.245, 0.335, y) * (1 - step(0.47, 0.54, y));
    const face = front * head;
    const belly = front * (1 - head) * (1 - arm);
    const paw = (1 - step(0.065, 0.107, y)) * step(-0.015, 0.112, z) + arm * step(0.409, 0.451, ax);

    // Tangent flow follows the anatomy. Broad waves break up parallel rows
    // without changing direction at a UV seam.
    d.set(-x * 0.55, -1, 0.08);
    d.lerp(new V(x * 3, -1, 0.1), belly);
    d.lerp(new V(Math.sign(x), -0.25, 0.1), arm);
    d.lerp(new V(x * 4, -0.7, -0.25), head);
    d.lerp(new V(x * 2, -1.07 + Math.abs(x) * 2, 0.015), face);
    d.lerp(new V(x * 2.5, -0.45, 0.06), face * step(0.68, 0.825, y));
    d.lerp(new V(-x * 1.6, -0.8, 0.14), face * (1 - step(0.47, 0.552, y)));
    d.lerp(new V(x * 1.1, -0.85, 0.12), face * (1 - step(0.031, 0.074, cheek)));
    // Lay the same short coat across the dome and down the forehead.
    d.lerp(new V(x * 2, -0.48, 0.6), step(0.75, 0.862, y) * (1 - ear));
    d.lerp(new V(x - Math.sign(x) * 0.317, y - 0.695, -0.035).normalize(), ear);
    d.x += 0.1 * Math.sin(64 * y + 35 * x + 13 * z) + 0.065 * Math.sin(146 * y - 92 * z);
    d.y += 0.1 * Math.cos(76 * x + 31 * z) + 0.045 * Math.sin(183 * x + 115 * y);
    d.addScaledVector(n, -d.dot(n)).normalize();

    let length = lerp(0.031, 0.025, head);
    length += 0.011 * belly + 0.01 * ear;
    length *= 1 - 0.45 * (1 - step(0.06, 0.151, y));
    length *= 1 - 0.12 * arm;
    length *= 1 - 0.48 * face * (1 - step(0.47, 0.553, y));
    length *= 1 - 0.53 * face * (1 - step(0.033, 0.115, cheek));
    length *= 1 - 0.66 * face * (1 - step(0.067, 0.13, muzzle));
    length *= 1 - face * (1 - step(0.043, 0.076, eye));
    length *=
        (1 - inner) *
        (1 - face * (1 - step(0.012, 0.03, brow))) *
        (1 - Math.min(1, paw)) *
        step(0.018, 0.051, y);
    return length;
}

// A single indexed strip per hair. Sample triangles by area instead of
// UV density. Seeded sampling keeps stills and motion free of re-seeding.
export function buildCoat(body, density) {
    const geom = body.geometry;
    const { position, normal, skinIndex, skinWeight, color } = geom.attributes;
    const count = position.count;
    const index = geom.index.array;
    const comb = new Float32Array(count * 3),
        lengths = new Float32Array(count);
    const p = new V(),
        n = new V(),
        d = new V();
    const earBones = body.skeleton.bones.map((b) => b.name.startsWith('Ear_'));
    for (let i = 0; i < count; ++i) {
        const ear = Number(earBones[skinIndex.getX(i)]);
        const inner = ear * step(0.3, 0.49, color.getX(i));
        lengths[i] = groomAt(
            p.fromBufferAttribute(position, i),
            n.fromBufferAttribute(normal, i),
            d,
            ear,
            inner
        );
        d.toArray(comb, i * 3);
    }
    let seed = 1151;
    function random() {
        seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
        return seed / 4294967296;
    }
    const roots = [],
        weights = [],
        samples = [],
        dyes = [];
    for (let i = 0; i < index.length; i += 3) {
        const a = index[i],
            b = index[i + 1],
            c = index[i + 2];
        p.fromBufferAttribute(position, a);
        n.fromBufferAttribute(position, b).sub(p);
        d.fromBufferAttribute(position, c).sub(p);
        const area = 0.5 * new V().crossVectors(n, d).length();
        const hairs = Math.floor(area * density + random());
        for (let j = 0; j < hairs; j++) {
            const u = Math.sqrt(random()),
                v = u * random();
            const wa = 1 - u,
                wb = u - v,
                wc = v;
            const len = lengths[a] * wa + lengths[b] * wb + lengths[c] * wc;
            if (len < 0.0015) continue;
            roots.push(a, b, c);
            for (let k = 0; k < 3; k++) {
                dyes.push(
                    color.getComponent(a, k) * wa +
                        color.getComponent(b, k) * wb +
                        color.getComponent(c, k) * wc
                );
            }
            weights.push(wb, wc, len, random());
            samples.push(
                p.x + n.x * wb + d.x * wc,
                p.y + n.y * wb + d.y * wc,
                p.z + n.z * wb + d.z * wc,
                random()
            );
        }
    }
    const strips = new THREE.InstancedBufferGeometry();
    strips.setAttribute(
        'position',
        new THREE.Float32BufferAttribute([-1, 0, 0, 1, 0, 0, -1, 0.51, 0, 1, 0.51, 0, 0, 1, 0], 3)
    );
    strips.setIndex([0, 1, 2, 2, 1, 3, 2, 3, 4]);
    strips.setAttribute('aRoot', new THREE.InstancedBufferAttribute(new Uint16Array(roots), 3));
    strips.setAttribute('aWeights', new THREE.InstancedBufferAttribute(new Float32Array(weights), 4));
    strips.setAttribute('aSample', new THREE.InstancedBufferAttribute(new Float32Array(samples), 4));
    strips.setAttribute('aDye', new THREE.InstancedBufferAttribute(new Float32Array(dyes), 3));
    strips.instanceCount = roots.length / 3;

    // Skin the source vertices once, not each strand. Three float texels
    // per vertex hold world position, normal and comb. Barycentric sampling
    // follows the deformed triangles exactly, including morph displacements.
    const width = 512,
        height = Math.ceil((count * 3) / width);
    const pixels = new Float32Array(width * height * 4);
    const surface = new THREE.DataTexture(pixels, width, height, THREE.RGBAFormat, THREE.FloatType);
    const matrix = new THREE.Matrix4(),
        blended = matrix.elements;
    const morphs = geom.morphAttributes.position;
    const delta = new V();
    const joints = body.skeleton.bones.map(() => new THREE.Matrix4());
    function update() {
        const { bones, boneInverses } = body.skeleton;
        for (let j = 0; j < bones.length; j++) {
            joints[j].multiplyMatrices(bones[j].matrixWorld, boneInverses[j]).multiply(body.bindMatrix);
        }
        for (let i = 0; i < count; i++) {
            p.fromBufferAttribute(position, i);
            for (let k = 0; k < morphs.length; k++) {
                const influence = body.morphTargetInfluences[k];
                if (influence) p.addScaledVector(delta.fromBufferAttribute(morphs[k], i), influence);
            }
            blended.fill(0);
            for (let k = 0; k < 4; k++) {
                const w = skinWeight.getComponent(i, k);
                if (!w) continue;
                const joint = joints[skinIndex.getComponent(i, k)].elements;
                for (let m = 0; m < 16; m++) blended[m] += w * joint[m];
            }
            p.applyMatrix4(matrix).toArray(pixels, i * 12);
            n.fromBufferAttribute(normal, i)
                .transformDirection(matrix)
                .toArray(pixels, i * 12 + 4);
            d.fromArray(comb, i * 3)
                .transformDirection(matrix)
                .toArray(pixels, i * 12 + 8);
        }
        surface.needsUpdate = true;
    }
    return { strips, surface, update };
}
