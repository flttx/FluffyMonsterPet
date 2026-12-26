package com.fluffymonster.pet.play

import com.fluffymonster.pet.audio.PetVoice
import com.fluffymonster.pet.audio.Sound
import com.fluffymonster.pet.engine.Clip
import com.fluffymonster.pet.engine.PetStage
import com.fluffymonster.pet.engine.Prop
import com.fluffymonster.pet.engine.Toy
import com.fluffymonster.pet.touch.BodyPart
import com.fluffymonster.pet.touch.TouchController
import com.fluffymonster.pet.touch.TouchHit
import com.fluffymonster.pet.touch.TouchListener
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.hypot
import kotlin.math.sin
import kotlin.math.sqrt
import kotlin.random.Random

enum class Spark { HEART, STAR, NOTE, CRUMB, SLEEP, PUFF, RING }

data class PetUi(
    val mood: Mood = Mood.HAPPY,
    val level: Int = 1,
    val progress: Float = 0f,
    val wish: Wish? = null,
    val rally: Int = 0,
    val combo: Int = 0,
    val save: PetSave = PetSave(1),
    val scene: Int = 0,
    val dark: Boolean = false
)

class SceneLook(
    val zh: String, val level: Int, val top: FloatArray, val mid: FloatArray, val bottom: FloatArray,
    val tint: FloatArray, val glow: Float, val dark: Boolean = false
)

