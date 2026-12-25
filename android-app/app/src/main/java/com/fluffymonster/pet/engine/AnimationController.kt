package com.fluffymonster.pet.engine

import android.opengl.Matrix
import com.google.android.filament.TransformManager
import com.google.android.filament.gltfio.Animator
import com.google.android.filament.gltfio.FilamentAsset
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.sin

enum class PetClip(val clipName: String, val looping: Boolean) {
    INTRO_PEEK_WALK_GREET("01_intro_peek_walk_greet", false),
    IDLE_HAPPY("02_idle_happy", true),
    IDLE_CALM("03_idle_lonely_calm", true),
    IDLE_LONELY("04_idle_lonely", true),
    IDLE_SAD("05_idle_sad", true),
    REACT_PET_HAPPY("06_react_pet_happy", false),
    REACT_TICKLE_LAUGH("07_react_tickle_laugh", false),
    REACT_POKE_SURPRISE("08_react_poke_surprise", false),
    REACT_FEED_CHOMP("09_react_feed_chomp", false),
    REACT_COMFORT_HEAL("10_react_comfort_heal", false),
    REACT_WAVE("11_react_wave", false)
}

/**
 * Silky multi-layer animation blender + procedural eye/head look-at + 2nd-order fur motion inertia physics.
 */
