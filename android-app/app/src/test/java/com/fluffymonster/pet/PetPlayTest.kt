package com.fluffymonster.pet

import com.fluffymonster.pet.play.BallEvent
import com.fluffymonster.pet.play.Album
import com.fluffymonster.pet.play.DayTime
import com.fluffymonster.pet.play.PaperPlane
import com.fluffymonster.pet.play.PetDirector
import com.fluffymonster.pet.play.Unlock
import com.fluffymonster.pet.play.Mood
import com.fluffymonster.pet.play.Neglect
import com.fluffymonster.pet.play.PetMind
import com.fluffymonster.pet.play.PetSave
import com.fluffymonster.pet.play.RallyBall
import com.fluffymonster.pet.play.Treat
import com.fluffymonster.pet.play.Wish
import com.fluffymonster.pet.touch.BodyPart
import com.fluffymonster.pet.touch.TouchController
import com.fluffymonster.pet.touch.TouchHit
import com.fluffymonster.pet.touch.TouchListener
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PetPlayTest {
    private class Log : TouchListener {
        val events = ArrayList<String>()
        override fun onToyDown(id: Int, x: Float, y: Float) = false
        var bubbleAt = Float.NaN
        override fun onSweep(id: Int, x: Float, y: Float) = (x > bubbleAt).also { if (it) events += "pop" }
        override fun onToyMove(id: Int, x: Float, y: Float, dt: Float) = Unit
        override fun onToyUp(id: Int, x: Float, y: Float) = Unit
        override fun onContact(id: Int, hit: TouchHit) { events += "contact" }
        override fun onRelease(id: Int) { events += "release" }
        override fun onTap(hit: TouchHit, x: Float, y: Float, count: Int) { events += "tap$count" }
        override fun onHold(id: Int, hit: TouchHit) { events += "hold" }
        override fun onHoldEnd(part: BodyPart, seconds: Float) { events += "holdEnd" }
        override fun onStroke(id: Int, hit: TouchHit, dx: Float, dy: Float, distance: Float, speed: Float, grain: Float) { events += "stroke" }
        override fun onScratch(hit: TouchHit, x: Float, y: Float) { events += "scratch" }
        override fun onHug(left: BodyPart, right: BodyPart) { events += "hug" }
        override fun onOrbit(dx: Float) { events += "orbit" }
        override fun onPinch(scale: Float) { events += "pinch" }
        override fun onBackgroundTap(x: Float, y: Float) { events += "background" }
    }

    private companion object {
        const val MINUTE = 60_000L
        const val HOUR = 60 * MINUTE
    }

    private val log = Log()

    /** The pet fills x 200..800; everything else is background. */
    private val touch = TouchController({ x, y ->
        if (x in 200f..800f) TouchHit(BodyPart.CHEEK, x, y, 0f, 0f, 0f, 1f, if (x < 500f) -1 else 1) else null
    }, log).apply { resize(1000, 1600) }

    @Test
    fun tapsCountUpOnlyInTheSamePlace() {
        for ((i, x) in listOf(400f, 405f, 700f).withIndex()) {
            touch.down(0, x, 500f, i * 200L)
            touch.up(0, x, 500f, i * 200L + 60L)
        }
        assertEquals(listOf("tap1", "tap2", "tap1"), log.events.filter { it.startsWith("tap") })
    }

    @Test
    fun stillFingerHoldsAndIsNotATap() {
        touch.down(0, 400f, 500f, 0L)
        touch.tick(500L)
        touch.up(0, 400f, 500f, 900L)
        assertEquals(listOf("contact", "hold", "holdEnd", "release"), log.events)
    }

    @Test
    fun rubbingBackAndForthScratches() {
        touch.down(0, 400f, 500f, 0L)
        for (i in 1..40) touch.move(0, if ((i / 5) % 2 == 0) 400f + i % 5 * 20f else 480f - i % 5 * 20f, 500f, i * 16L)
        assertTrue("scratch" in log.events)
    }

    @Test
    fun aPettingFingerThatMeetsABubbleStopsPetting() {
        log.bubbleAt = 450f
        touch.down(0, 400f, 500f, 0L)
        for (i in 1..8) touch.move(0, 400f + i * 15f, 500f, i * 16L)
        touch.up(0, 520f, 500f, 200L)
        assertEquals(listOf("release", "pop"), log.events.takeLast(2).sorted().reversed())
        assertFalse(log.events.any { it.startsWith("tap") })
    }

    @Test
    fun slowRubbingIsPettingNotScratching() {
        touch.down(0, 400f, 500f, 0L)
        for (i in 1..120) touch.move(0, 400f + (if ((i / 20) % 2 == 0) i % 20 else 20 - i % 20) * 8f, 500f, i * 16L)
        assertTrue("stroke" in log.events)
        assertFalse("scratch" in log.events)
    }

    @Test
    fun oneFingerOnEachSideHugs() {
        touch.down(0, 300f, 500f, 0L)
        touch.down(1, 700f, 500f, 30L)
        touch.tick(320L)
        touch.tick(340L)
        assertEquals(1, log.events.count { it == "hug" })
    }

    @Test
    fun backgroundDragOrbitsAndNeverPets() {
        touch.down(0, 50f, 500f, 0L)
        for (i in 1..10) touch.move(0, 50f + i * 40f, 500f, i * 16L)
        touch.up(0, 450f, 500f, 200L)
        assertTrue(log.events.isNotEmpty() && log.events.all { it == "orbit" })
    }

    @Test
    fun twoBackgroundFingersPinch() {
        touch.down(0, 100f, 500f, 0L)
        touch.down(1, 900f, 500f, 10L)
        touch.move(0, 50f, 500f, 30L)
        assertEquals(listOf("pinch"), log.events)
    }

    @Test
    fun absenceNeverCostsBondAndEarnsAReunion() {
        val mind = PetMind(PetSave(1, bond = 50f, lastSeen = 1L, fullness = 1f))
        mind.open(48L * 3_600_000L, 2L, 15f)
        assertTrue(mind.missing > 0f)
        assertEquals(50f, mind.save.bond, 0f)
        assertTrue(mind.reunited())
        assertTrue(mind.save.bond > 50f)
        assertFalse(mind.reunited())
    }

    @Test
    fun beingIgnoredEscalatesButNeverCostsBond() {
        val mind = PetMind(PetSave(1, bond = 50f, fullness = 1f))
        val seen = LinkedHashSet<Neglect>()
        for (i in 0 until 120) { mind.tick(1f, false); seen += mind.neglect }
        assertEquals(Neglect.entries.toList(), seen.toList())
        assertEquals(50f, mind.save.bond, 0f)
        mind.noticed()
        assertEquals(Neglect.NONE, mind.neglect)
    }

    @Test
    fun hungerAsksForFoodAndOneTreatSettlesIt() {
        val mind = PetMind(PetSave(1, fullness = 0.12f))
        mind.tick(0.1f, false)
        assertEquals(Mood.HUNGRY, mind.mood)
        assertEquals(Wish.TREAT, mind.wish)
        mind.eat(Treat.BERRY)
        assertFalse(mind.hungry)
    }

    @Test
    fun aTiredPetSleepsUntilRested() {
        val mind = PetMind(PetSave(1, energy = 0.15f))
        assertTrue(mind.sleepy)
        mind.clock(0L, 14f)
        mind.fallAsleep()
        mind.clock(5 * MINUTE, 14.1f)
        assertFalse(mind.rested)
        mind.clock(25 * MINUTE, 14.5f)
        assertTrue(mind.rested)
        mind.wake()
        assertEquals(1f, mind.energy, 0f)
        assertFalse(mind.sleepy)
        assertEquals(Neglect.NONE, mind.neglect)
    }

    @Test
    fun aNightVisitFindsItAsleepUntilMorning() {
        val mind = PetMind(PetSave(1, lastSeen = 1L))
        mind.open(5 * HOUR, 1L, 23f)
        assertTrue(mind.asleep)
        mind.clock(13 * HOUR - MINUTE, 6.98f)
        assertFalse(mind.rested)
        mind.clock(13 * HOUR, 7f)
        assertTrue(mind.rested)
    }

    @Test
    fun wokenAtNightItStaysUpThroughAShortBreak() {
        val mind = PetMind(PetSave(1, lastSeen = 1L))
        mind.open(5 * HOUR, 1L, 23f)
        mind.wake()
        assertTrue(mind.sleepy)
        mind.close(5 * HOUR)
        mind.open(5 * HOUR + MINUTE, 1L, 23.02f)
        assertFalse(mind.asleep)
        mind.close(5 * HOUR + MINUTE)
        mind.open(6 * HOUR, 1L, 24f - 0.01f)
        assertTrue(mind.asleep)
    }

    @Test
    fun morningBringsItBackAwakeAndRested() {
        val mind = PetMind(PetSave(1, lastSeen = 1L, energy = 0.2f, sleepUntil = 9 * HOUR))
        mind.open(10 * HOUR, 1L, 8f)
        assertFalse(mind.asleep)
        assertTrue(mind.morning)
        assertTrue(mind.energy > 0.9f)
    }

    @Test
    fun aFirstMeetingAtNightIsAwake() {
        val mind = PetMind(PetSave(1))
        mind.open(HOUR, 1L, 2f)
        assertFalse(mind.asleep)
    }

    @Test
    fun theSkyNeverJumps() {
        val tint = FloatArray(3)
        var last = DayTime.sky(0f, tint)
        for (i in 1..2400) {
            val dark = DayTime.sky(i / 100f, tint)
            assertTrue(kotlin.math.abs(dark - last) < 0.01f)
            last = dark
        }
        assertEquals(DayTime.sky(0f, tint), last, 0f)
    }

    @Test
    fun everyLevelBringsSomethingNew() {
        for (level in 2..PetMind.TITLES.size)
            assertEquals(1, PetDirector.SCENES.count { it.level == level } + Unlock.entries.count { it.level == level })
        assertFalse(Unlock.PLANE.openAt(5))
        assertTrue(Unlock.PLANE.openAt(8))
    }

    @Test
    fun aPaperPlaneStaysInFrontAndCanAlwaysBeCaught() {
        for (vx in listOf(-9f, -1f, 0f, 1f, 9f)) for (vy in listOf(-5f, 0f, 9f)) {
            val plane = PaperPlane()
            plane.take(0.1f, 0.5f, 0.36f)
            plane.throwBy(vx, vy)
            assertTrue(kotlin.math.abs(plane.goal[0]) <= PaperPlane.REACH)
            repeat(300) {
                plane.step(1f / 60f)
                assertTrue(plane.at[2] > 0.09f && plane.at[1] >= PaperPlane.FLOOR)
            }
            assertEquals(PaperPlane.State.LANDED, plane.state)
            assertTrue(plane.catchable)
            plane.caught()
            assertFalse(plane.wanted)
        }
    }

    @Test
    fun aFullAlbumDropsSnapshotsBeforeMilestones() {
        fun photo(time: Long, tag: String) = Album.read(java.io.File("$time-$tag.jpg"))!!
        val photos = listOf(photo(1, "hug"), photo(2, "level5")) + (3L..Album.LIMIT + 2L).map { photo(it, Album.SNAP) }
        assertEquals(listOf(3L, 4L), Album.surplus(photos).map { it.time })
        assertEquals("成为「贴心搭子」", photos[1].caption)
        assertEquals(null, Album.read(java.io.File("5.part")))
    }

    @Test
    fun aThrownBallReachesTheHeadAndComesBack() {
        val ball = RallyBall()
        ball.spawn(0.2f, 0.4f)
        ball.release(0f, 0.5f, 0f, 0.65f)
        var headed = false
        for (i in 0 until 300) if (ball.step(1f / 60f, 0f, 0.65f, 0.1f) == BallEvent.HEADED) { headed = true; break }
        assertTrue(headed)
        assertEquals(1, ball.rally)
    }
}
