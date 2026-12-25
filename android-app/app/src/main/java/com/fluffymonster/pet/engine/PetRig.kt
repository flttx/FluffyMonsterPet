package com.fluffymonster.pet.engine

import android.opengl.Matrix
import com.google.android.filament.TransformManager
import com.google.android.filament.gltfio.FilamentAsset
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.acos
import kotlin.math.atan2
import kotlin.math.exp
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.sin
import kotlin.math.sqrt
import kotlin.random.Random

enum class Clip(val id: String, val looping: Boolean = false) {
    INTRO("01_intro_peek_walk_greet"),
    IDLE_HAPPY("02_idle_happy", true),
    IDLE_CALM("03_idle_lonely_calm", true),
    IDLE_LONELY("04_idle_lonely", true),
    IDLE_SAD("05_idle_sad", true),
    PET("06_react_pet_happy"),
    TICKLE("07_react_tickle_laugh"),
    SURPRISE("08_react_poke_surprise"),
    CHOMP("09_react_feed_chomp"),
    COMFORT("10_react_comfort_heal"),
    WAVE("11_react_wave")
}

/** Damped spring; the workhorse behind every secondary motion. */
class Spring(private val stiffness: Float, private val damping: Float) {
    var value = 0f
    var velocity = 0f
    fun step(target: Float, dt: Float): Float {
        var left = dt
        while (left > 0f) {
            val h = minOf(left, 0.008f)
            velocity += ((target - value) * stiffness - velocity * damping) * h
            value += velocity * h
            left -= h
        }
        return value
    }
}

/**
 * Layers, bottom to top: authored clip cross-fade, breathing, look-at and nuzzle, ear/tail/body springs, face.
 * Every procedural layer runs on top of whatever clip is playing, so touch always answers on the next frame.
 */
class PetRig(asset: FilamentAsset, private val tm: TransformManager, private val face: FaceTracks) {
    private val animator = asset.instance.animator
    private val index = HashMap<Clip, Int>()
    private val duration = HashMap<Clip, Float>()

    /** Filament reorders transform instances whenever hierarchies change, so only entities are safe to keep. */
    private inner class Bone(val entity: Int, val parentEntity: Int) {
        val inst get() = tm.getInstance(entity)
        val parent get() = tm.getInstance(parentEntity)
    }

    private val bones = HashMap<String, Bone>()
    private val asset = asset

    var clip = Clip.INTRO
        private set
    private var time = 0f
    private var fading: Clip? = null
    private var fadeTime = 0f
    private var fade = 1f
    private var fadeLength = 0.3f
    var idle = Clip.IDLE_HAPPY
    var clipTime = 0f
        private set

    // Intent, written by the director every frame.
    var lookX = 0f
    var lookY = 0.62f
    var lookZ = 2.8f
    var lookWeight = 1f
    var nuzzleRoll = 0f
    var nuzzlePitch = 0f
    var nuzzleYaw = 0f
    var lidTarget = 0f
    var smile = 0f
    var brow = 0f
    var puff = 0f
    var mouthOpen = 0f
    var sadFace = 0f
    var wag = 0.3f
    var breathRate = 1f
    var tremble = 0f
    val earPull = floatArrayOf(0f, 0f)
    val pawLift = floatArrayOf(0f, 0f)
    var bodyLeanX = 0f
    /** Arms wrap around something held to the belly. */
    var embrace = 0f
    private val wrap = Spring(70f, 13f)
    var drowsy = 0f

    // Where the whole pet stands. Degrees; yaw turns toward +x.
    val place = FloatArray(3)
    var facing = 0f
    var recline = 0f
    var stride = 0f
    var steps = 0f

