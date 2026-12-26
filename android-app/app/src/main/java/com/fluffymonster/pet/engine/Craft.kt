package com.fluffymonster.pet.engine

import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin
import kotlin.math.sqrt

/** Small handmade meshes. A vertex is position 3, uv 2, tangent frame 4; uv.x picks the paint in clock.mat. */
class Craft(private val ox: Float = 0f, private val oy: Float = 0f, private val oz: Float = 0f) {
    private val v = ArrayList<Float>()
    private val idx = ArrayList<Short>()
    val vertices get() = v.toFloatArray()
    val indices get() = idx.toShortArray()
    val count get() = v.size / FLOATS

    private fun vertex(x: Float, y: Float, z: Float, nx: Float, ny: Float, nz: Float, s: Float, t: Float) {
        // Quaternion taking +Z to the normal.
        val w = (1f + nz).coerceAtLeast(1e-4f)
        val l = 1f / sqrt(nx * nx + ny * ny + w * w)
        for (f in floatArrayOf(ox + x, oy + y, oz + z, s, t, -ny * l, nx * l, 0f, w * l)) v += f
    }

    /** [at] returns position 3, normal 3, uv 2. */
    fun grid(nu: Int, nv: Int, at: (Float, Float) -> FloatArray) {
        val first = count
        for (j in 0..nv) for (i in 0..nu) at(i.toFloat() / nu, j.toFloat() / nv).let { vertex(it[0], it[1], it[2], it[3], it[4], it[5], it[6], it[7]) }
        for (j in 0 until nv) for (i in 0 until nu) {
            val a = first + j * (nu + 1) + i
            val b = a + nu + 1
            for (q in intArrayOf(a, a + 1, b, a + 1, b + 1, b)) idx += q.toShort()
        }
    }

    fun disc(x: Float, y: Float, z: Float, size: Float, paint: Float) = grid(40, 1) { u, w ->
        val c = cos(u * TURN) * (1f - w); val s = sin(u * TURN) * (1f - w)
        floatArrayOf(x + c * size, y + s * size, z, 0f, 0f, 1f, paint + c, s)
    }

    fun dome(x: Float, y: Float, z: Float, size: Float, deep: Float, paint: Float) = grid(20, 5) { u, w ->
        val a = w * TURN / 4f
        val c = cos(u * TURN); val s = sin(u * TURN)
        floatArrayOf(x + c * cos(a) * size, y + s * cos(a) * size, z + sin(a) * deep, c * cos(a), s * cos(a), sin(a), paint, 0f)
    }

    /** Counter-clockwise seen from the front. */
    fun triangle(a: FloatArray, b: FloatArray, c: FloatArray, paint: Float) {
        val ux = b[0] - a[0]; val uy = b[1] - a[1]; val uz = b[2] - a[2]
        val wx = c[0] - a[0]; val wy = c[1] - a[1]; val wz = c[2] - a[2]
        val nx = uy * wz - uz * wy; val ny = uz * wx - ux * wz; val nz = ux * wy - uy * wx
        val l = 1f / sqrt(nx * nx + ny * ny + nz * nz)
        for (p in arrayOf(a, b, c)) {
            idx += count.toShort()
            vertex(p[0], p[1], p[2], nx * l, ny * l, nz * l, paint, 0f)
        }
    }

    fun paper(a: FloatArray, b: FloatArray, c: FloatArray, paint: Float) {
        triangle(a, b, c, paint)
        triangle(a, c, b, paint)
    }

    /** Upright rectangle; uv runs 0..1 from the top left when [paint] is null. */
    fun panel(x: Float, y: Float, z: Float, w: Float, h: Float, paint: Float? = null) = grid(1, 1) { u, t ->
        floatArrayOf(x + (u - 0.5f) * w, y + (t - 0.5f) * h, z, 0f, 0f, 1f, paint ?: u, if (paint == null) 1f - t else 0f)
    }

