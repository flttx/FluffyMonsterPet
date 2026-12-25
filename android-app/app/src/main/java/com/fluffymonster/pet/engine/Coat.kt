package com.fluffymonster.pet.engine

import android.opengl.Matrix
import com.google.android.filament.TransformManager
import org.json.JSONArray
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * Solves the pet's surface once per frame on the CPU: morphs, skinning, finger dents, brushed fur, wind and lighting.
 * The GPU then draws every fur shell from the same small vertex set, position(h) = root + a*h + b*h*h, which is what
 * keeps a Mali-G52 at full frame rate; doing this work per shell in the vertex shader took over 100 ms.
 */
class Coat(d: ByteBuffer, private val tm: TransformManager, entityByName: (String) -> Int) {
    private class Morph(val index: IntArray, val dp: FloatArray, val dn: FloatArray)

    val jointNames: List<String>
    private val joints: IntArray
    private val inverseBind: FloatArray
    val count: Int
    val furry: Int
    val bodyIndices: ShortArray
    val shellIndices: ShortArray
    val hitIndices: ShortArray
    val rest: FloatArray
    private val restN: FloatArray
    private val flow: FloatArray
    private val dye: FloatArray
    private val fur: FloatArray
    private val clean: FloatArray
    private val emote: FloatArray
    val jointIds: ByteArray
    private val weights: ByteArray
    private val morphs: List<Morph>

    /** Live world-space surface, also used for picking. */
    val world: FloatArray
    private val mp: FloatArray
    private val mn: FloatArray
    private val palette: FloatArray
    private val jointWorld = FloatArray(16)
    private val lastWeights: FloatArray

    // Inputs
    val mouth = FloatArray(4)
    val tint = floatArrayOf(1f, 1f, 1f)
    val eye = FloatArray(3)
    val inertia = FloatArray(3)
    var blush = 0f
    var time = 0f
    var windX = 1f
    var windZ = 0f
    var wind = 0f
    var length = 1f
    lateinit var touch: TouchField

    private val ring = 3
    private var slot = 0
    private val bodyRing: List<ByteBuffer>
    private val furRing: List<ByteBuffer>
    val bodyVertices get() = bodyRing[slot]
    val furVertices get() = furRing[slot]

    private val workers = Executors.newFixedThreadPool(3)

    init {
        d.order(ByteOrder.LITTLE_ENDIAN)
        val head = ByteArray(d.int)
        val nj = d.int
        count = d.int
        furry = d.int
        val nb = d.int; val ns = d.int; val nh = d.int; val nm = d.int
        d.get(head)
        jointNames = JSONArray(String(head)).let { a -> List(a.length()) { a.getString(it) } }
        joints = IntArray(nj) { entityByName(jointNames[it]) }
        fun f(n: Int) = FloatArray(n).also { d.asFloatBuffer().get(it); d.position(d.position() + n * 4) }
        inverseBind = f(nj * 16)
        rest = f(count * 3); restN = f(count * 3); flow = f(count * 3); dye = f(count * 3)
        fur = f(count * 4); clean = f(count * 4); emote = f(count * 4)
        jointIds = ByteArray(count * 4).also { d.get(it) }
        weights = ByteArray(count * 4).also { d.get(it) }
        morphs = List(nm) {
            val n = d.int
            val idx = IntArray(n) { d.int }
            Morph(idx, f(n * 3), f(n * 3))
        }
        fun s(n: Int) = ShortArray(n) { d.short }
        bodyIndices = s(nb); shellIndices = s(ns); hitIndices = s(nh)
        world = rest.copyOf()
        mp = rest.copyOf(); mn = restN.copyOf()
        palette = FloatArray(nj * 16)
        lastWeights = FloatArray(nm)
        fun buf(n: Int) = ByteBuffer.allocateDirect(n).order(ByteOrder.nativeOrder())
        bodyRing = List(ring) { buf(count * BODY_STRIDE) }
        furRing = List(ring) { buf(furry * FUR_STRIDE) }
    }

