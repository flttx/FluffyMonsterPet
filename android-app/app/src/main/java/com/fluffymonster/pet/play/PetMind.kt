package com.fluffymonster.pet.play

import com.fluffymonster.pet.touch.BodyPart
import kotlin.math.exp
import kotlin.random.Random

enum class Mood(val zh: String) {
    MISSING("好想你呀"),
    SLEEPING("呼…呼…"),
    SLEEPY("有点困困"),
    HUNGRY("肚子好饿…"),
    LONELY("怎么不理我呀"),
    BLISS("舒服得冒泡"),
    PLAYFUL("想玩！"),
    HAPPY("心情暖暖的"),
    CURIOUS("在看你呢")
}

enum class Treat(val zh: String, val color: Long) {
    BERRY("莓果", 0xFFD8344A), PUMPKIN("南瓜饼", 0xFFF08A2C), MINT("薄荷糖", 0xFF58C9A4)
}

enum class Wish(val zh: String) {
    PET_CHIN("想被摸摸下巴"), PET_EAR("耳朵好痒，揉揉"), PET_CROWN("摸摸我的头嘛"),
    TREAT("肚子咕咕叫"), BALL("想顶球球！"), BUBBLES("想看泡泡"),
    HOLD_PAW("牵牵我的手"), PEEKABOO("来玩躲猫猫"), HUG("想要抱抱")
}

enum class Neglect { NONE, INVITING, LONELY, POUTING, DOZING }

/** How a touch felt, which decides the reaction. */
enum class Feel { NICE, LOVED, TICKLISH, RUFFLED, TOO_MUCH }

/** Persistent facts about this pet and this friendship. */
data class PetSave(
    val seed: Int,
    val bond: Float = 0f,
    val fullness: Float = 0.6f,
    val lastSeen: Long = 0L,
    val day: Long = 0L,
    val daysTogether: Int = 0,
    val wishesToday: Int = 0,
    val foundLove: Boolean = false,
    val foundTickle: Boolean = false,
    val foundTreat: Boolean = false,
    val bestRally: Int = 0,
    val bestPop: Int = 0,
    val naps: Int = 0,
    val hugs: Int = 0,
    val treats: Int = 0,
    val energy: Float = 0.9f,
    /** When the present sleep ends by itself. */
    val sleepUntil: Long = 0L
)

/**
 * The pet's inner life. Leaving is never punished: absence only makes the reunion warmer.
 * Each pet is born with a hidden favourite spot, ticklish spot and favourite treat for the user to discover by touch.
 */
class PetMind(var save: PetSave, private val random: Random = Random.Default) {
    val lovedSpot = listOf(BodyPart.CHIN, BodyPart.EAR, BodyPart.CROWN, BodyPart.CHEEK)[Math.floorMod(save.seed, 4)]
    val tickleSpot = listOf(BodyPart.BELLY, BodyPart.FOOT, BodyPart.ARM)[Math.floorMod(save.seed / 7, 3)]
    val lovedTreat = Treat.entries[Math.floorMod(save.seed / 31, 3)]

    var joy = 0.55f
        private set
    var calm = 0f
        private set
    var arousal = 0f
        private set
    var energy = save.energy
        private set
    var missing = 0f
        private set
    var asleep = false
        private set
    var wish: Wish? = null
        private set
    var quiet = 0f
        private set
    /** True when this visit is the first since the pet got up. */
    var morning = false
        private set
    var hour = 12f
        private set
    private var now = 0L
    private var wishIn = 9f
    private var lastWish: Wish? = null

    val level get() = levelOf(save.bond)
    val levelProgress: Float
        get() {
            val l = level
            if (l >= LEVELS.size) return 1f
            val from = LEVELS[l - 1]
            return (save.bond - from) / (LEVELS[l] - from)
        }

    fun clock(now: Long, hour: Float) {
        this.now = now
        this.hour = hour
    }