    // Results for the renderer.
    val morphs = FloatArray(face.targets.size)
    val lidClosed = floatArrayOf(0f, 0f)
    var openLaugh = 0f
        private set
    var openOoh = 0f
        private set
    var sadMouth = 0f
        private set
    var hideSmile = 0f
        private set
    var mouthScale = 0f
        private set
    var oohScale = 0f
        private set
    var sadScale = 0f
        private set
    var tearScale = 0f
        private set
    val inertia = FloatArray(3)
    val head = FloatArray(3)
    val mouth = FloatArray(3)
    val footL = FloatArray(3)
    val footR = FloatArray(3)
    val pelvis = FloatArray(3)

    private val yaw = Spring(90f, 15f)
    private val pitch = Spring(90f, 15f)
    private val roll = Spring(60f, 11f)
    private val lean = Spring(50f, 9f)
    private val squash = Spring(240f, 13f)
    private val ears = Array(2) { Spring(130f, 9f) }
    private val earFlap = Array(2) { Spring(170f, 8f) }
    private val paws = Array(2) { Spring(80f, 13f) }
    private val lid = Spring(320f, 32f)
    private val jaw = Spring(260f, 24f)
    private val fur = Array(3) { Spring(68f, 9.5f) }
    private val faceSmooth = FloatArray(4)
    private var eyeYaw = 0f
    private var eyePitch = 0f
    private var saccadeYaw = 0f
    private var saccadePitch = 0f
    private var nextSaccade = 1f
    private var nextBlink = 2f
    private var blink = -1f
    private var t = 0f
    private var tremor = 0f
    private val lastHead = FloatArray(3)
    private var hasLast = false

    private val local = FloatArray(16)
    private val parentWorld = FloatArray(16)
    private val world = FloatArray(16)
    private val rot = FloatArray(16)
    private val inv = FloatArray(16)
    private val a = FloatArray(16)
    private val b = FloatArray(16)

    init {
        for (i in 0 until animator.animationCount) {
            val name = animator.getAnimationName(i)
            Clip.entries.firstOrNull { it.id == name }?.let {
                index[it] = i
                duration[it] = animator.getAnimationDuration(i)
            }
        }
    }

    private fun bone(name: String): Bone? = bones.getOrPut(name) {
        val entity = asset.getFirstEntityByName(name)
        val inst = tm.getInstance(entity)
        Bone(entity, if (inst != 0) tm.getParent(inst) else 0)
    }.takeIf { it.inst != 0 }

    val introPlaying get() = clip == Clip.INTRO
    val busy get() = !clip.looping

    fun play(next: Clip, blend: Float = 0.22f, restart: Boolean = false) {
        if (clip == next && !restart && (next.looping || time < duration.getValue(next) * 0.55f)) return
        fading = clip
        fadeTime = time
        clip = next
        time = 0f
        fade = 0f
        fadeLength = blend
    }

    /** Volume-preserving squash; positive flattens. */
    fun bounce(amount: Float) {
        squash.velocity += amount * 16f
    }

    fun flickEar(side: Int, amount: Float) {
        earFlap[if (side < 0) 1 else 0].velocity += amount * 14f
    }

    fun requestBlink() {
        if (blink < 0f) blink = 0f
    }

    fun update(dt: Float) {
        t += dt
        advance(dt)
        updateLook(dt)
        updateBody(dt)
        updateFace(dt)
        animator.updateBoneMatrices()
        readBack(dt)
    }

    private fun advance(dt: Float) {
        time += dt
        val len = duration.getValue(clip)
        if (clip.looping) {
            time %= len
            if (clip != idle) play(idle, 0.7f)
        } else if (time > len - 0.32f) {
            play(idle, 0.42f)
        }
        clipTime = time
        animator.applyAnimation(index.getValue(clip), time.coerceAtMost(duration.getValue(clip)))
        fading?.let { old ->
            fade += dt / fadeLength
            val d = duration.getValue(old)
            fadeTime = if (old.looping) (fadeTime + dt) % d else (fadeTime + dt).coerceAtMost(d)
            if (fade >= 1f) fading = null
            else animator.applyCrossFade(index.getValue(old), fadeTime, 1f - ease(fade))
        }
    }