class AnimationController(
    private val asset: FilamentAsset,
    private val transformManager: TransformManager
) {
    private val animator: Animator = asset.instance.animator
    private val clipIndex = mutableMapOf<PetClip, Int>()
    private val clipDuration = mutableMapOf<PetClip, Float>()

    // Bone entities for procedural eye-leads-head look-at & motion tracking
    private val rootEntity = asset.getFirstEntityByName("Root")
    private val headEntity = asset.getFirstEntityByName("Head")
    private val eyeLEntity = asset.getFirstEntityByName("Eye_L")
    private val eyeREntity = asset.getFirstEntityByName("Eye_R")

    // Active clip & smooth cross-fade blending state
    var currentClip: PetClip = PetClip.INTRO_PEEK_WALK_GREET
        private set
    private var currentTime = 0f
    private var prevClip: PetClip? = null
    private var prevTime = 0f
    private var fadeElapsed = 1f
    private var fadeDuration = 0.35f

    // Intro sound cue flags (soft plush footsteps + cheerful greeting chirp!)
    private var lastWalkStepIdx = -1
    private var introGreetFired = false
    private var introPeekFired = false

    // Procedural Look-At state (eyes snap fast ~80ms, head follows smoothly ~320ms!)
    private var targetLookX = 0f // -1..+1 horizontal
    private var targetLookY = 0f // -1..+1 vertical
    private var lookHoldTimer = 0f
    private var eyeLookX = 0f
    private var eyeLookY = 0f
    private var headLookX = 0f
    private var headLookY = 0f

    // 2nd-order Spring-Damper Physics for real-time Fur Motion Inertia!
    // Tracks root & head movement velocity so all 32 fur layers softly lag & bounce when monster moves!
    private val prevRootPos = FloatArray(3)
    private val rootVel = FloatArray(3)
    private var prevHeadYaw = 0f
    private var hasPrevTransform = false
    val furInertiaOffset = FloatArray(3)
    private val furInertiaVel = FloatArray(3)

    // Scratch matrices (zero per-frame GC allocation!)
    private val tmpMat = FloatArray(16)
    private val rotMat = FloatArray(16)
    private val outMat = FloatArray(16)

    init {
        val count = animator.animationCount
        for (i in 0 until count) {
            val name = animator.getAnimationName(i)
            val matched = PetClip.entries.firstOrNull { it.clipName == name }
            if (matched != null) {
                clipIndex[matched] = i
                clipDuration[matched] = animator.getAnimationDuration(i).coerceAtLeast(0.1f)
            }
        }
        startIntro()
    }

    fun isIntroPlaying(): Boolean = currentClip == PetClip.INTRO_PEEK_WALK_GREET

    fun startIntro() {
        prevClip = null
        currentClip = PetClip.INTRO_PEEK_WALK_GREET
        currentTime = 0f
        fadeElapsed = 1f
        lastWalkStepIdx = -1
        introGreetFired = false
        introPeekFired = false
        hasPrevTransform = false
    }

    fun playReaction(clip: PetClip, blendSec: Float = 0.24f) {
        if (currentClip == clip && currentTime < (clipDuration[clip] ?: 1f) * 0.45f) return
        transitionTo(clip, blendSec)
    }

    fun setLookTarget(normX: Float, normY: Float, holdSec: Float = 1.6f) {
        targetLookX = normX.coerceIn(-1f, 1f)
        targetLookY = normY.coerceIn(-1f, 1f)
        lookHoldTimer = holdSec
    }

    /** Injects a physical impulse into the fur spring (e.g. from phone shake or tap bounce!). */
    fun addFurImpulse(ix: Float, iy: Float, iz: Float) {
        furInertiaVel[0] += ix
        furInertiaVel[1] += iy
        furInertiaVel[2] += iz
    }

    private fun transitionTo(next: PetClip, blendSec: Float) {
        if (next == currentClip && next.looping) return
        prevClip = currentClip
        prevTime = currentTime
        currentClip = next
        currentTime = 0f
        fadeDuration = blendSec.coerceAtLeast(0.05f)
        fadeElapsed = 0f
    }

    fun update(
        dt: Float,
        mood: MoodTier,
        onIntroPeek: () -> Unit,
        onIntroFootstep: () -> Unit,
        onIntroGreetWave: () -> Unit
    ) {
        val d = dt.coerceIn(0.0001f, 0.06f)
        val currIdx = clipIndex[currentClip] ?: return
        val currDur = clipDuration[currentClip] ?: 1f

        currentTime += d
        if (prevClip != null) {
            prevTime += d
            fadeElapsed += d
            if (fadeElapsed >= fadeDuration) {
                prevClip = null
            }
        }

        // Intro choreography audio cues (syncs cute plush footsteps & greeting chirp!)
        if (currentClip == PetClip.INTRO_PEEK_WALK_GREET) {
            if (!introPeekFired && currentTime >= 0.45f) {
                introPeekFired = true
                onIntroPeek()
            }
            if (currentTime in 2.35f..4.75f) {
                val stepIdx = ((currentTime - 2.35f) / 0.43f).toInt()
                if (stepIdx != lastWalkStepIdx) {
                    lastWalkStepIdx = stepIdx
                    onIntroFootstep()
                }
            }
            if (!introGreetFired && currentTime >= 4.95f) {
                introGreetFired = true
                onIntroGreetWave()
            }
        }

        // Clip completion or mood-driven idle transition
        val desiredIdle = when (mood) {
            MoodTier.ECSTATIC, MoodTier.HAPPY -> PetClip.IDLE_HAPPY
            MoodTier.CALM -> PetClip.IDLE_CALM
            MoodTier.LONELY -> PetClip.IDLE_LONELY
            MoodTier.SAD -> PetClip.IDLE_SAD
        }

        if (currentClip.looping) {
            currentTime %= currDur
            if (currentClip != desiredIdle) {
                transitionTo(desiredIdle, 0.55f)
            }
        } else if (currentTime >= currDur - 0.15f) {
            transitionTo(desiredIdle, 0.42f)
        }

        // 1. Evaluate base animation + smooth cubic cross-fade
        val activeIdx = clipIndex[currentClip] ?: currIdx
        val activeDur = clipDuration[currentClip] ?: currDur
        val evalTime = if (currentClip.looping) currentTime % activeDur else currentTime.coerceAtMost(activeDur)
        animator.applyAnimation(activeIdx, evalTime)

        val pClip = prevClip
        if (pClip != null) {
            val pIdx = clipIndex[pClip]
            val pDur = clipDuration[pClip] ?: 1f
            if (pIdx != null) {
                val pEval = if (pClip.looping) prevTime % pDur else prevTime.coerceAtMost(pDur)
                val u = (fadeElapsed / fadeDuration).coerceIn(0f, 1f)
                // Smoothstep weight of previous clip decaying from 1 -> 0
                val prevWeight = 1f - (u * u * (3f - 2f * u))
                if (prevWeight > 0.005f) {
                    animator.applyCrossFade(pIdx, pEval, prevWeight)
                }
            }
        }

        // 2. Procedural Eye-Leads-Head Look-At (disabled during side-peek intro so choreography stays crisp)
        if (lookHoldTimer > 0f) {
            lookHoldTimer -= d
        } else {
            targetLookX *= exp(-1.8f * d)
            targetLookY *= exp(-1.8f * d)
        }
        val eyeK = 1f - exp(-16f * d)
        val headK = 1f - exp(-5.2f * d)
        eyeLookX += (targetLookX - eyeLookX) * eyeK
        eyeLookY += (targetLookY - eyeLookY) * eyeK
        headLookX += (targetLookX - headLookX) * headK
        headLookY += (targetLookY - headLookY) * headK

        if (!isIntroPlaying()) {
            applyAdditiveRotation(headEntity, pitchDeg = -headLookY * 14f, yawDeg = headLookX * 22f, rollDeg = -headLookX * 6f)
            applyAdditiveRotation(eyeLEntity, pitchDeg = -eyeLookY * 12f, yawDeg = eyeLookX * 16f, rollDeg = 0f)
            applyAdditiveRotation(eyeREntity, pitchDeg = -eyeLookY * 12f, yawDeg = eyeLookX * 16f, rollDeg = 0f)
        }

        // 3. Commit combined skeletal pose to GPU skinning matrices!
        animator.updateBoneMatrices()

        // 4. Update 2nd-order Spring-Damper Fur Inertia Physics from real live Root & Head motion!
        updateFurMotionInertia(d)
    }

    private fun applyAdditiveRotation(entity: Int, pitchDeg: Float, yawDeg: Float, rollDeg: Float) {
        if (entity == 0) return
        val inst = transformManager.getInstance(entity)
        if (inst == 0) return
        if (kotlin.math.abs(pitchDeg) < 0.05f && kotlin.math.abs(yawDeg) < 0.05f && kotlin.math.abs(rollDeg) < 0.05f) return

        transformManager.getTransform(inst, tmpMat)
        Matrix.setIdentityM(rotMat, 0)
        Matrix.rotateM(rotMat, 0, yawDeg, 0f, 1f, 0f)
        Matrix.rotateM(rotMat, 0, pitchDeg, 1f, 0f, 0f)
        Matrix.rotateM(rotMat, 0, rollDeg, 0f, 0f, 1f)
        Matrix.multiplyMM(outMat, 0, tmpMat, 0, rotMat, 0)
        transformManager.setTransform(inst, outMat)
    }

    private fun updateFurMotionInertia(dt: Float) {
        if (rootEntity == 0) return
        val rInst = transformManager.getInstance(rootEntity)
        if (rInst == 0) return
        transformManager.getWorldTransform(rInst, tmpMat)
        val rx = tmpMat[12]
        val ry = tmpMat[13]
        val rz = tmpMat[14]

        var headYaw = 0f
        if (headEntity != 0) {
            val hInst = transformManager.getInstance(headEntity)
            if (hInst != 0) {
                transformManager.getWorldTransform(hInst, rotMat)
                headYaw = rotMat[8] // forward X component of head -> detects cute head shakes & tilts!
            }
        }

        if (hasPrevTransform) {
            val invDt = 1f / dt.coerceAtLeast(0.004f)
            val vx = ((rx - prevRootPos[0]) * invDt).coerceIn(-3f, 3f)
            val vy = ((ry - prevRootPos[1]) * invDt).coerceIn(-3f, 3f)
            val vz = ((rz - prevRootPos[2]) * invDt).coerceIn(-3f, 3f)
            val headAngVel = ((headYaw - prevHeadYaw) * invDt).coerceIn(-5f, 5f)

            // Acceleration impulse drags fur tips opposite to body motion (classic Newton inertia!)
            val ax = (vx - rootVel[0]) * invDt
            val ay = (vy - rootVel[1]) * invDt
            val az = (vz - rootVel[2]) * invDt

            rootVel[0] = vx
            rootVel[1] = vy
            rootVel[2] = vz

            // Target displacement opposes live velocity + head swing
            val targetX = (-vx * 0.014f - headAngVel * 0.009f - ax * 0.0008f).coerceIn(-0.024f, 0.024f)
            val targetY = (-vy * 0.018f - ay * 0.0010f).coerceIn(-0.024f, 0.024f)
            val targetZ = (-vz * 0.014f - az * 0.0008f).coerceIn(-0.020f, 0.020f)

            // Under-damped plush spring (soft lively rebound!)
            val stiffness = 68f
            val damping = 9.5f
            val targets = floatArrayOf(targetX, targetY, targetZ)
            for (i in 0..2) {
                val force = (targets[i] - furInertiaOffset[i]) * stiffness - furInertiaVel[i] * damping
                furInertiaVel[i] += force * dt
                furInertiaOffset[i] = (furInertiaOffset[i] + furInertiaVel[i] * dt).coerceIn(-0.028f, 0.028f)
            }
        }
        prevRootPos[0] = rx
        prevRootPos[1] = ry
        prevRootPos[2] = rz
        prevHeadYaw = headYaw
        hasPrevTransform = true
    }
}