    fun open(now: Long, day: Long, hour: Float) {
        clock(now, hour)
        val hours = if (save.lastSeen == 0L) 0f else (now - save.lastSeen) / 3_600_000f
        missing = if (hours > 4f) 1f else 0f
        joy = 0.55f
        val met = save.lastSeen != 0L
        val gotUp = met && hours >= DayTime.sinceMorning(hour)
        morning = gotUp && !DayTime.night(hour) && hour < 11f
        energy = if (gotUp) maxOf(energy, 1f - DayTime.sinceMorning(hour) * 0.04f) else (energy + hours * 0.2f).coerceAtMost(1f)
        // Closing the app for a moment does not put it to bed; coming back later in the night finds it asleep.
        asleep = met && (now < save.sleepUntil || (DayTime.night(hour) && hours > 0.17f))
        if (asleep) { if (now >= save.sleepUntil) save = save.copy(sleepUntil = bedUntil()) }
        else save = save.copy(sleepUntil = 0L)
        val newDay = day != save.day
        save = save.copy(
            fullness = (save.fullness - hours.coerceAtLeast(0f) * 0.08f).coerceIn(0.15f, 1f),
            day = day,
            daysTogether = if (newDay) save.daysTogether + 1 else save.daysTogether,
            wishesToday = if (newDay) 0 else save.wishesToday
        )
    }

    fun close(now: Long) {
        save = save.copy(lastSeen = now, energy = energy)
    }

    fun tick(dt: Float, touching: Boolean) {
        quiet = if (touching) 0f else quiet + dt
        calm *= exp(-dt / if (touching) 30f else 5f)
        arousal *= exp(-dt / 3.2f)
        joy += (0.55f - joy) * (1f - exp(-dt / 45f))
        save = save.copy(fullness = (save.fullness - dt * 0.00010f).coerceAtLeast(0.12f))
        if (asleep) {
            energy = (energy + dt * 0.0006f).coerceAtMost(1f)
        } else {
            energy = (energy - dt * 0.00010f).coerceAtLeast(0.1f)
            if (hungry && wish != Wish.TREAT) wish = Wish.TREAT
            if (wish == null) {
                wishIn -= dt
                if (wishIn < 0f) wish = chooseWish()
            }
        }
    }

    private fun chooseWish(): Wish {
        val options = Wish.entries.filter { it != lastWish && (it != Wish.TREAT || save.fullness < 0.85f) }
        if (save.fullness < 0.3f && lastWish != Wish.TREAT) return Wish.TREAT
        return options[random.nextInt(options.size)]
    }

    /** Stroking for [distance] short-side fractions at [speed] fractions per second. */
    fun stroke(part: BodyPart, distance: Float, speed: Float, grain: Float): Feel {
        comfort()
        val gentle = speed < 1.5f
        val ticklish = part == tickleSpot && speed > 0.5f || speed > 2.6f
        arousal = (arousal + distance * (if (ticklish) 0.9f else 0.10f)).coerceAtMost(1.3f)
        val loved = part == lovedSpot && gentle
        calm = (calm + distance * when {
            ticklish -> -0.2f
            loved -> 0.42f
            gentle && grain > -0.4f -> 0.26f
            else -> 0.05f
        }).coerceIn(0f, 1f)
        joy = (joy + distance * if (loved) 0.10f else 0.05f).coerceAtMost(1f)
        gain(distance * if (loved) 1.3f else 0.7f)
        if (loved && calm > 0.45f) save = save.copy(foundLove = true)
        return when {
            arousal > 1.05f -> Feel.TOO_MUCH
            ticklish -> Feel.TICKLISH
            loved -> Feel.LOVED
            grain < -0.72f && !part.isHead -> Feel.RUFFLED
            else -> Feel.NICE
        }
    }

    fun tickled(part: BodyPart) {
        comfort()
        arousal = (arousal + 0.22f).coerceAtMost(1.3f)
        joy = (joy + 0.06f).coerceAtMost(1f)
        gain(0.8f)
        if (part == tickleSpot) save = save.copy(foundTickle = true)
    }

    fun coolDown() {
        arousal = 0.25f
    }

    fun poked() {
        comfort()
        joy = (joy + 0.03f).coerceAtMost(1f)
        gain(0.4f)
    }

    /** Returns true when this was the favourite. */
    fun eat(t: Treat): Boolean {
        comfort()
        val loved = t == lovedTreat
        joy = (joy + if (loved) 0.35f else 0.18f).coerceAtMost(1f)
        gain(if (loved) 6f else 3.5f)
        save = save.copy(
            fullness = (save.fullness + 0.22f).coerceAtMost(1f),
            treats = save.treats + 1,
            foundTreat = save.foundTreat || loved
        )
        return loved
    }