    private fun ease(u: Float) = u * u * (3f - 2f * u)

    private fun updateLook(dt: Float) {
        val dx = lookX - head[0]
        val dy = lookY - head[1] - 0.10f
        val dz = (lookZ - head[2]).coerceAtLeast(0.25f)
        val w = lookWeight * (1f - drowsy) * if (introPlaying) 0f else 1f
        val wantYaw = Math.toDegrees(atan2(dx, dz).toDouble()).toFloat().coerceIn(-34f, 34f) * w
        val wantPitch = Math.toDegrees(atan2(-dy, hypot(dx, dz)).toDouble()).toFloat().coerceIn(-22f, 24f) * w

        nextSaccade -= dt
        if (nextSaccade < 0f) {
            nextSaccade = 0.7f + Random.nextFloat() * 2.2f
            saccadeYaw = (Random.nextFloat() - 0.5f) * 5f
            saccadePitch = (Random.nextFloat() - 0.5f) * 3f
        }
        // Eyes lead, the head follows and the eyes counter-rotate as it arrives.
        val k = 1f - exp(-22f * dt)
        eyeYaw += ((wantYaw - yaw.value + saccadeYaw).coerceIn(-15f, 15f) - eyeYaw) * k
        eyePitch += ((wantPitch - pitch.value + saccadePitch).coerceIn(-10f, 10f) - eyePitch) * k

        val y = yaw.step(wantYaw * 0.72f + nuzzleYaw, dt)
        val p = pitch.step(wantPitch * 0.66f + nuzzlePitch + drowsy * 13f, dt)
        val r = roll.step(nuzzleRoll - wantYaw * 0.12f + drowsy * 7f, dt)
        turn("Neck", p * 0.35f, y * 0.35f, r * 0.35f)
        turn("Head", p * 0.65f, y * 0.65f, r * 0.65f)
        turn("Eye_L", eyePitch, eyeYaw, 0f)
        turn("Eye_R", eyePitch, eyeYaw, 0f)
    }

    private fun standAt() {
        val waddle = sin(steps) * stride
        Matrix.setIdentityM(local, 0)
        Matrix.translateM(local, 0, place[0], place[1] + abs(cos(steps)) * 0.018f * stride, place[2])
        Matrix.rotateM(local, 0, facing, 0f, 1f, 0f)
        Matrix.rotateM(local, 0, -10f * recline, 1f, 0f, 0f)
        Matrix.rotateM(local, 0, waddle * 5f - 9f * recline, 0f, 0f, 1f)
        tm.setTransform(tm.getInstance(asset.root), local)
        turn("Leg_L", 24f * waddle, 0f, 0f)
        turn("Leg_R", -24f * waddle, 0f, 0f)
        turn("Arm_L_1", -14f * waddle, 0f, 0f)
        turn("Arm_R_1", 14f * waddle, 0f, 0f)
    }