/** Decides how the pet answers. Reads the mind, listens to touch, writes intent into the rig and the stage. */
class PetDirector(
    private val stage: PetStage,
    private val mind: PetMind,
    private val voice: PetVoice,
    private val spark: (Spark, Float, Float, Int) -> Unit,
    private val toast: (String) -> Unit,
    private val onUi: (PetUi) -> Unit,
    /** Something worth a photo just happened. */
    private val moment: (String) -> Unit
) : TouchListener {
    companion object {
        const val TOY_Z = 0.36f
        private const val YAWN = 1.5f
        private const val DANCE = 3.2f
        private const val MORNING = 4.6f
        private val LAMP = floatArrayOf(0.74f, 0.66f, 0.62f)
        private const val CLOSE_UP = 0.95f
        private const val WALK = 0.34f
        private const val HOP = 0.8f
        private val BED = floatArrayOf(-0.40f, -0.21f, -0.78f)
        private val BED_SIDE = floatArrayOf(-0.32f, 0f, -0.04f)
        private val BOWL_SIDE = floatArrayOf(-0.14f, 0f, 0.06f)
        private val BOWL = floatArrayOf(-0.43f, 0.11f, 0.40f)
        private val RUG = floatArrayOf(0f, 0f, 0f)
        val SCENES = listOf(
            SceneLook("午后", 1, floatArrayOf(0.455f, 0.315f, 0.195f), floatArrayOf(0.79f, 0.635f, 0.47f), floatArrayOf(0.805f, 0.655f, 0.495f), floatArrayOf(1f, 1f, 1f), 1f),
            SceneLook("晨露", 2, floatArrayOf(0.25f, 0.44f, 0.42f), floatArrayOf(0.58f, 0.75f, 0.66f), floatArrayOf(0.74f, 0.80f, 0.68f), floatArrayOf(0.98f, 1.02f, 1.0f), 0.9f),
            SceneLook("晚霞", 3, floatArrayOf(0.30f, 0.13f, 0.24f), floatArrayOf(0.80f, 0.36f, 0.27f), floatArrayOf(0.78f, 0.45f, 0.32f), floatArrayOf(1.05f, 0.93f, 0.90f), 1.1f),
            SceneLook("星夜", 4, floatArrayOf(0.022f, 0.030f, 0.075f), floatArrayOf(0.075f, 0.085f, 0.18f), floatArrayOf(0.13f, 0.12f, 0.20f), floatArrayOf(1f, 1f, 1f), 0.5f, true)
        )
    }

    val touch = TouchController(stage::pick, this)
    private val rig get() = stage.rig

    private class Contact(val slot: Int, var hit: TouchHit, var smoothX: Float = 0f, var smoothY: Float = 0f, var speed: Float = 0f) {
        var ix = hit.x; var iy = hit.y; var iz = hit.z
        var held = false
        var age = 0f
    }

    private enum class Grip { BALL, FOOD, POP, PROP, PLANE }

    private val contacts = LinkedHashMap<Int, Contact>()
    private val grips = HashMap<Int, Grip>()
    private val ball = RallyBall()
    private val plane = PaperPlane()
    private var catches = 0
    private var moments = ArrayList<Pair<String, Float>>()
    private val gripV = FloatArray(2)
    private val p = FloatArray(3)
    private val s = FloatArray(2)
    private val light = FloatArray(3)

    private var treat: Treat? = null
    private var foodHeld = false
    private var foodVy = 0f
    private var foodAge = 0f
    private var foodNear = 0f
    private var eating = 0f

    private class Drift(val toy: Toy) { var vx = 0f; var vy = 0f; var vz = 0f; var age = 0f; var life = 6f; var phase = 0f; var size = 0.05f }

    private val bubbles = stage.bubbles.map(::Drift)
    private val crumbs = stage.crumbs.map(::Drift)
    var blowing = false
    private var blowClock = 0f
    private var combo = 0
    private var comboClock = 0f

    private var now = 0L
    private var t = 0f
    private var idleIn = 6f
    private var sulk = 0f
    private var sulkSide = 1f
    private var glance = 0f
    private var glanceX = 0f
    private var glanceY = 0f
    private var strokeClock = 0f
    private var strokeFeel = Feel.NICE
    private var strokePart: BodyPart? = null
    private var pawHeld = 0f
    private var eyesHeld = false
    private var hugTime = 0f
    private var giggleIn = 0f
    private var gustIn = 7f
    private var gust = 0f
    private var orbitRest = 0f
    private var snoreIn = 0f
    private var sparkIn = 0f
    private var nosePokes = 0
    private var flush = 0f
    private var introStep = -1
    private var left = Neglect.NONE
    private var needIn = 2f
    private var yawnTime = 0f
    private var waking = 0f
    private var tummy = 0f
    private var peek = 0f
    private var poutSide = 1f
    private var soloPlay = false

    private val stand = floatArrayOf(0f, 0f, 0f)
    private var hop = -1f
    private val hopFrom = FloatArray(3)
    private val hopTo = FloatArray(3)
    private var inBed = false
    private var bedtime = false
    private var walking = false
    private var stayIn = 0f
    private var greet = false
    private var stepSide = false
    private val chase = FloatArray(3)
    private var dancing = 0f
    private var beat = 0

    /** Keepsakes in the room that can be handed to the pet. */
    private class Plaything(val name: String, val prop: Prop, val radius: Float) {
        var held = false
        var loose = false
        var worn = 0f
        var vy = 0f
        var age = 0f
    }

    private val playthings = stage.props.filterKeys { it != "blanket" && it != "ball" }
        .map { (name, prop) -> Plaything(name, prop, if (name == "bunny") 0.10f else 0.05f) }
    private val blanket = stage.props.getValue("blanket")
    private val chestBall = stage.props.getValue("ball")
    private var lastUi: PetUi? = null
    private var uiClock = 0f
    private var saidLove = mind.save.foundLove
    private var saidTickle = mind.save.foundTickle
    private var saidTreat = mind.save.foundTreat
    private var lastLevel = mind.level
    var tiltX = 0f
    var tiltY = 0f
    /** -1 follows the time of day. */
    var scene = -1
        set(v) {
            field = v.coerceIn(-1, SCENES.size - 1)
        }

    init {
        snapScene()
        stage.bunting = Unlock.BUNTING.openAt(mind.level)
    }

    fun snapScene() = blendScene(1f, 1f)

    /** Coming back while it sleeps finds it already in bed. */
    fun arrive() {
        if (mind.asleep && !inBed) {
            BED.copyInto(stand); BED.copyInto(rig.place)
            hop = -1f; inBed = true; bedtime = false; greet = false
            rig.play(Clip.IDLE_CALM, 0.01f)
            rig.recline = 1f; rig.drowsy = 1f
            stage.grounded = 0f
            blanket.height = 1f
        }
        snapScene()
    }

    fun update(dt: Float, nowMs: Long) {
        now = nowMs
        t += dt
        touch.tick(nowMs)
        mind.tick(dt, contacts.isNotEmpty())
        intro()
        fingers(dt)
        if (!needs(dt) && !walking) idle(dt)
        roam(dt)
        toys(dt)
        express(dt)
        ambience(dt)
        announce()
        remember(dt)
        publish(dt)
        stage.update(dt)
    }

    private fun intro() {
        if (!rig.introPlaying) return
        val step = when {
            rig.clipTime < 0.45f -> -1
            rig.clipTime < 2.3f -> 0
            rig.clipTime < 4.75f -> 1 + ((rig.clipTime - 2.3f) / 0.43f).toInt()
            rig.clipTime < 5.0f -> 90
            else -> 100
        }
        if (step == introStep) return
        introStep = step
        when (step) {
            0 -> voice.play(Sound.CURIOUS, 0.8f)
            in 1..80 -> { voice.play(Sound.STEP, 0.6f); rig.bounce(0.05f) }
            100 -> { voice.play(Sound.HELLO); sparks(Spark.HEART, 3) }
        }
    }

    // ---- Touch ------------------------------------------------------------------------------------------------

    override fun onContact(id: Int, hit: TouchHit) {
        val slot = if (contacts.values.any { it.slot == 0 }) 1 else 0
        if (contacts.size >= 2) return
        contacts[id] = Contact(slot, hit)
        stage.touch.finger(slot, hit.x, hit.y, hit.z)
        stage.touch.dir.fill(0f, slot * 4, slot * 4 + 4)
        voice.buzz(8L, 40)
        if (rig.introPlaying) rig.play(Clip.IDLE_HAPPY, 0.5f)
        if (hit.part == BodyPart.EAR) rig.flickEar(hit.side, 1f)
        glance = 0f
    }

    override fun onRelease(id: Int) {
        val c = contacts.remove(id) ?: return
        if (stage.touch.dir[c.slot * 4 + 3] > 0.1f) stage.touch.imprint(c.slot)
        rig.ruffle(0f, 0.12f, 0.05f)
        strokePart = null
    }

    override fun onStroke(id: Int, hit: TouchHit, dx: Float, dy: Float, distance: Float, speed: Float, grain: Float) {
        val c = contacts[id] ?: return
        c.hit = hit
        val k = 0.35f
        c.smoothX += (dx / distance - c.smoothX) * k
        c.smoothY += (-dy / distance - c.smoothY) * k
        c.speed += (speed - c.speed) * k
        val i = c.slot * 4
        val dir = stage.touch.dir
        dir[i] = c.smoothX; dir[i + 1] = c.smoothY; dir[i + 2] = 0f
        dir[i + 3] = (dir[i + 3] + distance * 7f).coerceAtMost(1f)
        if (abs(hit.x - c.ix) + abs(hit.y - c.iy) + abs(hit.z - c.iz) > 0.075f) {
            stage.touch.imprint(c.slot)
            c.ix = hit.x; c.iy = hit.y; c.iz = hit.z
        }
        if (reunite()) return
        val feel = mind.stroke(hit.part, distance, speed, grain)
        strokeFeel = feel
        strokePart = hit.part
        strokeClock += distance
        if (hit.part == BodyPart.EAR) rig.flickEar(hit.side, distance * 5f * if (dx > 0) 1f else -1f)
        when (feel) {
            Feel.TOO_MUCH -> tooMuch(hit)
            Feel.TICKLISH -> giggle(hit)
            Feel.RUFFLED -> if (strokeClock > 0.5f) {
                strokeClock = 0f
                voice.play(Sound.HUFF, 0.7f)
                rig.requestBlink()
                rig.ruffle(0f, 0.2f, 0f)
            }
            else -> if (strokeClock > if (feel == Feel.LOVED) 0.75f else 1.3f) {
                strokeClock = 0f
                spark(Spark.HEART, hit)
                if (Random.nextFloat() < 0.45f) voice.play(Sound.COO, 0.45f)
            }
        }
        if (mind.calm > 0.42f) when (hit.part) {
            BodyPart.CHIN -> grant(Wish.PET_CHIN)
            BodyPart.EAR -> grant(Wish.PET_EAR)
            BodyPart.CROWN, BodyPart.FOREHEAD -> grant(Wish.PET_CROWN)
            else -> Unit
        }
    }

    override fun onScratch(hit: TouchHit, x: Float, y: Float) {
        if (mind.asleep) return
        mind.tickled(hit.part)
        if (mind.arousal > 1.05f) tooMuch(hit) else giggle(hit)
    }

    override fun onTap(hit: TouchHit, x: Float, y: Float, count: Int) {
        ring(x, y)
        if (mind.asleep) {
            wake()
            return
        }
        if (reunite()) return
        if (sulk > 0f) {
            voice.play(Sound.HUFF, 0.6f)
            return
        }
        mind.poked()
        if (count >= 5) {
            startSulk(hit)
            return
        }
        if (count == 2 && (hit.part == BodyPart.CROWN || hit.part == BodyPart.FOREHEAD) && dance()) return
        when (hit.part) {
            BodyPart.NOSE -> {
                nosePokes++
                rig.bounce(0.05f)
                rig.requestBlink()
                if (nosePokes % 3 == 0) sneeze() else voice.play(Sound.SQUEAK, 0.8f)
            }
            BodyPart.EYES -> { rig.requestBlink(); voice.play(Sound.CURIOUS, 0.5f) }
            BodyPart.CHEEK -> { flush = 1f; rig.bounce(0.04f); voice.play(Sound.COO); spark(Spark.HEART, hit) }
            BodyPart.EAR -> { rig.flickEar(hit.side, 2.2f); voice.play(Sound.CURIOUS, 0.5f) }
            BodyPart.HORN -> { voice.play(Sound.BOING, 0.8f, 1.5f); rig.bounce(0.05f); spark(Spark.STAR, hit) }
            BodyPart.CROWN, BodyPart.FOREHEAD, BodyPart.CHIN -> { rig.bounce(0.09f); voice.play(Sound.COO, 0.7f); spark(Spark.HEART, hit) }
            BodyPart.PAW, BodyPart.ARM -> {
                rig.play(Clip.WAVE)
                voice.play(Sound.HELLO)
                spark(Spark.STAR, hit)
            }
            BodyPart.BELLY, BodyPart.BODY, BodyPart.FOOT -> {
                rig.bounce(0.11f)
                voice.play(Sound.BOING, 0.5f, 1.2f)
                if (hit.part == mind.tickleSpot) { mind.tickled(hit.part); giggle(hit) } else voice.play(Sound.SQUEAK, 0.6f)
            }
        }
    }

    override fun onHold(id: Int, hit: TouchHit) {
        contacts[id]?.held = true
        if (mind.asleep || reunite()) return
        when (hit.part) {
            BodyPart.PAW, BodyPart.ARM -> { pawHeld = 0.001f; voice.play(Sound.COO, 0.6f) }
            BodyPart.EYES -> { eyesHeld = true; voice.play(Sound.CURIOUS, 0.5f, 0.9f) }
            BodyPart.BELLY -> voice.play(Sound.SIGH, 0.5f)
            else -> Unit
        }
    }

    override fun onHoldEnd(part: BodyPart, seconds: Float) {
        if (pawHeld > 0f) pawHeld = 0f
        if (eyesHeld) {
            eyesHeld = false
            if (seconds > 0.7f) {
                rig.play(Clip.SURPRISE, 0.12f)
                voice.play(Sound.SQUEAK)
                giggleIn = 0.55f
                mind.played(1.5f)
                sparks(Spark.STAR, 4)
                grant(Wish.PEEKABOO)
            }
        }
    }

    override fun onHug(left: BodyPart, right: BodyPart) {
        if (mind.asleep || hugTime > 0f) return
        hugTime = 2.4f
        sulk = 0f
        reunite()
        mind.hugged()
        remember("hug", 0.9f)
        flush = 1f
        rig.play(Clip.PET, 0.3f, restart = true)
        rig.bounce(0.08f)
        voice.play(Sound.COO)
        voice.buzz(40L, 90)
        sparks(Spark.HEART, 7)
        grant(Wish.HUG)
    }

    override fun onOrbit(dx: Float) {
        stage.orbit = (stage.orbit - dx * 1.4f).coerceIn(-0.45f, 0.45f)
        orbitRest = 0f
    }

    override fun onPinch(scale: Float) {
        stage.zoomAbout((stage.zoom * scale).coerceIn(PetStage.REST_ZOOM, 1.7f), rig.head[0], rig.head[1] - 0.15f)
        orbitRest = 0f
    }

    override fun onBackgroundTap(x: Float, y: Float) {
        ring(x, y)
        stage.unproject(x, y, PetStage.CLOCK[2], p)
        if (hypot(p[0] - PetStage.CLOCK[0], p[1] - PetStage.CLOCK[1]) < PetStage.CLOCK_RADIUS * 1.4f) {
            val minutes = (mind.hour * 60f).toInt()
            toast("现在是${DayTime.words(minutes / 60, minutes % 60)}")
        }
        stage.unproject(x, y, 1.0f, p)
        lookAside(p[0], p[1], 1.6f)
        if (mind.asleep) return
        rig.flickEar(if (p[0] < 0) -1 else 1, 1.4f)
        if (Random.nextFloat() < 0.4f) voice.play(Sound.CURIOUS, 0.4f)
    }

    private fun giggle(hit: TouchHit) {
        if (rig.clip == Clip.TICKLE && rig.clipTime < 1.2f) return
        rig.play(Clip.TICKLE, 0.16f, restart = true)
        voice.play(Sound.GIGGLE)
        voice.buzz(26L, 90)
        spark(Spark.STAR, hit)
        flush = 0.8f
        if (hit.part == mind.tickleSpot) mind.tickled(hit.part)
    }

    private fun tooMuch(hit: TouchHit) {
        mind.coolDown()
        rig.play(Clip.SURPRISE, 0.14f, restart = true)
        rig.ruffle(0.5f * hit.side, 0.3f, 0f)
        voice.play(Sound.SQUEAK)
        giggleIn = 0.7f
        toast("哈哈哈，让我喘口气～")
    }

    private fun startSulk(hit: TouchHit) {
        sulk = 5f
        sulkSide = -hit.side.toFloat()
        voice.play(Sound.HUFF)
        rig.bounce(-0.05f)
        toast("哼，轻轻摸我才理你")
    }

    private fun sneeze() {
        voice.play(Sound.SNEEZE)
        rig.play(Clip.SURPRISE, 0.12f, restart = true)
        rig.ruffle(0f, 0.35f, 0.3f)
        project(rig.mouth[0], rig.mouth[1], rig.mouth[2])
        spark(Spark.PUFF, s[0], s[1], 5)
    }

    private fun reunite(): Boolean {
        waking = 0f
        val waited = left
        left = Neglect.NONE
        if (!mind.reunited()) return waited >= Neglect.LONELY && forgive(waited)
        rig.play(Clip.COMFORT, 0.35f)
        voice.play(Sound.WHIMPER, 0.7f)
        giggleIn = 1.6f
        sparks(Spark.HEART, 8)
        toast(if (mind.morning) "早安！我一直在等你" else "你回来啦！我一直在等你")
        return true
    }

    private fun forgive(waited: Neglect): Boolean {
        mind.noticed()
        rig.play(Clip.COMFORT, 0.35f)
        voice.play(Sound.COO)
        giggleIn = 1.8f
        sparks(Spark.HEART, 5)
        toast(if (waited == Neglect.LONELY) "你终于理我啦" else "好吧，原谅你了")
        return true
    }

    /** Two full turns with a hop on every beat. */
    private fun dance(): Boolean {
        if (!Unlock.DANCE.openAt(mind.level) || dancing > 0f || inBed || hop >= 0f || walking || rig.busy) return false
        dancing = DANCE
        beat = 0
        mind.played(1.5f)
        return true
    }

    private fun yawn() {
        yawnTime = YAWN
        voice.play(Sound.YAWN, 0.8f)
    }

    /** Woken early it just yawns; after a full sleep it goes through the whole morning routine. */
    private fun wake() {
        val rested = mind.rested
        val night = DayTime.night(mind.hour)
        mind.wake()
        left = Neglect.NONE
        yawn()
        rig.bounce(-0.07f)
        bedtime = false
        greet = rested
        stayIn = if (rested) MORNING - 1.0f else 1.4f
        if (rested) waking = MORNING
        else toast(if (night) "唔…这么晚还来看我呀" else "唔…你来啦")
    }

    /** Yawn, long stretch, shake the fur out, then say good morning. */
    private fun morning(dt: Float) {
        val before = waking
        waking -= dt
        fun at(mark: Float) = before > mark && waking <= mark
        if (at(3.2f)) { voice.play(Sound.SIGH, 0.6f); rig.bounce(-0.16f) }
        if (at(1.7f)) { rig.ruffle(0.8f, 0.4f, 0f); rig.flickEar(1, 2.4f); rig.flickEar(-1, 2.4f); voice.play(Sound.WHOOSH, 0.5f) }
    }

    /** Body needs and being left alone. Returns true while one of them owns the pet's behaviour. */
    private fun needs(dt: Float): Boolean {
        if (yawnTime > 0f) yawnTime -= dt
        if (tummy > 0f) tummy -= dt
        if (peek > 0f) peek -= dt
        if (waking > 0f) { morning(dt); return true }
        if (bedtime || greet || (inBed && !mind.asleep)) return true
        needIn -= dt
        if (mind.asleep) {
            left = Neglect.NONE
            if (needIn < 0f) { needIn = 5f + Random.nextFloat() * 5f; rig.flickEar(if (Random.nextBoolean()) 1 else -1, 1.3f) }
            return true
        }
        if (contacts.isNotEmpty() || rig.introPlaying || treat != null || eating > 0f || blowing || sulk > 0f || mind.missing > 0f) return false
        if (ball.active && !soloPlay) return false

        if (mind.sleepy) {
            left = Neglect.NONE
            if (mind.quiet > (if (mind.spent) 13f else 30f) && yawnTime <= 0f) { nod(); return true }
            if (needIn < 0f) { needIn = if (mind.spent) 5.5f else 14f; yawn() }
            return true
        }
        val stage = mind.neglect
        if (stage != left) {
            left = stage
            needIn = 5f
            when (stage) {
                Neglect.NONE -> Unit
                Neglect.INVITING -> if (mind.hungry) voice.play(Sound.WHIMPER, 0.5f) else invite()
                Neglect.LONELY -> { ball.vanish(); soloPlay = false; voice.play(Sound.WHIMPER, 0.7f) }
                Neglect.POUTING -> { poutSide = if (Random.nextBoolean()) 1f else -1f; voice.play(Sound.HUFF); rig.bounce(-0.05f) }
                Neglect.DOZING -> { voice.play(Sound.SIGH, 0.7f); nod() }
            }
            return true
        }
        if (needIn < 0f) when {
            stage == Neglect.POUTING -> { needIn = 5f + Random.nextFloat() * 2f; peek = 1.3f; rig.flickEar(poutSide.toInt(), 1.2f) }
            mind.hungry -> {
                needIn = 6f + Random.nextFloat() * 2f
                tummy = 2.6f
                voice.play(Sound.GROWL, 0.9f)
                rig.bounce(0.05f)
            }
            stage == Neglect.LONELY -> { needIn = 8f; voice.play(Sound.WHIMPER, 0.5f); rig.requestBlink() }
        }
        return mind.hungry || stage >= Neglect.LONELY
    }

    private fun nod() {
        bedtime = true
        yawn()
        toast("困了，要去床上睡觉啦")
    }

    /** Walks, hops into bed and out again. Petting holds the pet where it is. */
    private fun roam(dt: Float) {
        if (stayIn > 0f) stayIn -= dt
        val touched = contacts.isNotEmpty()
        if (touched && !inBed) bedtime = false
        if (rig.introPlaying) { stand.fill(0f); greet = false }
        val toBed = bedtime || (mind.asleep && !touched)
        val hungry = mind.hungry && !toBed && treat == null && eating <= 0f && mind.missing <= 0f && left != Neglect.POUTING
        walking = false
        when {
            hop >= 0f -> {
                hop += dt / HOP
                val u = hop.coerceAtMost(1f)
                for (i in 0..2) stand[i] = hopFrom[i] + (hopTo[i] - hopFrom[i]) * u
                stand[1] += 4f * 0.40f * u * (1f - u)
                if (hop >= 1f) {
                    hop = -1f
                    inBed = hopTo[1] < 0f
                    voice.play(Sound.STEP, 0.8f)
                    rig.bounce(0.16f)
                    rig.ruffle(0f, 0.4f, 0.1f)
                    if (inBed) { stand[0] = BED[0]; stand[1] = BED[1]; stand[2] = BED[2] }
                }
            }
            rig.introPlaying || touched || dancing > 0f || stayIn > 0f || sulk > 0f || (rig.busy && !toBed) -> Unit
            inBed -> if (toBed) settleInBed() else leap(BED_SIDE)
            toBed -> if (walkTo(BED_SIDE, dt)) leap(BED)
            plane.wanted -> {
                chase[0] = plane.goal[0]; chase[2] = plane.goal[2] - 0.30f
                if (walkTo(chase, dt, 1.5f) && plane.catchable) catchPlane()
            }
            plane.state == PaperPlane.State.CARRIED -> Unit
            hungry -> walkTo(BOWL_SIDE, dt)
            else -> if (walkTo(RUG, dt) && greet) {
                greet = false
                rig.play(Clip.WAVE, 0.3f)
                voice.play(Sound.HELLO)
                sparks(Spark.STAR, 4)
                toast(if (mind.hour in 5f..11f) "睡饱啦，早安！" else "睡饱啦！")
            }
        }
        val k = 1f - exp(-9f * dt)
        if (dancing > 0f) {
            dancing = (dancing - dt).coerceAtLeast(0f)
            val u = 1f - dancing / DANCE
            rig.facing = if (dancing > 0f) 720f * u * u * (3f - 2f * u) else 0f
            stand[1] = 0.05f * kotlin.math.abs(sin(u * 8f * PI.toFloat()))
            if (dancing <= 0f) stand[1] = 0f
            if ((u * 8f).toInt() > beat) {
                beat++
                rig.bounce(0.08f)
                voice.play(if (beat % 2 == 0) Sound.STEP else Sound.SQUEAK, 0.5f, 1f + beat * 0.04f)
                sparks(Spark.NOTE, 2)
                if (beat == 4) remember("dance", 0f)
            }
        } else if (!walking) rig.facing *= exp(-6f * dt)
        rig.stride += ((if (walking) 1f else 0f) - rig.stride) * k
        val tucked = if (inBed) 1f else 0f
        rig.recline += ((if (inBed && mind.asleep) 1f else 0f) - rig.recline) * (1f - exp(-2f * dt))
        stand.copyInto(rig.place)
        stage.grounded += ((if (inBed || hop >= 0f) 0f else 1f) - stage.grounded) * k
        blanket.height += ((0.42f + 0.58f * tucked) - blanket.height) * (1f - exp(-7f * dt))
    }

    private fun settleInBed() {
        if (!bedtime) return
        bedtime = false
        snoreIn = 2f
        mind.fallAsleep()
        voice.play(Sound.SIGH, 0.6f)
    }

    private fun leap(to: FloatArray) {
        stand.copyInto(hopFrom)
        to.copyInto(hopTo)
        hop = 0f
        inBed = false
        rig.bounce(-0.12f)
        voice.play(Sound.WHOOSH, 0.4f)
    }

    /** Returns true once there. */
    private fun walkTo(to: FloatArray, dt: Float, hurry: Float = 1f): Boolean {
        val dx = to[0] - stand[0]; val dz = to[2] - stand[2]
        val d = hypot(dx, dz)
        if (d < 0.012f) return true
        walking = true
        val speed = WALK * hurry * if (mind.asleep || mind.sleepy) 0.7f else 1f
        val go = (speed * dt).coerceAtMost(d)
        stand[0] += dx / d * go; stand[1] = 0f; stand[2] += dz / d * go
        val heading = Math.toDegrees(kotlin.math.atan2(dx, dz + 0.0001f).toDouble()).toFloat().coerceIn(-115f, 115f)
        rig.facing += (heading - rig.facing) * (1f - exp(-7f * dt))
        rig.steps += dt * speed * 27f
        val side = sin(rig.steps) > 0f
        if (side != stepSide) { stepSide = side; voice.play(Sound.STEP, 0.45f) }
        return false
    }

    /** Starts a game by itself; the ball can be grabbed at any moment. */
    private fun invite() {
        if (ball.active || plane.state != PaperPlane.State.AWAY) return
        soloPlay = true
        ball.spawn(0.24f, 0.30f)
        ball.release(0f, 0f, rig.head[0], rig.head[1])
        voice.play(Sound.HELLO, 0.7f)
        toast("它自己玩起了球，想和你一起")
    }

    private fun grant(w: Wish) {
        if (!mind.grant(w)) return
        voice.play(Sound.CHIME, 0.8f)
        voice.buzz(35L, 110)
        sparks(Spark.HEART, 6)
        sparks(Spark.STAR, 5)
        giggleIn = 0.25f
        toast("心愿达成！亲密 +9")
    }

    // ---- Per-frame layers -------------------------------------------------------------------------------------

    private fun fingers(dt: Float) {
        val f = stage.touch
        for (slot in 0..1) {
            val c = contacts.values.firstOrNull { it.slot == slot }
            val i = slot * 4
            if (c != null) {
                f.finger(slot, c.hit.x, c.hit.y, c.hit.z)
                val soft = when (c.hit.part) {
                    BodyPart.BELLY -> 0.034f
                    BodyPart.CHEEK, BodyPart.BODY -> 0.020f
                    BodyPart.HORN -> 0f
                    BodyPart.EYES, BodyPart.NOSE -> 0.004f
                    else -> 0.011f
                }
                val depth = soft * if (c.speed > 0.25f) 0.55f else 1f
                f.pos[i + 3] += (depth - f.pos[i + 3]) * (1f - exp(-18f * dt))
                f.dir[i + 3] *= exp(-1.6f * dt)
                c.speed *= exp(-6f * dt)
            } else {
                f.pos[i + 3] *= exp(-13f * dt)
                f.dir[i + 3] *= exp(-5f * dt)
            }
        }
    }

    private fun express(dt: Float) {
        val c = contacts.values.firstOrNull()
        val part = c?.hit?.part
        val side = c?.hit?.side?.toFloat() ?: 0f
        val sleep = mind.asleep
        val calm = mind.calm
        sulk = (sulk - dt).coerceAtLeast(0f)
        if (sulk > 0f && calm > 0.25f) { sulk = 0f; voice.play(Sound.COO); sparks(Spark.HEART, 3) }
        if (hugTime > 0f) hugTime -= dt
        if (giggleIn > 0f) {
            giggleIn -= dt
            if (giggleIn <= 0f) { voice.play(Sound.GIGGLE); rig.play(Clip.TICKLE, 0.3f) }
        }
        flush *= exp(-0.7f * dt)

        val pouting = c == null && left == Neglect.POUTING && peek <= 0f
        val lonely = c == null && left >= Neglect.LONELY
        val hungry = c == null && mind.hungry && foodNear < 0.05f
        // Yawns and stretches swell and settle rather than switching on.
        val yawning = if (yawnTime > 0f) sin(PI.toFloat() * yawnTime / YAWN) else 0f
        val stretching = if (waking in 1.7f..3.4f) sin(PI.toFloat() * (waking - 1.7f) / 1.7f) else 0f

        // Nuzzle: the head pushes back into the hand, which is what makes petting feel reciprocated.
        val melt = 0.55f + 0.45f * calm
        rig.nuzzleRoll = when {
            sulk > 0f -> 4f * sulkSide
            pouting -> 5f * poutSide
            part == BodyPart.CHEEK || part == BodyPart.EAR -> -13f * side * melt
            part == BodyPart.CHIN -> 5f * sin(t * 1.3f)
            part == BodyPart.CROWN || part == BodyPart.FOREHEAD -> 5f * sin(t * 1.7f) * calm
            else -> 0f
        }
        rig.nuzzlePitch = when (part) {
            BodyPart.CHIN -> -15f * melt
            BodyPart.CROWN -> 9f * melt
            BodyPart.FOREHEAD -> 6f * melt
            else -> if (tummy > 0f) 15f else if (pouting) 9f else if (mind.sleepy) 7f + 9f * sin(t * 1.1f).coerceAtLeast(0f) else 0f
        }
        rig.nuzzleYaw = if (sulk > 0f) 30f * sulkSide else if (pouting) 34f * poutSide else if (part == BodyPart.CHEEK) -7f * side else 0f
        rig.bodyLeanX = when (part) {
            BodyPart.BODY, BodyPart.ARM -> -4f * side
            BodyPart.EAR, BodyPart.CHEEK -> -2.5f * side
            else -> 0f
        } + if (ball.active && !ball.held) -(ball.x * 16f).coerceIn(-6f, 6f) else 0f

        rig.earPull[0] = if (part == BodyPart.EAR && side > 0) -10f else if (calm > 0.4f) -9f * calm else 0f
        rig.earPull[1] = if (part == BodyPart.EAR && side < 0) -10f else if (calm > 0.4f) -9f * calm else 0f

        if (pawHeld > 0f && c != null) {
            pawHeld += dt
            rig.pawLift[0] = if (side > 0) 1f else 0f
            rig.pawLift[1] = if (side < 0) 1f else 0f
            if (pawHeld > 1.3f) grant(Wish.HOLD_PAW)
            if ((pawHeld % 1f) < dt) { voice.buzz(24L, 60); if (pawHeld > 0.5f) spark(Spark.HEART, c.hit) }
        } else {
            pawHeld = 0f
            rig.pawLift.fill(stretching)
            rig.embrace = if (plane.state == PaperPlane.State.CARRIED || playthings.any { it.name == "bunny" && it.worn > 0f }) 1f else 0f
        }

        val near = foodNear
        val stroking = c != null && strokePart != null && part?.isHead == true
        rig.lidTarget = when {
            sleep || eyesHeld -> 1f
            yawning > 0f || stretching > 0f -> maxOf(yawning, stretching)
            sulk > 0f -> 0.42f
            stroking && strokeFeel == Feel.LOVED -> 0.55f + 0.45f * calm
            stroking -> 0.25f + 0.75f * calm
            calm > 0.5f -> 0.35f * calm
            mind.sleepy || bedtime -> 0.60f + 0.25f * sin(t * 1.1f).coerceAtLeast(0f)
            pouting -> 0.35f
            else -> 0f
        }
        rig.drowsy += ((if (sleep) 1f else 0f) - rig.drowsy) * (1f - exp(-1.4f * dt))
        rig.breathRate = if (sleep) 0.55f else 1f - 0.3f * calm + 0.7f * mind.arousal
        rig.smile = maxOf(calm, mind.joy * 0.7f, if (pawHeld > 0f) 0.9f else 0f) * if (sulk > 0f || lonely || hungry) 0f else 1f
        rig.brow = if (near > 0.2f || pawHeld > 0f) 0.8f else 0.35f * mind.joy
        rig.puff = if (sulk > 0f || pouting) 1f else if (eating > 0f) 0.5f + 0.5f * sin(t * 20f) else 0.3f * calm
        rig.mouthOpen = if (eating > 0f) 0f else maxOf(if (near > 0.05f) near else 0f, yawning * 0.95f)
        rig.sadFace = if (c != null) 0f else if (mind.missing > 0f || left == Neglect.LONELY) 0.7f else if (hungry) 0.6f else 0f
        rig.tremble = calm * if (c != null) 0.9f else 0.35f
        rig.wag = (0.15f + 0.55f * mind.joy + 0.5f * mind.arousal + near * 0.4f).coerceAtMost(1f) * if (sleep) 0.1f else 1f
        rig.idle = when {
            sleep || mind.sleepy -> Clip.IDLE_CALM
            mind.missing > 0f || left == Neglect.LONELY -> Clip.IDLE_LONELY
            pouting || hungry -> Clip.IDLE_CALM
            c != null && calm > 0.2f -> Clip.IDLE_CALM
            else -> Clip.IDLE_HAPPY
        }
        gaze(dt, c)

        val level = if (sulk > 0f) 0f else if (sleep) 0.14f else if (c != null) (calm * 1.1f).coerceAtMost(1f) else calm * 0.5f
        voice.purr(level, dt)
        if (c != null && calm > 0.15f) voice.purrHaptic(level, now)

        if (mind.drowsy && c != null) {
            snoreIn = 2f
            mind.fallAsleep()
            voice.play(Sound.YAWN, 0.7f)
            toast("在你手心里睡着了…")
        }
        if (sleep) {
            snoreIn -= dt
            if (snoreIn < 0f) {
                snoreIn = 3.4f
                voice.play(Sound.SNORE, 0.35f)
                remember("nap", 0.5f)
                project(rig.head[0] + 0.16f, rig.head[1] + 0.16f, rig.head[2] + 0.1f)
                spark(Spark.SLEEP, s[0], s[1], 1)
            }
            if (mind.rested) wake()
        }

        val k = 1f - exp(-6f * dt)
        val wantPupil = when {
            near > 0f || ball.active -> 1.17f
            pawHeld > 0f || mind.missing > 0f -> 1.18f
            sulk > 0f -> 0.84f
            else -> 1f + 0.10f * mind.joy + 0.014f * sin(t * 2.1f)
        }
        stage.pupil += (wantPupil - stage.pupil) * k
        stage.sparkle += ((if (mind.joy > 0.8f || near > 0f) 0.9f else 0.15f) - stage.sparkle) * k * 0.5f
        stage.wet += ((if (mind.missing > 0f) 1f else if (lonely) 0.7f else 0f) - stage.wet) * k * 0.4f
        stage.blush += ((0.3f + 0.35f * calm + 0.45f * flush) - stage.blush) * k
    }

    private fun gaze(dt: Float, c: Contact?) {
        if (glance > 0f) glance -= dt
        val bubble = bubbles.filter { it.toy.visible }.minByOrNull { hypot(it.toy.x - rig.head[0], it.toy.y - rig.head[1]) }
        when {
            sulk > 0f -> look(sulkSide * 1.6f, 0.4f, 1.2f)
            c == null && plaything() != null -> plaything()!!.prop.at.let { look(it[0], it[1], it[2] + 0.4f) }
            c == null && tummy > 0f -> look(rig.place[0], 0.22f, 0.7f)
            c == null && mind.hungry && !walking && left != Neglect.POUTING && sin(t * 0.9f) > 0f -> look(BOWL[0], BOWL[1], BOWL[2] + 0.25f)
            c == null && left == Neglect.POUTING && peek <= 0f -> look(poutSide * 1.6f, 0.3f, 1.0f)
            treat != null && eating <= 0f -> look(stage.food.x, stage.food.y, 0.75f)
            plane.state != PaperPlane.State.AWAY && plane.state != PaperPlane.State.LANDED -> look(plane.at[0], plane.at[1], plane.at[2] + 0.4f)
            ball.active && ball.idle < 6f -> look(ball.x, ball.y, 0.80f)
            c != null && !c.hit.part.isHead -> look(c.hit.x * 1.3f, c.hit.y, c.hit.z + 0.35f)
            bubble != null -> look(bubble.toy.x, bubble.toy.y, bubble.toy.z + 0.4f)
            glance > 0f -> look(glanceX, glanceY, 1.0f)
            else -> look(sin(stage.orbit) * 2.8f + tiltX * 0.5f, 0.66f, cos(stage.orbit) * 2.8f)
        }
        rig.lookWeight = if (c?.hit?.part?.isHead == true) 0.25f else 1f
    }

    private fun look(x: Float, y: Float, z: Float) {
        rig.lookX = x; rig.lookY = y; rig.lookZ = z
    }

    private fun lookAside(x: Float, y: Float, seconds: Float) {
        glanceX = x; glanceY = y; glance = seconds
    }

    private fun idle(dt: Float) {
        if (contacts.isNotEmpty() || rig.busy || mind.asleep || treat != null || ball.active || plane.wanted || plane.state == PaperPlane.State.CARRIED || sulk > 0f) return
        idleIn -= dt
        if (idleIn > 0f) return
        idleIn = 4.5f + Random.nextFloat() * 6f
        when (Random.nextInt(9)) {
            0 -> { rig.flickEar(1, 1.6f); rig.flickEar(-1, 1.6f) }
            1 -> rig.flickEar(if (Random.nextBoolean()) 1 else -1, 2.4f)
            2, 3 -> lookAside((Random.nextFloat() - 0.5f) * 2.4f, 0.5f + Random.nextFloat() * 0.8f, 1.4f)
            4 -> { rig.play(Clip.WAVE, 0.35f); voice.play(Sound.HELLO, 0.6f) }
            5 -> { lookAside(0f, 0.12f, 1.2f); voice.play(Sound.CURIOUS, 0.4f) }
            6 -> if (mind.energy < 0.4f || DayTime.evening(mind.hour)) yawn() else { rig.bounce(0.10f); voice.play(Sound.COO, 0.5f) }
            7 -> { rig.ruffle(0.4f, 0.2f, 0f); gust = 0.012f }
            else -> rig.requestBlink()
        }
    }

    private fun ambience(dt: Float) {
        gustIn -= dt
        if (gustIn < 0f) { gustIn = 6f + Random.nextFloat() * 9f; gust = maxOf(gust, 0.006f + Random.nextFloat() * 0.005f) }
        gust *= exp(-0.8f * dt)
        val a = sin(t * 0.23f) * 0.6f
        stage.windX = cos(a); stage.windZ = sin(a)
        stage.windStrength = 0.0042f + gust
        orbitRest += dt
        if (orbitRest > 2.2f) stage.orbit *= exp(-1.6f * dt)
        val hand = contacts.values.firstOrNull()
        if (hand != null) {
            // Lean in while petting, but let quick taps pass without moving the picture.
            hand.age += dt
            orbitRest = minOf(orbitRest, 0.8f)
            if (hand.age > 0.35f && !inBed && stage.zoom < CLOSE_UP)
                stage.zoomAbout(stage.zoom + (CLOSE_UP - stage.zoom) * (1f - exp(-1.5f * dt)), hand.hit.x, hand.hit.y)
        } else if (orbitRest > 2.2f) {
            val k = 1f - exp(-1.3f * dt)
            val bed = if (inBed) 1f else 0f
            stage.zoomAbout(stage.zoom + (PetStage.REST_ZOOM + 0.03f * bed - stage.zoom) * k, stage.focusX, stage.focusY)
            stage.focusX += (rig.place[0] * 0.65f - stage.focusX) * k
            stage.focusY += (PetStage.REST_Y - 0.02f * bed - stage.focusY) * k
        }
        stage.parallaxX += (tiltX - stage.parallaxX) * (1f - exp(-4f * dt))
        stage.parallaxY += (tiltY - stage.parallaxY) * (1f - exp(-4f * dt))
        (1f - exp(-2.2f * dt)).let { blendScene(it, it * 0.6f) }
    }

    private fun blendScene(k: Float, lampK: Float) {
        val look = SCENES.getOrNull(scene)
        var dark = if (look == null) DayTime.sky(mind.hour, light) else { look.tint.copyInto(light); if (look.dark) 1f else 0f }
        // A daytime nap draws the light down without turning the window to night.
        val nap = if (inBed && mind.asleep) (1f - dark) * 0.22f else 0f
        dark = maxOf(dark, nap)
        stage.dusk += (dark - stage.dusk) * lampK
        for (i in 0..2) {
            stage.roomTint[i] += (light[i] * (1f - nap) - stage.roomTint[i]) * k
            stage.moodTint[i] = stage.roomTint[i] * (1f + (LAMP[i] - 1f) * stage.dusk)
        }
    }

    // ---- Toys -------------------------------------------------------------------------------------------------

    /** Reaching for a toy counts as attention. */
    private fun attend() {
        mind.noticed()
        left = Neglect.NONE
        waking = 0f
        stayIn = 0f
        greet = false
        bedtime = false
        soloPlay = false
    }

    fun takeTreat(kind: Treat, x: Float, y: Float) {
        if (mind.asleep) wake()
        attend()
        treat = kind
        foodHeld = true
        foodAge = 0f
        val argb = kind.color
        fun lin(shift: Int) = (((argb shr shift) and 255) / 255f).let { it * it }
        stage.food.material?.setParameter("tint", lin(16), lin(8), lin(0))
        moveTreat(x, y)
        voice.play(Sound.CURIOUS, 0.6f, 1.15f)
    }

    fun moveTreat(x: Float, y: Float) {
        stage.unproject(x, y - stage.viewHeight * 0.035f, TOY_Z, p)
        stage.food.x = p[0]; stage.food.y = p[1].coerceAtLeast(0.05f); stage.food.z = TOY_Z
    }

    fun dropTreat() {
        foodHeld = false
        foodVy = 0f
        if (treat != null && mouthDistance() < 0.17f) eat()
    }

    private fun mouthDistance() = hypot(stage.food.x - rig.mouth[0], stage.food.y - rig.mouth[1])

    private fun eat() {
        val kind = treat ?: return
        treat = null
        foodHeld = false
        eating = 1.5f
        val loved = mind.eat(kind)
        rig.play(Clip.CHOMP, 0.10f, restart = true)
        voice.play(Sound.CHEW)
        voice.buzz(30L, 120)
        val argb = kind.color
        stage.crumbs.first().material?.setParameter(
            "tint", (((argb shr 16) and 255) / 255f), (((argb shr 8) and 255) / 255f) * 0.8f, ((argb and 255) / 255f) * 0.7f
        )
        for (d in crumbs) {
            d.toy.visible = true
            d.toy.x = rig.mouth[0] + (Random.nextFloat() - 0.5f) * 0.05f
            d.toy.y = rig.mouth[1]; d.toy.z = rig.mouth[2] + 0.05f
            d.vx = (Random.nextFloat() - 0.5f) * 0.5f; d.vy = 0.15f + Random.nextFloat() * 0.45f; d.vz = 0.1f + Random.nextFloat() * 0.2f
            d.age = -Random.nextFloat() * 0.7f; d.life = 1.0f; d.size = 0.005f + Random.nextFloat() * 0.007f
        }
        sparks(if (loved) Spark.HEART else Spark.STAR, if (loved) 7 else 3)
        if (loved) giggleIn = 1.7f
        grant(Wish.TREAT)
        if (mind.full) toast("嗝～ 吃饱饱啦")
    }

    fun takeBall(x: Float, y: Float) {
        if (mind.asleep) wake()
        attend()
        stage.unproject(x, y, TOY_Z, p)
        ball.spawn(p[0], p[1])
        gripV.fill(0f)
        voice.play(Sound.CURIOUS, 0.6f, 1.2f)
    }

    fun moveBall(x: Float, y: Float, dt: Float) {
        stage.unproject(x, y, TOY_Z, p)
        val k = 0.4f
        gripV[0] += ((p[0] - ball.x) / dt - gripV[0]) * k
        gripV[1] += ((p[1] - ball.y) / dt - gripV[1]) * k
        ball.drag(p[0], p[1])
    }

    fun throwBall() {
        if (!ball.held) return
        ball.release(gripV[0], gripV[1], rig.head[0], rig.head[1])
        gripV.fill(0f)
        voice.play(Sound.BOING, 0.5f)
        voice.buzz(12L, 70)
    }

    fun takePlane(x: Float, y: Float) {
        if (!Unlock.PLANE.openAt(mind.level)) return
        if (mind.asleep) wake()
        attend()
        stage.unproject(x, y, TOY_Z, p)
        plane.take(p[0], p[1], TOY_Z)
        gripV.fill(0f)
        voice.play(Sound.CURIOUS, 0.6f, 1.3f)
    }

    fun movePlane(x: Float, y: Float, dt: Float) {
        if (plane.state != PaperPlane.State.HELD) return
        stage.unproject(x, y, TOY_Z, p)
        gripV[0] += ((p[0] - plane.at[0]) / dt - gripV[0]) * 0.4f
        gripV[1] += ((p[1] - plane.at[1]) / dt - gripV[1]) * 0.4f
        plane.drag(p[0], p[1])
    }

    fun throwPlane() {
        if (plane.state != PaperPlane.State.HELD) return
        plane.throwBy(gripV[0], gripV[1])
        voice.play(Sound.WHOOSH, 0.6f, 1.3f)
        voice.buzz(12L, 70)
    }

    private fun catchPlane() {
        plane.caught()
        catches++
        mind.played(1f)
        rig.bounce(-0.10f)
        voice.play(if (catches % 3 == 0) Sound.GIGGLE else Sound.SQUEAK)
        voice.buzz(18L, 90)
        sparks(Spark.STAR, 4)
        toast(if (catches == 1) "接住啦！它要扔回给你" else "接住 $catches 次！")
        remember("plane", 0.7f)
    }

    private fun glide(dt: Float) {
        plane.step(dt)
        if (plane.state == PaperPlane.State.CARRIED) {
            val k = 1f - exp(-14f * dt)
            val at = plane.at
            at[0] += (rig.pelvis[0] - at[0]) * k; at[1] += (rig.pelvis[1] + 0.19f - at[1]) * k; at[2] += (rig.pelvis[2] + 0.28f - at[2]) * k
            if (plane.age > 1.5f && !rig.busy) {
                rig.bounce(0.08f)
                voice.play(Sound.WHOOSH, 0.5f, 1.4f)
                plane.fly(-stand[0] * 0.5f, 0.20f, TOY_Z, false)
            }
        }
        if (plane.state == PaperPlane.State.AWAY) catches = 0
        stage.plane.apply {
            visible = plane.state != PaperPlane.State.AWAY
            x = plane.at[0]; y = plane.at[1]; z = plane.at[2]
            heading = plane.heading; pitch = plane.pitch; bank = plane.bank
        }
    }

    override fun onToyDown(id: Int, x: Float, y: Float): Boolean {
        if (popAt(x, y)) { grips[id] = Grip.POP; return true }
        if (ball.active && !ball.held && touches(ball.x, ball.y, stage.ball.radius, x, y, 1.9f)) {
            attend()
            ball.grab()
            gripV.fill(0f)
            grips[id] = Grip.BALL
            return true
        }
        if ((plane.state == PaperPlane.State.LANDED || plane.state == PaperPlane.State.SINKING || plane.state == PaperPlane.State.FLYING && !plane.wanted)
            && touches(plane.at[0], plane.at[1], stage.plane.radius, x, y, 1.6f)) {
            takePlane(x, y)
            grips[id] = Grip.PLANE
            return true
        }
        if (pickUp(id, x, y)) return true
        if (treat != null && !foodHeld && touches(stage.food.x, stage.food.y, stage.food.radius, x, y, 2.2f)) {
            foodHeld = true
            grips[id] = Grip.FOOD
            return true
        }
        return false
    }

    override fun onSweep(id: Int, x: Float, y: Float): Boolean {
        if (!popAt(x, y)) return false
        grips[id] = Grip.POP
        return true
    }

    override fun onToyMove(id: Int, x: Float, y: Float, dt: Float) {
        when (grips[id]) {
            Grip.POP -> popAt(x, y)
            Grip.BALL -> moveBall(x, y, dt)
            Grip.PLANE -> movePlane(x, y, dt)
            Grip.FOOD -> moveTreat(x, y)
            Grip.PROP -> playthings.firstOrNull { it.held }?.let { carry(it, x, y) }
            null -> Unit
        }
    }

    override fun onToyUp(id: Int, x: Float, y: Float) {
        when (grips.remove(id)) {
            Grip.BALL -> throwBall()
            Grip.PLANE -> throwPlane()
            Grip.FOOD -> dropTreat()
            Grip.PROP -> playthings.firstOrNull { it.held }?.let(::handOver)
            else -> Unit
        }
    }

    private fun plaything() = playthings.firstOrNull { it.held || it.worn > 0f }

    /** The room's own things: berries in the bowl, the ball in the chest and the keepsakes around it. */
    private fun pickUp(id: Int, x: Float, y: Float): Boolean {
        fun over(at: FloatArray, r: Float): Boolean {
            stage.project(at[0], at[1], at[2], s)
            val cx = s[0]; val cy = s[1]
            stage.project(at[0] + r, at[1], at[2], s)
            return hypot(x - cx, y - cy) < maxOf(s[0] - cx, stage.viewWidth * 0.045f)
        }
        val near = playthings.firstOrNull { !it.held && over(it.prop.at, it.radius) }
        val ballHere = !ball.active && over(chestBall.at, 0.075f)
        val berries = treat == null && over(BOWL, 0.10f)
        if (near == null && !ballHere && !berries) return false
        // Something behind the pet stays behind the pet.
        if ((ballHere || near != null && near.worn <= 0f && near.prop.at[2] < 0.1f) && stage.pick(x, y) != null) return false
        if (mind.asleep) wake()
        attend()
        when {
            near != null -> { near.held = true; near.loose = true; near.worn = 0f; grips[id] = Grip.PROP; voice.play(Sound.CURIOUS, 0.6f, 1.1f) }
            ballHere -> { takeBall(x, y); grips[id] = Grip.BALL }
            else -> { takeTreat(Treat.BERRY, x, y); grips[id] = Grip.FOOD }
        }
        voice.buzz(10L, 60)
        return true
    }

    private fun carry(it: Plaything, x: Float, y: Float) {
        stage.unproject(x, y, TOY_Z, p)
        it.prop.at[0] = p[0]; it.prop.at[1] = p[1].coerceAtLeast(it.radius); it.prop.at[2] = TOY_Z
    }

    /** Let go near the pet and it takes the thing: the bunny is hugged, a ring or block goes on its head. */
    private fun handOver(it: Plaything) {
        it.held = false
        it.age = 0f
        it.vy = 0f
        val at = it.prop.at
        if (hypot(at[0] - rig.head[0], at[1] - rig.head[1] + if (it.name == "bunny") 0.15f else 0f) > 0.32f || inBed || walking) return
        it.worn = if (it.name == "bunny") 6f else 5f
        mind.played(1.2f)
        rig.bounce(0.08f)
        voice.play(if (it.name == "bunny") Sound.COO else Sound.GIGGLE)
        sparks(if (it.name == "bunny") Spark.HEART else Spark.STAR, 5)
        toast(when (it.name) { "bunny" -> "抱紧小兔子"; "ring" -> "套在小角上啦"; else -> "顶住，别掉！" })
    }

    private fun keepsakes(dt: Float) {
        chestBall.visible = !ball.active
        for (it in playthings) {
            val at = it.prop.at
            if (it.held) { it.prop.roll *= exp(-8f * dt); continue }
            if (it.worn > 0f) {
                it.worn -= dt
                when (it.name) {
                    "bunny" -> { p[0] = rig.pelvis[0]; p[1] = rig.pelvis[1] + 0.17f; p[2] = rig.pelvis[2] + 0.27f }
                    "ring" -> stage.onHead(-0.135f, 0.86f, 0.02f, p)
                    else -> stage.onHead(0f, 0.875f, 0.07f, p)
                }
                val k = 1f - exp(-14f * dt)
                for (i in 0..2) at[i] += (p[i] - at[i]) * k
                it.prop.roll = 5f * sin(t * 3f) * if (it.name == "bunny") 0.6f else 1f
                if (it.worn <= 0f) { it.age = 0f; it.vy = 0.5f; rig.bounce(-0.06f); rig.flickEar(1, 1.6f); rig.flickEar(-1, 1.6f) }
                continue
            }
            if (!it.loose) continue
            it.age += dt
            if (it.age < 5f) {
                it.vy -= 2.4f * dt
                at[1] += it.vy * dt
                if (at[2] < 0.3f) at[2] += dt * 0.5f
                if (at[1] < it.radius) {
                    if (it.vy < -0.5f) voice.play(Sound.STEP, 0.6f)
                    at[1] = it.radius
                    it.vy = -it.vy * 0.35f
                }
            } else {
                // Tidies itself away in one small hop.
                val k = 1f - exp(-5f * dt)
                for (i in 0..2) at[i] += (it.prop.home[i] - at[i]) * k
                it.prop.roll *= 1f - k
                if (it.age > 6.4f) { it.prop.home.copyInto(at); it.prop.roll = 0f; it.loose = false }
            }
        }
    }

    private fun touches(wx: Float, wy: Float, r: Float, x: Float, y: Float, slack: Float): Boolean {
        stage.unproject(x, y, TOY_Z, p)
        return hypot(p[0] - wx, p[1] - wy) < maxOf(r * slack, 0.075f)
    }

    private fun popAt(x: Float, y: Float): Boolean {
        val b = bubbles.filter { it.toy.visible }.firstOrNull {
            stage.unproject(x, y, it.toy.z, p)
            hypot(p[0] - it.toy.x, p[1] - it.toy.y) < it.toy.radius * 1.35f
        } ?: return false
        pop(b, byUser = true)
        return true
    }

    private fun pop(b: Drift, byUser: Boolean) {
        b.toy.visible = false
        project(b.toy.x, b.toy.y, b.toy.z)
        spark(Spark.RING, s[0], s[1], 1)
        spark(Spark.STAR, s[0], s[1], 3)
        if (byUser) {
            combo++
            comboClock = 1.6f
            mind.played(0.35f)
            mind.popped(combo)
            if (combo >= 5) grant(Wish.BUBBLES)
            if (combo % 6 == 0) rig.play(Clip.TICKLE, 0.2f).also { voice.play(Sound.GIGGLE) }
        }
        voice.play(Sound.POP, 0.8f, 0.9f + 0.07f * combo.coerceAtMost(14))
        voice.buzz(10L, 80)
    }

    private fun toys(dt: Float) {
        // Treat
        stage.food.visible = treat != null
        stage.food.radius = 0.040f
        val hover = if (treat != null && !mind.asleep) mouthDistance() else 9f
        foodNear += (((0.42f - hover) / 0.26f).coerceIn(0f, 1f) - foodNear) * (1f - exp(-12f * dt))
        if (treat != null) {
            foodAge += dt
            if (foodHeld) {
                if (hover < 0.075f) eat()
            } else {
                foodVy -= 2.2f * dt
                stage.food.y += foodVy * dt
                if (stage.food.y < 0.04f) { stage.food.y = 0.04f; foodVy = -foodVy * 0.4f }
                if (foodAge > 14f) treat = null
            }
        }
        if (eating > 0f) eating -= dt
        for (d in crumbs) if (d.toy.visible) {
            d.age += dt
            if (d.age < 0f) { d.toy.radius = 0.0001f; d.toy.x = rig.mouth[0]; d.toy.y = rig.mouth[1]; continue }
            d.vy -= 1.8f * dt
            d.toy.x += d.vx * dt; d.toy.y += d.vy * dt; d.toy.z += d.vz * dt
            d.toy.radius = d.size * (1f - d.age / d.life).coerceIn(0.01f, 1f)
            if (d.age > d.life) d.toy.visible = false
        }

        // Ball
        when (ball.step(dt, rig.head[0], rig.head[1], (Random.nextFloat() - 0.5f) * 0.46f)) {
            BallEvent.HEADED -> {
                rig.bounce(0.13f)
                rig.requestBlink()
                stage.ball.squash = 0.35f
                voice.play(Sound.BOING, 0.9f, 1f + 0.03f * ball.rally.coerceAtMost(12))
                if (ball.rally % 3 == 0) voice.play(Sound.GIGGLE, 0.7f) else voice.play(Sound.SQUEAK, 0.4f)
                voice.buzz(20L, 100)
                if (!soloPlay) { mind.played(0.8f); mind.rally(ball.rally) }
                project(ball.x, ball.y, TOY_Z)
                spark(Spark.STAR, s[0], s[1], 2)
                if (ball.rally >= 3) grant(Wish.BALL)
            }
            BallEvent.FLOOR -> {
                voice.play(Sound.STEP, 0.8f)
                stage.ball.squash = 0.25f
                if (ball.rally >= 5) { rig.play(Clip.WAVE, 0.3f); voice.play(Sound.HELLO); sparks(Spark.STAR, 6); toast("顶了 ${ball.rally} 个！") }
            }
            BallEvent.WALL -> voice.play(Sound.STEP, 0.4f)
            BallEvent.NONE -> Unit
        }
        if (ball.active && !ball.held && ball.idle > 12f) { ball.vanish(); soloPlay = false }
        stage.ball.apply {
            visible = ball.active
            x = ball.x; y = ball.y; z = TOY_Z; radius = 0.062f
            squash *= exp(-10f * dt)
        }

        keepsakes(dt)
        glide(dt)

        // Bubbles
        if (comboClock > 0f) { comboClock -= dt; if (comboClock <= 0f) combo = 0 }
        if (blowing) {
            blowClock -= dt
            if (blowClock < 0f) {
                blowClock = 0.16f + Random.nextFloat() * 0.12f
                bubbles.firstOrNull { !it.toy.visible }?.let { d ->
                    d.toy.visible = true
                    stage.unproject(stage.viewWidth * if (Unlock.PLANE.openAt(mind.level)) 0.86f else 0.785f, stage.viewHeight * 0.855f, 0.34f, p)
                    d.toy.x = p[0] + Random.nextFloat() * 0.04f; d.toy.y = p[1]; d.toy.z = 0.30f + Random.nextFloat() * 0.16f
                    d.vx = (Random.nextFloat() - 0.62f) * 0.42f; d.vy = 0.55f + Random.nextFloat() * 0.35f
                    d.age = 0f; d.life = 5f + Random.nextFloat() * 3f; d.phase = Random.nextFloat() * 6.28f
                    d.size = 0.030f + Random.nextFloat() * 0.034f
                }
            }
        }
        for (d in bubbles) if (d.toy.visible) {
            d.age += dt
            d.vx *= exp(-0.9f * dt)
            d.vy += (0.10f - d.vy) * (1f - exp(-0.9f * dt))
            d.toy.x += (d.vx + 0.05f * sin(t * 1.7f + d.phase) + stage.windX * gust * 4f) * dt
            d.toy.y += d.vy * dt
            d.toy.radius = d.size * (d.age * 4f).coerceAtMost(1f)
            d.toy.squash = 0.07f * sin(t * 5f + d.phase)
            if (d.toy.x > 0.54f || d.toy.x < -0.54f) d.vx = -d.toy.x * 0.4f
            val nose = hypot(d.toy.x - rig.mouth[0], d.toy.y - rig.mouth[1] - 0.045f)
            if (d.age > 1.2f && nose < d.toy.radius && !mind.asleep && d.phase > 4.4f) {
                pop(d, byUser = false)
                rig.requestBlink()
                rig.bounce(-0.05f)
                voice.play(Sound.SQUEAK, 0.6f)
            } else if (d.age > d.life || d.toy.y > 1.12f) pop(d, byUser = false)
        }
    }

    fun shake() {
        if (mind.asleep) { wake(); return }
        rig.play(Clip.SURPRISE, 0.15f)
        rig.ruffle(0.8f, 0.5f, 0f)
        voice.play(Sound.SQUEAK)
    }

    fun replayIntro() {
        introStep = -1
        stand.fill(0f); hop = -1f; inBed = false; bedtime = false
        rig.play(Clip.INTRO, 0.05f, restart = true)
    }

    fun skipWish() = mind.skipWish()

    fun settle() {
        touch.cancelAll(now)
        contacts.clear()
        blowing = false
        if (foodHeld) dropTreat()
        if (ball.held) throwBall()
        throwPlane()
        playthings.filter { it.held }.forEach { it.held = false; it.age = 0f }
        grips.clear()
        voice.pause()
    }

    // ---- Presentation -----------------------------------------------------------------------------------------

    private fun remember(tag: String, delay: Float) {
        if (moments.none { it.first == tag }) moments += tag to delay
    }

    private fun remember(dt: Float) {
        if (moments.isEmpty()) return
        val due = moments.filter { it.second <= dt }
        moments = ArrayList(moments.filter { it.second > dt }.map { it.first to it.second - dt })
        due.forEach { moment(it.first) }
    }

    private fun announce() {
        val sv = mind.save
        if (sv.foundLove && !saidLove) { saidLove = true; discovery("它最爱被摸${mind.lovedSpot.zh}") }
        if (sv.foundTickle && !saidTickle) { saidTickle = true; discovery("它的${mind.tickleSpot.zh}最怕痒") }
        if (sv.foundTreat && !saidTreat) { saidTreat = true; discovery("它最爱吃${mind.lovedTreat.zh}") }
        if (mind.level > lastLevel) {
            lastLevel = mind.level
            voice.play(Sound.LEVEL)
            sparks(Spark.HEART, 10)
            val scene = SCENES.firstOrNull { it.level == lastLevel }
            val gift = Unlock.entries.firstOrNull { it.level == lastLevel }
            stage.bunting = Unlock.BUNTING.openAt(lastLevel)
            remember("level$lastLevel", 0.6f)
            toast("你们成了「${PetMind.TITLES[lastLevel - 1]}」，" + when {
                scene != null -> "解锁${scene.zh}场景"
                gift != null -> "解锁${gift.zh}：${gift.how}"
                else -> "更亲近了"
            })
        }
    }

    private fun discovery(text: String) {
        voice.play(Sound.CHIME)
        sparks(Spark.STAR, 6)
        toast("发现小秘密：$text")
    }

    private fun publish(dt: Float) {
        uiClock -= dt
        if (uiClock > 0f) return
        uiClock = 0.12f
        val sv = mind.save
        val ui = PetUi(
            mind.mood, mind.level, (mind.levelProgress * 100).toInt() / 100f, mind.wish, if (ball.active) ball.rally else 0, combo,
            sv.copy(bond = 0f, energy = 0f, lastSeen = 0L, sleepUntil = 0L, fullness = (sv.fullness * 20).toInt() / 20f), scene, stage.dusk > 0.5f
        )
        if (ui != lastUi) { lastUi = ui; onUi(ui) }
    }

    private fun project(x: Float, y: Float, z: Float) = stage.project(x, y, z, s)

    fun headPixel(out: FloatArray) = stage.project(rig.head[0] + 0.20f, rig.head[1] + 0.27f, rig.head[2], out)

    private fun spark(kind: Spark, hit: TouchHit) {
        project(hit.x, hit.y + 0.03f, hit.z + 0.03f)
        spark(kind, s[0], s[1], 1)
    }

    private fun sparks(kind: Spark, n: Int) {
        project(rig.head[0], rig.head[1] + 0.05f, rig.head[2])
        spark(kind, s[0], s[1], n)
    }

    private fun ring(x: Float, y: Float) = spark(Spark.RING, x, y, 1)
}