    val hungry get() = !asleep && save.fullness < 0.3f
    /** Tired out by playing, whatever the hour. */
    val spent get() = !asleep && energy < 0.22f
    val sleepy get() = spent || (!asleep && DayTime.night(hour))
    /** Slept enough to get up without being woken. */
    val rested get() = asleep && now >= save.sleepUntil

    /** Naps last 5 to 25 minutes; from the evening on it sleeps through. */
    private fun bedUntil(): Long = now + if (DayTime.night(hour) || DayTime.evening(hour))
        (DayTime.untilMorning(hour) * 3_600_000f).toLong() else ((5f + 20f * (1f - energy)) * 60_000f).toLong()

    /** Being left alone while the app is open. It only shows; it never costs bond. */
    val neglect: Neglect
        get() = when {
            asleep || quiet < 22f -> Neglect.NONE
            quiet < 45f -> Neglect.INVITING
            quiet < 75f -> Neglect.LONELY
            quiet < 110f -> Neglect.POUTING
            else -> Neglect.DOZING
        }

    fun noticed() {
        comfort()
    }

    val full get() = save.fullness > 0.97f

    fun played(points: Float) {
        comfort()
        joy = (joy + 0.08f).coerceAtMost(1f)
        energy = (energy - 0.005f).coerceAtLeast(0.1f)
        gain(points)
    }

    fun rally(n: Int) {
        if (n > save.bestRally) save = save.copy(bestRally = n)
    }

    fun popped(combo: Int) {
        if (combo > save.bestPop) save = save.copy(bestPop = combo)
    }

    fun hugged() {
        comfort()
        joy = 1f
        calm = (calm + 0.4f).coerceAtMost(1f)
        gain(4f)
        save = save.copy(hugs = save.hugs + 1)
    }

    /** Completes the current wish if it matches; returns true on success. */
    fun grant(w: Wish): Boolean {
        if (wish != w) return false
        lastWish = w
        wish = null
        wishIn = 16f + random.nextFloat() * 14f
        joy = 1f
        gain(9f)
        save = save.copy(wishesToday = save.wishesToday + 1)
        return true
    }

    fun skipWish() {
        lastWish = wish
        wish = null
        wishIn = 8f
    }

    val drowsy get() = !asleep && calm > 0.86f && arousal < 0.15f

    fun fallAsleep() {
        if (!asleep) save = save.copy(naps = save.naps + 1, sleepUntil = bedUntil())
        asleep = true
        wish = null
        wishIn = 14f
    }

    fun wake() {
        if (rested) energy = 1f
        asleep = false
        save = save.copy(sleepUntil = 0L)
        calm = 0.2f
        quiet = 0f
    }

    /** Ends the reunion once the user has made contact. */
    fun reunited(): Boolean {
        val was = missing > 0f
        missing = 0f
        if (was) { joy = 1f; gain(6f) }
        return was
    }

    private fun comfort() {
        quiet = 0f
    }

    private fun gain(points: Float) {
        save = save.copy(bond = save.bond + points)
    }

    val mood: Mood
        get() = when {
            asleep -> Mood.SLEEPING
            missing > 0f -> Mood.MISSING
            calm > 0.5f -> Mood.BLISS
            sleepy -> Mood.SLEEPY
            hungry -> Mood.HUNGRY
            neglect >= Neglect.LONELY -> Mood.LONELY
            arousal > 0.35f || joy > 0.85f -> Mood.PLAYFUL
            quiet > 25f -> Mood.CURIOUS
            else -> Mood.HAPPY
        }

    companion object {
        private val LEVELS = floatArrayOf(0f, 40f, 110f, 220f, 380f, 600f, 900f, 1300f)
        val TITLES = listOf("初次见面", "有点熟了", "小伙伴", "好朋友", "贴心搭子", "最喜欢你", "家人", "永远在一起")
        fun levelOf(bond: Float) = LEVELS.count { bond >= it }.coerceAtLeast(1)
    }
}