    fun solve(morphWeights: FloatArray) {
        slot = (slot + 1) % ring
        for (j in joints.indices) {
            tm.getWorldTransform(tm.getInstance(joints[j]), jointWorld)
            Matrix.multiplyMM(palette, j * 16, jointWorld, 0, inverseBind, j * 16)
        }
        for (m in morphs.indices) {
            val delta = morphWeights[m] - lastWeights[m]
            if (abs(delta) < 1e-4f) continue
            lastWeights[m] = morphWeights[m]
            val k = morphs[m]
            for (i in k.index.indices) {
                val v = k.index[i] * 3
                for (a in 0..2) {
                    mp[v + a] += k.dp[i * 3 + a] * delta
                    mn[v + a] += k.dn[i * 3 + a] * delta
                }
            }
        }
        val latch = CountDownLatch(3)
        val step = count / 4
        for (w in 0 until 3) workers.execute {
            try { range(w * step, (w + 1) * step) } finally { latch.countDown() }
        }
        range(3 * step, count)
        latch.await()
    }

    private fun smooth(a: Float, b: Float, x: Float): Float {
        val u = ((x - a) / (b - a)).coerceIn(0f, 1f)
        return u * u * (3f - 2f * u)
    }

    private fun range(from: Int, to: Int) {
        val body = bodyRing[slot].duplicate().order(ByteOrder.nativeOrder())
        val hair = furRing[slot].duplicate().order(ByteOrder.nativeOrder())
        val pal = palette
        val tp = touch.pos; val td = touch.dir
        val hide = mouth[0]; val sad = mouth[1]; val laugh = mouth[2]; val ooh = mouth[3]
        val extraBlush = max(0f, blush - 0.30f)
        for (v in from until to) {
            val v3 = v * 3; val v4 = v * 4
            // Skin
            var m0 = 0f; var m1 = 0f; var m2 = 0f; var m4 = 0f; var m5 = 0f; var m6 = 0f
            var m8 = 0f; var m9 = 0f; var m10 = 0f; var m12 = 0f; var m13 = 0f; var m14 = 0f
            for (k in 0..3) {
                val w = (weights[v4 + k].toInt() and 255) * (1f / 255f)
                if (w == 0f) break
                val o = (jointIds[v4 + k].toInt() and 255) * 16
                m0 += w * pal[o]; m1 += w * pal[o + 1]; m2 += w * pal[o + 2]
                m4 += w * pal[o + 4]; m5 += w * pal[o + 5]; m6 += w * pal[o + 6]
                m8 += w * pal[o + 8]; m9 += w * pal[o + 9]; m10 += w * pal[o + 10]
                m12 += w * pal[o + 12]; m13 += w * pal[o + 13]; m14 += w * pal[o + 14]
            }
            val x0 = mp[v3]; val y0 = mp[v3 + 1]; val z0 = mp[v3 + 2]
            var x = m0 * x0 + m4 * y0 + m8 * z0 + m12
            var y = m1 * x0 + m5 * y0 + m9 * z0 + m13
            var z = m2 * x0 + m6 * y0 + m10 * z0 + m14
            val a = mn[v3]; val b = mn[v3 + 1]; val c = mn[v3 + 2]
            var nx = m0 * a + m4 * b + m8 * c; var ny = m1 * a + m5 * b + m9 * c; var nz = m2 * a + m6 * b + m10 * c
            val nl = 1f / sqrt(nx * nx + ny * ny + nz * nz + 1e-12f)
            nx *= nl; ny *= nl; nz *= nl

            // Fingers: 0-1 dent the body, all six comb the fur.
            var bx = 0f; var by = 0f; var bz = 0f; var dent = 0f
            for (i in 0..5) {
                val o = i * 4
                val s = td[o + 3]; val depth = tp[o + 3]
                if (s < 0.01f && depth < 1e-4f) continue
                val dx = x - tp[o]; val dy = y - tp[o + 1]; val dz = z - tp[o + 2]
                val u = 1f - (dx * dx + dy * dy + dz * dz) * (1f / 0.0230f)
                if (u <= 0f) continue
                val k = u * u * u
                dent += depth * k
                val g = s * k
                bx += td[o] * g; by += td[o + 1] * g; bz += td[o + 2] * g
            }
            x -= nx * dent; y -= ny * dent; z -= nz * dent
            world[v3] = x; world[v3 + 1] = y; world[v3 + 2] = z

            // Mouth paint and blush, in linear light
            var r = dye[v3]; var g = dye[v3 + 1]; var bl = dye[v3 + 2]
            var ao = max(fur[v4 + 1], 0.22f)
            val ca = clean[v4 + 3]
            var cavity = 0f
            if (ca > 0.002f || emote[v4] + emote[v4 + 1] + emote[v4 + 2] + emote[v4 + 3] > 0.002f) {
                var erase = min(1f, hide * ca * 2.2f)
                erase *= 1f - min(0.55f, emote[v4 + 2] * sad * 0.55f) * 0.65f
                r += (clean[v4] - r) * erase; g += (clean[v4 + 1] - g) * erase; bl += (clean[v4 + 2] - bl) * erase
                ao += (max(ao, 0.95f) - ao) * erase
                val crease = min(1f, sad * emote[v4] * 1.55f)
                r += (0.048f - r) * crease * 0.94f; g += (0.014f - g) * crease * 0.94f; bl += (0.015f - bl) * crease * 0.94f
                ao *= 1f - 0.68f * crease
                cavity = (emote[v4 + 1] * laugh + emote[v4 + 3] * ooh).coerceIn(0f, 1f)
                val rim = smooth(0.04f, 0.48f, cavity) * 0.72f
                r += (0.175f - r) * rim; g += (0.048f - g) * rim; bl += (0.062f - bl) * rim
                val deep = smooth(0.28f, 0.88f, cavity) * 0.96f
                r += (0.042f - r) * deep; g += (0.007f - g) * deep; bl += (0.014f - bl) * deep
                ao = (ao * (1f - 0.76f * smooth(0.10f, 0.85f, cavity))).coerceIn(0.14f, 1f)
            }
            if (extraBlush > 0f && rest[v3 + 2] > 0.11f) {
                val qx = (abs(rest[v3]) - 0.127f) / 0.048f; val qy = (rest[v3 + 1] - 0.577f) / 0.045f
                val q = sqrt(qx * qx + qy * qy)
                if (q < 1.15f) {
                    val k = smooth(0.11f, 0.18f, rest[v3 + 2]) * (1f - smooth(0.65f, 1.15f, q)) * min(0.55f, extraBlush * 1.1f)
                    r += (0.98f - r) * k; g += (0.19f - g) * k; bl += (0.24f - bl) * k
                }
            }

            // Studio light
            val key = nx * 0.4465f + ny * 0.7661f + nz * 0.4624f
            val fill = max(0f, (nx * -0.7714f + ny * 0.1908f + nz * 0.6071f + 0.36f) / 1.36f)
            val cool = max(0f, nx * -0.5997f + ny * 0.5563f + nz * -0.5753f)
            val warm = max(0f, nx * 0.6448f + ny * 0.6129f + nz * -0.4563f)
            val hf = 0.76f + 0.48f * smooth(0.02f, 0.92f, y)
            val up = 0.5f + 0.5f * ny
            var vx = eye[0] - x; var vy = eye[1] - y; var vz = eye[2] - z
            val vl = 1f / sqrt(vx * vx + vy * vy + vz * vz)
            vx *= vl; vy *= vl; vz *= vl
            val ndv = (nx * vx + ny * vy + nz * vz).coerceIn(0f, 1f)
            val graze = (1f - ndv) * (1f - ndv)

            val furLen = fur[v4]
            val smile = smooth(0.48f, 0.88f, ca) * (1f - hide)
            val hidden = furLen * (1f - 0.88f * smile) * (1f - smooth(0.15f, 0.65f, cavity))
            val wrap = 0.20f + 0.10f * smooth(0.02f, 0.20f, hidden)
            val kd = max(0f, (key + wrap) / (1f + wrap)) * hf
            val bed = 1f - 0.38f * smooth(0.015f, 0.22f, hidden)
            val bare = 1f - smooth(0.02f, 0.18f, furLen)
            val sheen = graze * bare * 0.20f * ao
            val o = v * BODY_STRIDE
            body.putFloat(o, x); body.putFloat(o + 4, y); body.putFloat(o + 8, z)
            body.putInt(o + 12, pack(
                (shade(r, 0.175f, 0.118f * hf, up, ao, 0.98f * kd + 0.125f * fill + 0.26f * cool + 0.25f * warm) * bed + (r * 0.45f + 0.16f) * sheen) * tint[0],
                (shade(g, 0.118f, 0.145f * hf, up, ao, 0.935f * kd + 0.152f * fill + 0.285f * cool + 0.215f * warm) * bed + (g * 0.45f + 0.16f) * sheen) * tint[1],
                (shade(bl, 0.072f, 0.182f * hf, up, ao, 0.895f * kd + 0.185f * fill + 0.305f * cool + 0.165f * warm) * bed + (bl * 0.45f + 0.16f) * sheen) * tint[2],
                bare * (1f - smooth(0.32f, 0.85f, cavity)) * (0.42f - 0.36f * smooth(0.20f, 0.88f, fur[v4 + 3])) * ao * 2f
            ))
            body.putInt(o + 16, (byte(nx)) or (byte(ny) shl 8) or (byte(nz) shl 16))
            if (v >= furry) continue

            // Fur: comb direction follows the skin; every strand height is a quadratic in h.
            val f0 = flow[v3]; val f1 = flow[v3 + 1]; val f2 = flow[v3 + 2]
            var fx = m0 * f0 + m4 * f1 + m8 * f2; var fy = m1 * f0 + m5 * f1 + m9 * f2; var fz = m2 * f0 + m6 * f1 + m10 * f2
            val fl = 1f / sqrt(fx * fx + fy * fy + fz * fz + 1e-12f)
            fx *= fl; fy *= fl; fz *= fl
            val len = furLen * 0.060f * length * (1f - smooth(0.12f, 0.58f, cavity)) * (1f - 0.88f * smile)
            val lift = fur[v4 + 2] * 1.16f
            val phase = (x * windX + y * 0.1f + z * windZ) * 5.2f + y * 2.4f
            val gust = (0.52f + 0.31f * sin(time * 2.25f - phase) + 0.17f * sin(time * 4.7f - phase * 1.6f)) * wind
            var ex = windX * gust + inertia[0] + bx * 0.030f
            var ey = 0.1f * gust + inertia[1] + by * 0.030f
            var ez = windZ * gust + inertia[2] + bz * 0.030f
            val into = min(0f, nx * ex + ny * ey + nz * ez)
            val reach = min(1f, len * 36f)
            ex = (ex - nx * into) * reach; ey = (ey - ny * into) * reach; ez = (ez - nz * into) * reach
            val n1 = 1.33f * lift * len; val n2 = -0.76f * lift * len; val c1 = 0.53f * len; val c2 = 0.35f * len
            val p = v * FUR_STRIDE
            hair.putFloat(p, x); hair.putFloat(p + 4, y); hair.putFloat(p + 8, z)
            hair.putFloat(p + 12, nx * n1 + fx * c1); hair.putFloat(p + 16, ny * n1 + fy * c1); hair.putFloat(p + 20, nz * n1 + fz * c1)
            hair.putFloat(p + 24, nx * n2 + fx * c2 + ex); hair.putFloat(p + 28, ny * n2 + fy * c2 + ey); hair.putFloat(p + 32, nz * n2 + fz * c2 + ez)

            val kf = max(0f, (key + 0.26f) / 1.26f) * hf
            val dr = 0.98f * kf + 0.125f * fill + 0.26f * cool + 0.25f * warm
            val dg = 0.935f * kf + 0.152f * fill + 0.285f * cool + 0.215f * warm
            val db = 0.895f * kf + 0.185f * fill + 0.305f * cool + 0.165f * warm
            val aoRoot = ao * 0.74f; val aoTip = ao + (1f - ao) * 0.42f
            val alpha = smooth(0.0004f, 0.0016f, len)
            // Kajiya-Kay style satin along the tip tangent, plus the backlit plush halo.
            var tx = fx * 1.23f - nx * 0.19f * lift; var ty = fy * 1.23f - ny * 0.19f * lift; var tz = fz * 1.23f - nz * 0.19f * lift
            val tl = 1f / sqrt(tx * tx + ty * ty + tz * tz); tx *= tl; ty *= tl; tz *= tl
            var hx = vx + 0.4465f; var hy = vy + 0.7661f; var hz = vz + 0.4624f
            val hl = 1f / sqrt(hx * hx + hy * hy + hz * hz); hx *= hl; hy *= hl; hz *= hl
            val th = tx * hx + ty * hy + tz * hz
            val s2 = 1f - th * th
            val satin = s2 * s2 * s2 * s2 * s2 * s2 * smooth(-0.25f, 0.45f, key) * (ao + (1f - ao) * 0.45f)
            val hc = 0.30f * smooth(-0.2f, 0.75f, cool) + graze * 0.35f * cool
            val hw = 0.30f * smooth(-0.2f, 0.75f, warm) + graze * 0.35f * warm
            val hk = max(0f, key) * graze
            val haloAo = ao + (1f - ao) * 0.55f
            hair.putInt(p + 36, pack(
                shade(r, 0.175f, 0.118f * hf, up, aoRoot, dr) * 0.50f * tint[0],
                shade(g, 0.118f, 0.145f * hf, up, aoRoot, dg) * 0.50f * tint[1],
                shade(bl, 0.072f, 0.182f * hf, up, aoRoot, db) * 0.50f * tint[2], alpha
            ))
            hair.putInt(p + 40, pack(
                (shade(r, 0.175f, 0.118f * hf, up, aoTip, dr) * 1.30f + satin * (0.040f + r * 0.15f) + (r * 0.64f + 0.36f) * (0.32f * hc + 0.34f * hw + 0.24f * hk) * haloAo) * tint[0],
                (shade(g, 0.118f, 0.145f * hf, up, aoTip, dg) * 1.30f + satin * (0.040f + g * 0.15f) + (g * 0.64f + 0.36f) * (0.36f * hc + 0.30f * hw + 0.22f * hk) * haloAo) * tint[1],
                (shade(bl, 0.072f, 0.182f * hf, up, aoTip, db) * 1.30f + satin * (0.040f + bl * 0.15f) + (bl * 0.64f + 0.36f) * (0.39f * hc + 0.22f * hw + 0.19f * hk) * haloAo) * tint[2], 1f
            ))
        }
    }