    fun star(x: Float, y: Float, z: Float, r: Float, paint: Float) {
        fun tip(i: Int) = (TURN * i / 10f + TURN / 4f).let { a -> (if (i % 2 == 0) r else r * 0.52f).let { floatArrayOf(x + cos(a) * it, y + sin(a) * it, z) } }
        val top = floatArrayOf(x, y, z + r * 0.4f)
        for (i in 0 until 10) triangle(top, tip(i), tip(i + 1), paint)
    }

    companion object {
        const val FLOATS = 9
        private const val TURN = 2f * PI.toFloat()
        const val WOOD = 2f
        const val LAGOON = 3f
        const val ROSE = 4f
        const val MUSTARD = 5f
        const val CREAM = 6f
        const val GLOW = 7f
        const val SHADOW = 12f

        fun clock(at: FloatArray, r: Float) = Craft(at[0], at[1], at[2]).apply {
            disc(0.012f, -0.022f, -0.004f, r * 1.42f, SHADOW)
            for (side in intArrayOf(-1, 1)) {
                dome(side * r * 0.80f, r * 0.84f, 0f, r * 0.40f, 0.016f, LAGOON)
                dome(side * r * 0.82f, r * 0.86f, 0.010f, r * 0.25f, 0.010f, ROSE)
            }
            disc(0f, 0f, 0.012f, r, 0f)
            grid(40, 10) { u, w ->
                val a = w * TURN
                val c = cos(u * TURN); val s = sin(u * TURN)
                val rim = r + r * 0.11f * cos(a)
                floatArrayOf(c * rim, s * rim, 0.012f + r * 0.13f * sin(a), c * cos(a), s * cos(a), sin(a), WOOD, 0f)
            }
        }

        /** Flags between the bulbs of the string lights and three stars in the window. */
        fun bunting() = Craft().apply {
            fun cord(i: Int) = floatArrayOf(-1.08f + i * 0.135f, 1.62f - 0.11f * sin(PI.toFloat() * (i % 8) / 8f), -1.286f)
            val paints = floatArrayOf(LAGOON, MUSTARD, ROSE, CREAM)
            for (i in 0 until 16) {
                val a = cord(i); val b = cord(i + 1)
                val l = FloatArray(3) { a[it] + (b[it] - a[it]) * 0.18f }
                val r = FloatArray(3) { a[it] + (b[it] - a[it]) * 0.82f }
                triangle(l, floatArrayOf((l[0] + r[0]) / 2f, (l[1] + r[1]) / 2f - 0.085f, l[2] + 0.012f), r, paints[i % 4])
            }
            for ((x, y, r) in listOf(Triple(0.24f, 1.20f, 0.036f), Triple(0.43f, 1.27f, 0.030f), Triple(0.50f, 1.08f, 0.042f))) {
                val top = 1.14f + sqrt(0.31f * 0.31f - (x - 0.36f) * (x - 0.36f))
                panel(x, (top + y) / 2f, -1.284f, 0.004f, top - y, WOOD)
                star(x, y, -1.28f, r, GLOW)
            }
        }

        fun frame(at: FloatArray, w: Float, h: Float) = Craft(at[0], at[1], at[2]).apply {
            val e = 0.018f
            for (s in intArrayOf(-1, 1)) {
                panel(s * (w + e) / 2f, 0f, 0.010f, e, h + 2f * e, WOOD)
                panel(0f, s * (h + e) / 2f, 0.010f, w, e, WOOD)
            }
            dome(0f, h / 2f + e * 1.4f, 0.010f, 0.016f, 0.012f, ROSE)
        }

        /** Nose towards +z, two units long. */
        fun plane() = Craft().apply {
            val nose = floatArrayOf(0f, 0f, 1f)
            val keel = floatArrayOf(0f, -0.30f, -1f)
            for (s in intArrayOf(-1, 1)) {
                val fold = floatArrayOf(s * 0.07f, 0.06f, -1f)
                paper(nose, fold, floatArrayOf(s * 0.72f, 0.20f, -1f), CREAM)
                paper(nose, fold, keel, CREAM)
            }
        }
    }
}