    private fun updateBody(dt: Float) {
        standAt()
        tremor += dt * 25f * 2f * PI.toFloat()
        val shiver = sin(tremor) * tremble
        val breath = sin(t * 2f * PI.toFloat() * 0.30f * breathRate) * (0.5f + 0.5f * drowsy + 0.5f)
        stretch("Chest", 1f + breath * 0.010f, 1f + breath * 0.007f, 1f + breath * 0.016f)
        turn("Spine", 0f, 0f, lean.step(bodyLeanX, dt) + shiver * 0.35f)

        val s = squash.step(0f, dt).coerceIn(-0.22f, 0.22f)
        stretch("Root", 1f + s * 0.5f, 1f - s, 1f + s * 0.5f)

        for (i in 0..1) {
            val side = if (i == 0) "L" else "R"
            val sign = if (i == 0) 1f else -1f
            val pull = ears[i].step(earPull[i] - drowsy * 16f, dt)
            val flap = earFlap[i].step(0f, dt).coerceIn(-26f, 26f)
            turn("Ear_${side}_1", 0f, flap * 0.4f * sign, (pull + shiver) * sign)
            turn("Ear_${side}_2", 0f, flap * 0.6f * sign, pull * 0.5f * sign + fur[1].value * 320f * sign)
            turn("Ear_${side}_3", 0f, flap * sign, pull * 0.4f * sign - fur[0].value * 420f)
            val lift = paws[i].step(pawLift[i], dt)
            if (abs(lift) > 0.01f) {
                turn("Arm_${side}_1", -34f * lift, 0f, 30f * lift * sign)
                turn("Arm_${side}_2", -20f * lift, 0f, 12f * lift * sign)
            }
        }
        val hold = wrap.step(embrace, dt)
        if (abs(hold) > 0.01f) for (sign in intArrayOf(1, -1)) {
            val side = if (sign > 0) "L" else "R"
            turn("Arm_${side}_1", -52f * hold, -30f * hold * sign, 0f)
            turn("Arm_${side}_2", -18f * hold, -34f * hold * sign, 0f)
        }
        val w = sin(t * (5f + 9f * wag)) * (6f + 22f * wag)
        turn("Tail", 0f, w * 0.6f, 0f)
        turn("Tail_2", 0f, w * 0.8f, 0f)
        turn("Tail_3", 0f, w, 0f)
    }

    private fun updateFace(dt: Float) {
        morphs.fill(0f)
        val k = fading?.let { ease(fade) } ?: 1f
        face.accumulate(clip.id, time, k, morphs)
        fading?.let { face.accumulate(it.id, fadeTime, 1f - k, morphs) }

        val s = 1f - exp(-9f * dt)
        faceSmooth[0] += (smile - faceSmooth[0]) * s
        faceSmooth[1] += (brow - faceSmooth[1]) * s
        faceSmooth[2] += (puff - faceSmooth[2]) * s
        faceSmooth[3] += (sadFace - faceSmooth[3]) * s
        val jawOpen = jaw.step(mouthOpen, dt).coerceIn(0f, 1f)
        add("smile_big", faceSmooth[0] * (1f - jawOpen))
        add("brow_happy", faceSmooth[1])
        add("cheek_puff", faceSmooth[2])
        add("brow_sad", faceSmooth[3])
        add("mouth_frown_sad", faceSmooth[3] * 0.55f * (1f - jawOpen))
        add("mouth_open_laugh", jawOpen)
        for (i in morphs.indices) morphs[i] = morphs[i].coerceIn(0f, 1f)

        mouthScale = maxOf(scaleOf("HappyMouth"), jawOpen)
        if (jawOpen > 0.02f) setMouthScale(mouthScale)
        oohScale = scaleOf("OohMouth")
        sadScale = scaleOf("SadMouth")
        tearScale = scaleOf("Tear_L")
        val frown = get("mouth_frown_sad"); val laugh = get("mouth_open_laugh"); val ooh = get("mouth_ooh")
        hideSmile = maxOf(maxOf(frown, laugh, ooh) * 1.45f, sadScale * 1.35f, maxOf(mouthScale, oohScale) * 1.35f).coerceIn(0f, 1f)
        sadMouth = (frown * 1.15f).coerceIn(0f, 1f)
        openLaugh = maxOf(laugh * 1.15f, mouthScale).coerceIn(0f, 1f)
        openOoh = maxOf(ooh * 1.15f, oohScale).coerceIn(0f, 1f)

        nextBlink -= dt
        if (nextBlink < 0f) {
            nextBlink = if (Random.nextFloat() < 0.18f) 0.28f else 2.2f + Random.nextFloat() * 3.6f
            requestBlink()
        }
        var blinkClose = 0f
        if (blink >= 0f) {
            blink += dt / (0.17f + 0.25f * drowsy)
            blinkClose = if (blink < 0.35f) blink / 0.35f else 1f - (blink - 0.35f) / 0.65f
            if (blink >= 1f) { blink = -1f; blinkClose = 0f }
        }
        val close = maxOf(lid.step(lidTarget, dt), blinkClose).coerceIn(0f, 1f)
        for ((name, pose) in face.lids) {
            val bone = bone(name) ?: continue
            tm.getTransform(bone.inst, local)
            val q = quaternionOf(local)
            val angle = angleBetween(q, pose.open)
            val side = if (name.endsWith("L")) 0 else 1
            val full = angleBetween(pose.closed, pose.open)
            val have = (angle / full).coerceIn(0f, 1f)
            if (close > have) {
                slerp(pose.open, pose.closed, ease(close) * LID_OVERLAP, q)
                writeRotation(local, q)
                tm.setTransform(bone.inst, local)
            }
            if (name.startsWith("EyelidTop")) lidClosed[side] = maxOf(have, close)
        }
    }