    /** One channel of diffuse: warm floor and sky ambient under coloured multi-bounce occlusion, plus direct light. */
    private fun shade(albedo: Float, ground: Float, sky: Float, up: Float, ao: Float, direct: Float): Float {
        val a = 2.0404f * albedo - 0.3324f
        val b = -4.7951f * albedo + 0.6417f
        val c = 2.7552f * albedo + 0.6903f
        val mb = max(ao, ((ao * a + b) * ao + c) * ao)
        return albedo * ((ground + (sky - ground) * up) * mb + direct * (mb + (1f - mb) * 0.18f))
    }

    private fun byte(x: Float) = (x * 127f).toInt() and 255

    private fun pack(r: Float, g: Float, b: Float, a: Float) =
        encode(r) or (encode(g) shl 8) or (encode(b) shl 16) or ((a.coerceIn(0f, 1f) * 255f).toInt() shl 24)

    private fun encode(x: Float) = GAMMA[(x.coerceIn(0f, 1f) * 4095f).toInt()].toInt() and 255

    fun release() {
        workers.shutdown()
    }

    companion object {
        const val BODY_STRIDE = 20
        const val FUR_STRIDE = 44
        private val GAMMA = ByteArray(4096) { ((it / 4095f).pow(1f / 2.2f) * 255f + 0.5f).toInt().toByte() }
    }
}
