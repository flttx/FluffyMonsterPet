package com.fluffymonster.pet.engine

import android.opengl.Matrix
import com.google.android.filament.TransformManager
import org.json.JSONArray
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import kotlin.math.abs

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
    val jointIds: ByteArray
    private val morphs: List<Morph>

    /** Live world-space surface, also used for picking. */
    val world: FloatArray
    private val mp: FloatBuffer
    private val mn: FloatBuffer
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

    private val frameBytes: ByteBuffer
    private val frame: FloatBuffer
    private val worldView: FloatBuffer
    private val native: Long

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
        fun direct(bytes: Int) = d.slice().order(ByteOrder.nativeOrder()).also { d.position(d.position() + bytes) }
        val restAt = d.position()
        rest = f(count * 3)
        d.position(restAt)
        val position = direct(count * 12); val normal = direct(count * 12); val flow = direct(count * 12); val dye = direct(count * 12)
        val fur = direct(count * 16); val clean = direct(count * 16); val emote = direct(count * 16)
        val jointsAt = d.position()
        jointIds = ByteArray(count * 4).also { d.get(it) }
        val weightsAt = d.position()
        d.position(jointsAt)
        val ids = direct(count * 4)
        d.position(weightsAt)
        val weights = direct(count * 4)
        morphs = List(nm) {
            val n = d.int
            val idx = IntArray(n) { d.int }
            Morph(idx, f(n * 3), f(n * 3))
        }
        fun s(n: Int) = ShortArray(n) { d.short }
        bodyIndices = s(nb); shellIndices = s(ns); hitIndices = s(nh)
        world = rest.copyOf()
        palette = FloatArray(nj * 16)
        lastWeights = FloatArray(nm)
        fun buf(n: Int) = ByteBuffer.allocateDirect(n).order(ByteOrder.nativeOrder())
        bodyRing = List(ring) { buf(count * BODY_STRIDE) }
        furRing = List(ring) { buf(furry * FUR_STRIDE) }
        val posed = buf(count * 12).apply { put(position.duplicate().apply { limit(count * 12) }); clear() }
        val turned = buf(count * 12).apply { put(normal.duplicate().apply { limit(count * 12) }); clear() }
        mp = posed.asFloatBuffer(); mn = turned.asFloatBuffer()
        val surface = buf(count * 12)
        worldView = surface.asFloatBuffer()
        frameBytes = buf((nj * 16 + 67) * 4)
        frame = frameBytes.asFloatBuffer()
        native = create(count, furry, arrayOf(posed, turned, position, flow, dye, fur, clean, emote, ids, weights, surface))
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
                    mp.put(v + a, mp.get(v + a) + k.dp[i * 3 + a] * delta)
                    mn.put(v + a, mn.get(v + a) + k.dn[i * 3 + a] * delta)
                }
            }
        }
        frame.clear()
        frame.put(palette).put(touch.pos).put(touch.dir).put(mouth).put(tint).put(eye).put(inertia)
        frame.put(blush).put(time).put(windX).put(windZ).put(wind).put(length)
        solve(native, frameBytes, joints.size, bodyRing[slot], furRing[slot])
        worldView.position(0)
        worldView.get(world)
    }

    /** Carries a rest-pose point along with one joint. */
    fun follow(joint: String, x: Float, y: Float, z: Float, out: FloatArray) {
        val m = jointNames.indexOf(joint) * 16
        for (r in 0..2) out[r] = palette[m + r] * x + palette[m + 4 + r] * y + palette[m + 8 + r] * z + palette[m + 12 + r]
    }

    fun release() = destroy(native)

    private external fun create(count: Int, furry: Int, buffers: Array<ByteBuffer>): Long
    private external fun solve(handle: Long, frame: ByteBuffer, joints: Int, body: ByteBuffer, hair: ByteBuffer)
    private external fun destroy(handle: Long)

    companion object {
        init {
            System.loadLibrary("petcoat")
        }

        const val BODY_STRIDE = 20
        const val FUR_STRIDE = 44
    }
}
