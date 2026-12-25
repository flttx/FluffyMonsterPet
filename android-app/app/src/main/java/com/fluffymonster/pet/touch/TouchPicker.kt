package com.fluffymonster.pet.touch

import com.fluffymonster.pet.engine.Coat
import kotlin.math.abs
import kotlin.math.sqrt

enum class BodyPart(val zh: String) {
    CROWN("头顶"), FOREHEAD("额头"), EYES("眼睛"), NOSE("鼻子"), CHEEK("脸蛋"), CHIN("下巴"),
    EAR("耳朵"), HORN("小角"), BELLY("肚皮"), BODY("身子"), ARM("胳膊"), PAW("爪爪"), FOOT("脚丫");

    val isHead get() = this <= HORN
}

/** A finger landing on the live, skinned pet. [side] is -1 for screen-left, +1 for screen-right. */
class TouchHit(
    val part: BodyPart,
    val x: Float, val y: Float, val z: Float,
    val nx: Float, val ny: Float, val nz: Float,
    val side: Int
)

/** Ray casts against the surface the coat solver posed for the current frame. */
class TouchPicker(private val coat: Coat) {
    private val indices = coat.hitIndices
    private val posed = coat.world
    private val rest = coat.rest

    fun pick(origin: FloatArray, dir: FloatArray): TouchHit? {
        var best = Float.MAX_VALUE
        var tri = -1; var bu = 0f; var bv = 0f
        var i = 0
        while (i < indices.size) {
            val a = (indices[i].toInt() and 0xffff) * 3
            val b = (indices[i + 1].toInt() and 0xffff) * 3
            val c = (indices[i + 2].toInt() and 0xffff) * 3
            val e1x = posed[b] - posed[a]; val e1y = posed[b + 1] - posed[a + 1]; val e1z = posed[b + 2] - posed[a + 2]
            val e2x = posed[c] - posed[a]; val e2y = posed[c + 1] - posed[a + 1]; val e2z = posed[c + 2] - posed[a + 2]
            val px = dir[1] * e2z - dir[2] * e2y; val py = dir[2] * e2x - dir[0] * e2z; val pz = dir[0] * e2y - dir[1] * e2x
            val det = e1x * px + e1y * py + e1z * pz
            if (det > 1e-9f) {
                val tx = origin[0] - posed[a]; val ty = origin[1] - posed[a + 1]; val tz = origin[2] - posed[a + 2]
                val u = (tx * px + ty * py + tz * pz) / det
                if (u in 0f..1f) {
                    val qx = ty * e1z - tz * e1y; val qy = tz * e1x - tx * e1z; val qz = tx * e1y - ty * e1x
                    val v = (dir[0] * qx + dir[1] * qy + dir[2] * qz) / det
                    if (v >= 0f && u + v <= 1f) {
                        val t = (e2x * qx + e2y * qy + e2z * qz) / det
                        if (t > 0f && t < best) { best = t; tri = i; bu = u; bv = v }
                    }
                }
            }
            i += 3
        }
        if (tri < 0) return null
        val a = indices[tri].toInt() and 0xffff
        val b = indices[tri + 1].toInt() and 0xffff
        val c = indices[tri + 2].toInt() and 0xffff
        val bw = 1f - bu - bv
        fun mix(src: FloatArray, axis: Int) = src[a * 3 + axis] * bw + src[b * 3 + axis] * bu + src[c * 3 + axis] * bv
        val nearest = if (bw >= bu && bw >= bv) a else if (bu >= bv) b else c
        val joint = coat.jointNames[coat.jointIds[nearest * 4].toInt() and 255]
        val e1 = FloatArray(3) { posed[b * 3 + it] - posed[a * 3 + it] }
        val e2 = FloatArray(3) { posed[c * 3 + it] - posed[a * 3 + it] }
        val nx = e1[1] * e2[2] - e1[2] * e2[1]; val ny = e1[2] * e2[0] - e1[0] * e2[2]; val nz = e1[0] * e2[1] - e1[1] * e2[0]
        val len = 1f / sqrt(nx * nx + ny * ny + nz * nz).coerceAtLeast(1e-9f)
        val rx = mix(rest, 0)
        return TouchHit(
            classify(joint, rx, mix(rest, 1), mix(rest, 2)),
            origin[0] + dir[0] * best, origin[1] + dir[1] * best, origin[2] + dir[2] * best,
            nx * len, ny * len, nz * len, if (rx < 0f) -1 else 1
        )
    }

    companion object {
        /** Maps a rest-pose position to the part the user believes they touched. */
        fun classify(joint: String, x: Float, y: Float, z: Float): BodyPart {
            val ax = abs(x)
            return when {
                joint.startsWith("Ear") -> BodyPart.EAR
                joint.startsWith("Paw") || joint.startsWith("Arm") && joint.contains("_2") -> BodyPart.PAW
                joint.startsWith("Arm") || joint.startsWith("Clavicle") -> BodyPart.ARM
                joint.startsWith("Foot") || joint.startsWith("Shin") -> BodyPart.FOOT
                y < 0.475f -> when {
                    y < 0.10f -> BodyPart.FOOT
                    z > 0.07f && ax < 0.17f -> BodyPart.BELLY
                    else -> BodyPart.BODY
                }
                y > 0.76f && ax > 0.085f -> BodyPart.HORN
                z < 0.05f || y > 0.725f -> BodyPart.CROWN
                y > 0.69f -> BodyPart.FOREHEAD
                ax < 0.040f && y in 0.582f..0.645f -> BodyPart.NOSE
                y > 0.612f && ax in 0.034f..0.135f -> BodyPart.EYES
                y > 0.525f && ax > 0.070f -> BodyPart.CHEEK
                y > 0.612f -> BodyPart.FOREHEAD
                else -> BodyPart.CHIN
            }
        }
    }
}
