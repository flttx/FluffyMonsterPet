package com.fluffymonster.pet.engine

import android.content.Context
import android.content.SharedPreferences
import kotlin.math.abs
import kotlin.math.exp
import kotlin.math.max
import kotlin.math.min

enum class MoodTier(val labelZh: String, val subtitleZh: String) {
    ECSTATIC("雀跃开心", "超喜欢和你在一起！"),
    HAPPY("心情愉悦", "软乎乎地看着你~"),
    CALM("好奇张望", "摸摸我的头或肚肚吧"),
    LONELY("有点孤单", "好久没理我了..."),
    SAD("委屈伤心", "眼眶红红的，快哄哄我")
}

data class BackdropPalette(
    val top: FloatArray,
    val mid: FloatArray,
    val bottom: FloatArray
)

data class EmotionSnapshot(
    val affection: Float,          // 0..100
    val mood: MoodTier,
    val idleSeconds: Float,
    val blushAmount: Float,        // 0..1
    val tearOpacity: Float,        // 0..1
    val pupilScale: Float,         // 0.86 (sad) .. 1.18 (ecstatic)
    val sparkleBoost: Float,       // 0..1
    val backdrop: BackdropPalette,
    val isBreezeActive: Boolean,
    val windStrength: Float        // 0.004 (ambient gentle breeze) .. 0.022 (gust!)
)

/**
 * Continuous anthropomorphic emotion & real-time/cross-session neglect model.
 * Persists last interaction timestamp & affection across app restarts.
 */
class EmotionEngine(context: Context? = null) {

    private val prefs: SharedPreferences? =
        context?.getSharedPreferences("fluffy_monster_state", Context.MODE_PRIVATE)

    var affection: Float = 74f
        private set

    var idleSeconds: Float = 0f
        private set

    // Smooth visual parameters interpolated every frame (no harsh snaps!)
    private var smoothBlush = 0.25f
    private var targetBlush = 0.25f
    private var smoothTear = 0.0f
    private var smoothPupil = 1.04f
    private var smoothSparkle = 0.35f
    private var smoothWarmth = 0.75f // 1.0 warm sunny cream, 0.0 cool twilight lavender

    // Gentle living breeze & interactive gust boost
    private var gustBoost = 0f
    var baseBreezeEnabled: Boolean = true

    // Allow manual override from mood preview drawer while still allowing natural recovery
    private var demoFrozenSeconds: Float = 0f

    init {
        restorePersistedState()
    }

    private fun restorePersistedState() {
        val p = prefs ?: return
        val savedAffection = p.getFloat(KEY_AFFECTION, 76f)
        val lastMs = p.getLong(KEY_LAST_INTERACT_MS, 0L)
        if (lastMs > 0L) {
            val elapsedHours = max(0f, (System.currentTimeMillis() - lastMs) / 3_600_000f)
            // Gentle cross-session decay: ~7 points per hour away, bottoming at 12 so pet misses you!
            affection = (savedAffection - elapsedHours * 7.5f).coerceIn(12f, 100f)
        } else {
            affection = 76f
        }
        syncImmediateVisuals()
    }

    fun persistState() {
        prefs?.edit()
            ?.putFloat(KEY_AFFECTION, affection)
            ?.putLong(KEY_LAST_INTERACT_MS, System.currentTimeMillis())
            ?.apply()
    }

    private fun syncImmediateVisuals() {
        val m = currentMood()
        smoothWarmth = when (m) {
            MoodTier.ECSTATIC -> 1.0f
            MoodTier.HAPPY -> 0.85f
            MoodTier.CALM -> 0.62f
            MoodTier.LONELY -> 0.30f
            MoodTier.SAD -> 0.05f
        }
        smoothTear = if (m == MoodTier.SAD) 0.85f else if (m == MoodTier.LONELY) 0.22f else 0f
    }

    fun currentMood(): MoodTier = when {
        affection >= 84f -> MoodTier.ECSTATIC
        affection >= 60f -> MoodTier.HAPPY
        affection >= 38f -> MoodTier.CALM
        affection >= 20f -> MoodTier.LONELY
        else -> MoodTier.SAD
    }

    /**
     * Register a warm interaction (petting, tickling, feeding, popping bubbles, waving).
     * Returns true if this interaction just comforted the pet out of a SAD/LONELY state!
     */
    fun onInteraction(affectionGain: Float, blushBoost: Float = 0.55f): Boolean {
        val wasSad = currentMood() == MoodTier.SAD || currentMood() == MoodTier.LONELY
        idleSeconds = 0f
        demoFrozenSeconds = 0f
        affection = (affection + affectionGain).coerceIn(0f, 100f)
        targetBlush = max(targetBlush, blushBoost.coerceIn(0f, 1f))
        persistState()
        return wasSad && affection >= 36f
    }

    fun triggerWindGust(strength: Float = 0.018f) {
        gustBoost = max(gustBoost, strength)
    }

    /** Instant preview trigger from Mood Drawer (for immediate demoing of any emotion!). */
    fun previewMood(tier: MoodTier) {
        demoFrozenSeconds = 12f
        idleSeconds = when (tier) {
            MoodTier.SAD -> 110f
            MoodTier.LONELY -> 58f
            else -> 0f
        }
        affection = when (tier) {
            MoodTier.ECSTATIC -> 94f
            MoodTier.HAPPY -> 74f
            MoodTier.CALM -> 50f
            MoodTier.LONELY -> 28f
            MoodTier.SAD -> 10f
        }
        targetBlush = if (tier == MoodTier.ECSTATIC) 0.72f else if (tier == MoodTier.HAPPY) 0.35f else 0.08f
        persistState()
    }

