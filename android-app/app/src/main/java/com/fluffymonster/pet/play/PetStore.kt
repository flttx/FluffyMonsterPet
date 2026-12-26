package com.fluffymonster.pet.play

import android.content.Context
import kotlin.random.Random

class PetStore(context: Context) {
    private val p = context.getSharedPreferences("fluffy_pet_v2", Context.MODE_PRIVATE)

    var muted: Boolean
        get() = p.getBoolean("muted", false)
        set(v) = p.edit().putBoolean("muted", v).apply()
    /** -1 follows the time of day. */
    var scene: Int
        get() = p.getInt("sky", -1)
        set(v) = p.edit().putInt("sky", v).apply()
    /** Glasses-free 3D; on by default where the panel is calibrated. */
    var depth: Boolean
        get() = p.getBoolean("depth", true)
        set(v) = p.edit().putBoolean("depth", v).apply()
    /** Name of the photo in the frame; null shows the newest. */
    var portrait: String?
        get() = p.getString("portrait", null)
        set(v) = p.edit().putString("portrait", v).apply()
    /** How much the far room is softened in 3D: 0 crisp, 1 soft, 2 softer. */
    var soft: Int
        get() = p.getInt("soft", 1)
        set(v) = p.edit().putInt("soft", v).apply()
    var hintsSeen: Int
        get() = p.getInt("hints", 0)
        set(v) = p.edit().putInt("hints", v).apply()

    fun load(): PetSave {
        val seed = p.getInt("seed", 0).takeIf { it != 0 } ?: Random.nextInt(1, Int.MAX_VALUE).also { p.edit().putInt("seed", it).apply() }
        return PetSave(
            seed, p.getFloat("bond", 0f), p.getFloat("fullness", 0.6f), p.getLong("lastSeen", 0L), p.getLong("day", 0L),
            p.getInt("days", 0), p.getInt("wishes", 0), p.getBoolean("love", false), p.getBoolean("tickle", false),
            p.getBoolean("treat", false), p.getInt("rally", 0), p.getInt("pop", 0), p.getInt("naps", 0), p.getInt("hugs", 0), p.getInt("treats", 0),
            p.getFloat("energy", 0.9f), p.getLong("sleepUntil", 0L)
        )
    }

    fun store(s: PetSave) = p.edit()
        .putFloat("bond", s.bond).putFloat("fullness", s.fullness).putLong("lastSeen", s.lastSeen).putLong("day", s.day)
        .putInt("days", s.daysTogether).putInt("wishes", s.wishesToday).putBoolean("love", s.foundLove).putBoolean("tickle", s.foundTickle)
        .putBoolean("treat", s.foundTreat).putInt("rally", s.bestRally).putInt("pop", s.bestPop).putInt("naps", s.naps)
        .putInt("hugs", s.hugs).putInt("treats", s.treats).putFloat("energy", s.energy).putLong("sleepUntil", s.sleepUntil).apply()
}