    private fun add(name: String, v: Float) {
        val i = face.targets.indexOf(name)
        morphs[i] = maxOf(morphs[i], v)
    }

    private fun get(name: String) = morphs[face.targets.indexOf(name)]

    private fun scaleOf(name: String): Float {
        val bone = bone(name) ?: return 0f
        tm.getTransform(bone.inst, local)
        return sqrt(local[0] * local[0] + local[1] * local[1] + local[2] * local[2])
    }

    private fun setMouthScale(s: Float) {
        val bone = bone("HappyMouth") ?: return
        tm.getTransform(bone.inst, local)
        for (c in 0..2) {
            val o = c * 4
            val l = sqrt(local[o] * local[o] + local[o + 1] * local[o + 1] + local[o + 2] * local[o + 2])
            if (l > 1e-4f) for (r in 0..2) local[o + r] *= s / l
            else { local[o] = 0f; local[o + 1] = 0f; local[o + 2] = 0f; local[o + c] = s }
        }
        tm.setTransform(bone.inst, local)
    }

    private fun readBack(dt: Float) {
        position("Pelvis", pelvis); position("Foot_L", footL); position("Foot_R", footR)
        position("NoseTip", mouth)
        mouth[1] -= 0.045f; mouth[2] += 0.02f
        position("Head", head)
        head[1] += 0.13f
        if (hasLast) {
            for (i in 0..2) {
                val v = ((head[i] - lastHead[i]) / dt.coerceAtLeast(0.004f)).coerceIn(-2f, 2f)
                fur[i].step((-v * 0.030f).coerceIn(-0.026f, 0.026f), dt)
                inertia[i] = fur[i].value.coerceIn(-0.03f, 0.03f)
            }
        }
        head.copyInto(lastHead)
        hasLast = true
    }

    fun ruffle(x: Float, y: Float, z: Float) {
        fur[0].velocity += x; fur[1].velocity += y; fur[2].velocity += z
    }

    private fun position(name: String, out: FloatArray) {
        val bone = bone(name) ?: return
        tm.getWorldTransform(bone.inst, world)
        out[0] = world[12]; out[1] = world[13]; out[2] = world[14]
    }

    /** Rotates a bone about model-space axes (x right, y up, z toward the viewer) around its own pivot. */
    private fun turn(name: String, pitchDeg: Float, yawDeg: Float, rollDeg: Float) {
        if (abs(pitchDeg) + abs(yawDeg) + abs(rollDeg) < 0.02f) return
        val bone = bone(name) ?: return
        tm.getWorldTransform(bone.parent, parentWorld)
        parentWorld[12] = 0f; parentWorld[13] = 0f; parentWorld[14] = 0f
        Matrix.invertM(inv, 0, parentWorld, 0)
        Matrix.setIdentityM(rot, 0)
        Matrix.rotateM(rot, 0, yawDeg, 0f, 1f, 0f)
        Matrix.rotateM(rot, 0, pitchDeg, 1f, 0f, 0f)
        Matrix.rotateM(rot, 0, rollDeg, 0f, 0f, 1f)
        Matrix.multiplyMM(a, 0, rot, 0, parentWorld, 0)
        Matrix.multiplyMM(b, 0, inv, 0, a, 0)
        tm.getTransform(bone.inst, local)
        val x = local[12]; val y = local[13]; val z = local[14]
        local[12] = 0f; local[13] = 0f; local[14] = 0f
        Matrix.multiplyMM(a, 0, b, 0, local, 0)
        a[12] = x; a[13] = y; a[14] = z
        tm.setTransform(bone.inst, a)
    }