    fun update(dt: Float, isIntroPlaying: Boolean): EmotionSnapshot {
        val clampedDt = dt.coerceIn(0.0001f, 0.1f)

        if (!isIntroPlaying) {
            if (demoFrozenSeconds > 0f) {
                demoFrozenSeconds = max(0f, demoFrozenSeconds - clampedDt)
            } else {
                idleSeconds += clampedDt
                // Session neglect curve: after 28s without interaction, affection gently dips
                // so user naturally sees lonely -> sad if left untouched ~60-100s!
                if (idleSeconds > 28f) {
                    val decayRate = if (idleSeconds > 65f) 1.55f else 0.85f
                    affection = max(6f, affection - decayRate * clampedDt)
                }
            }
        }

        val mood = currentMood()
        val k = 1f - exp(-3.2f * clampedDt)

        // Smooth blush decay toward mood baseline
        val baseBlush = when (mood) {
            MoodTier.ECSTATIC -> 0.55f
            MoodTier.HAPPY -> 0.25f
            MoodTier.CALM -> 0.12f
            MoodTier.LONELY -> 0.06f
            MoodTier.SAD -> 0.14f // subtle flushed sad nose/cheeks
        }
        targetBlush += (baseBlush - targetBlush) * (1f - exp(-0.85f * clampedDt))
        smoothBlush += (targetBlush - smoothBlush) * k

        // Tears smoothly well up when sad and fade gently when comforted!
        val desiredTear = when (mood) {
            MoodTier.SAD -> 0.88f
            MoodTier.LONELY -> 0.18f
            else -> 0.0f
        }
        smoothTear += (desiredTear - smoothTear) * (1f - exp(-2.2f * clampedDt))

        // Pupil dilation: wider & sparkling when ecstatic/happy, slightly contracted when sad
        val desiredPupil = when (mood) {
            MoodTier.ECSTATIC -> 1.14f
            MoodTier.HAPPY -> 1.05f
            MoodTier.CALM -> 1.00f
            MoodTier.LONELY -> 0.93f
            MoodTier.SAD -> 0.88f
        }
        smoothPupil += (desiredPupil - smoothPupil) * k

        val desiredSparkle = when (mood) {
            MoodTier.ECSTATIC -> 0.95f
            MoodTier.HAPPY -> 0.60f
            MoodTier.CALM -> 0.30f
            MoodTier.LONELY -> 0.12f
            MoodTier.SAD -> 0.25f // glistening wet eyes
        }
        smoothSparkle += (desiredSparkle - smoothSparkle) * k

        val desiredWarmth = when (mood) {
            MoodTier.ECSTATIC -> 1.0f
            MoodTier.HAPPY -> 0.85f
            MoodTier.CALM -> 0.62f
            MoodTier.LONELY -> 0.30f
            MoodTier.SAD -> 0.04f
        }
        smoothWarmth += (desiredWarmth - smoothWarmth) * (1f - exp(-1.4f * clampedDt))

        // Decay interactive breeze gust smoothly back to cozy natural window breeze
        gustBoost *= exp(-0.95f * clampedDt)
        val ambientWind = if (baseBreezeEnabled) 0.0052f else 0.0f
        val windStrength = ambientWind + gustBoost

        return EmotionSnapshot(
            affection = affection,
            mood = mood,
            idleSeconds = idleSeconds,
            blushAmount = smoothBlush,
            tearOpacity = smoothTear,
            pupilScale = smoothPupil,
            sparkleBoost = smoothSparkle,
            backdrop = interpolateBackdrop(smoothWarmth),
            isBreezeActive = baseBreezeEnabled || gustBoost > 0.001f,
            windStrength = windStrength
        )
    }

    private fun interpolateBackdrop(w: Float): BackdropPalette {
        // Warm cozy afternoon cream-peach (matching ref_plush_target.png) <-> gentle twilight blue-lavender (sad)
        val sadTop = floatArrayOf(0.56f, 0.61f, 0.72f)
        val sadMid = floatArrayOf(0.68f, 0.71f, 0.80f)
        val sadBot = floatArrayOf(0.75f, 0.76f, 0.82f)

        val happyTop = floatArrayOf(0.84f, 0.73f, 0.61f)
        val happyMid = floatArrayOf(0.92f, 0.84f, 0.74f)
        val happyBot = floatArrayOf(0.96f, 0.91f, 0.84f)

        fun lerp3(a: FloatArray, b: FloatArray, t: Float) = floatArrayOf(
            a[0] + (b[0] - a[0]) * t,
            a[1] + (b[1] - a[1]) * t,
            a[2] + (b[2] - a[2]) * t
        )
        val t = w.coerceIn(0f, 1f)
        return BackdropPalette(
            top = lerp3(sadTop, happyTop, t),
            mid = lerp3(sadMid, happyMid, t),
            bottom = lerp3(sadBot, happyBot, t)
        )
    }

    companion object {
        private const val KEY_AFFECTION = "affection"
        private const val KEY_LAST_INTERACT_MS = "last_interact_ms"
    }
}