    private fun stretch(name: String, sx: Float, sy: Float, sz: Float) {
        val bone = bone(name) ?: return
        tm.getTransform(bone.inst, local)
        for (r in 0..2) { local[r] *= sx; local[4 + r] *= sy; local[8 + r] *= sz }
        tm.setTransform(bone.inst, local)
    }

    private val quat = FloatArray(4)

    private fun quaternionOf(m: FloatArray): FloatArray {
        val q = quat
        val trace = m[0] + m[5] + m[10]
        if (trace > 0f) {
            val s = sqrt(trace + 1f) * 2f
            q[3] = 0.25f * s; q[0] = (m[6] - m[9]) / s; q[1] = (m[8] - m[2]) / s; q[2] = (m[1] - m[4]) / s
        } else if (m[0] > m[5] && m[0] > m[10]) {
            val s = sqrt(1f + m[0] - m[5] - m[10]) * 2f
            q[3] = (m[6] - m[9]) / s; q[0] = 0.25f * s; q[1] = (m[4] + m[1]) / s; q[2] = (m[8] + m[2]) / s
        } else if (m[5] > m[10]) {
            val s = sqrt(1f + m[5] - m[0] - m[10]) * 2f
            q[3] = (m[8] - m[2]) / s; q[0] = (m[4] + m[1]) / s; q[1] = 0.25f * s; q[2] = (m[9] + m[6]) / s
        } else {
            val s = sqrt(1f + m[10] - m[0] - m[5]) * 2f
            q[3] = (m[1] - m[4]) / s; q[0] = (m[8] + m[2]) / s; q[1] = (m[9] + m[6]) / s; q[2] = 0.25f * s
        }
        return q
    }

    private fun writeRotation(m: FloatArray, q: FloatArray) {
        val x = q[0]; val y = q[1]; val z = q[2]; val w = q[3]
        m[0] = 1 - 2 * (y * y + z * z); m[1] = 2 * (x * y + z * w); m[2] = 2 * (x * z - y * w)
        m[4] = 2 * (x * y - z * w); m[5] = 1 - 2 * (x * x + z * z); m[6] = 2 * (y * z + x * w)
        m[8] = 2 * (x * z + y * w); m[9] = 2 * (y * z - x * w); m[10] = 1 - 2 * (x * x + y * y)
    }

    private fun angleBetween(p: FloatArray, q: FloatArray): Float {
        val d = abs(p[0] * q[0] + p[1] * q[1] + p[2] * q[2] + p[3] * q[3]).coerceAtMost(1f)
        return 2f * acos(d)
    }

    private fun slerp(p: FloatArray, q: FloatArray, u: Float, out: FloatArray) {
        var d = p[0] * q[0] + p[1] * q[1] + p[2] * q[2] + p[3] * q[3]
        val sign = if (d < 0f) -1f else 1f
        d = abs(d).coerceAtMost(1f)
        val th = acos(d)
        val sn = sin(th)
        val wa = if (sn < 1e-4f) 1f - u else sin((1f - u) * th) / sn
        val wb = (if (sn < 1e-4f) u else sin(u * th) / sn) * sign
        for (i in 0..3) out[i] = p[i] * wa + q[i] * wb
    }

    private companion object {
        /** Slightly past the authored pose so the two lids meet without a sliver of eye. */
        const val LID_OVERLAP = 1.12f
    }
}
