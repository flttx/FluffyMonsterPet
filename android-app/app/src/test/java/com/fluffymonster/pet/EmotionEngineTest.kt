package com.fluffymonster.pet

import com.fluffymonster.pet.engine.EmotionEngine
import com.fluffymonster.pet.engine.MoodTier
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class EmotionEngineTest {

    @Test
    fun prolongedNeglectTransitionsToLonelyAndSadWithTears() {
        val engine = EmotionEngine(context = null)
        assertEquals(MoodTier.HAPPY, engine.currentMood())

        // Simulate 115 seconds of no interaction (dt = 0.05s)
        var snap = engine.update(0.05f, isIntroPlaying = false)
        repeat(2300) {
            snap = engine.update(0.05f, isIntroPlaying = false)
        }
        assertEquals(MoodTier.SAD, snap.mood)
        assertTrue("Expected glistening tears when neglected sad", snap.tearOpacity > 0.7f)
        assertTrue("Expected contracted pupil when sad", snap.pupilScale < 0.94f)
    }

    @Test
    fun comfortingSadPetTriggersHealingAndRestoresHappiness() {
        val engine = EmotionEngine(context = null)
        engine.previewMood(MoodTier.SAD)
        assertEquals(MoodTier.SAD, engine.currentMood())

        // Gentle petting raises affection across threshold -> triggers healing comfort transition
        val healed = engine.onInteraction(affectionGain = 30f, blushBoost = 0.8f)
        assertTrue("Expected comfort heal transition from SAD", healed)

        // Advance smoothly so tears fade and blush/pupils bloom
        var snap = engine.update(0.05f, isIntroPlaying = false)
        repeat(60) {
            snap = engine.update(0.05f, isIntroPlaying = false)
        }
        assertTrue("Tears should fade after comforting", snap.tearOpacity < 0.15f)
        assertTrue("Affection should recover above calm", snap.affection >= 40f)
    }

    @Test
    fun introPlaybackDoesNotPenalizeIdleNeglect() {
        val engine = EmotionEngine(context = null)
        val initial = engine.affection
        repeat(200) {
            engine.update(0.05f, isIntroPlaying = true)
        }
        assertEquals(initial, engine.affection, 0.001f)
        assertEquals(0f, engine.idleSeconds, 0.001f)
    }

    @Test
    fun windGustBoostsAndSmoothlyDecaysBackToAmbientBreeze() {
        val engine = EmotionEngine(context = null)
        val baseline = engine.update(0.016f, isIntroPlaying = false).windStrength
        engine.triggerWindGust(0.020f)
        val peak = engine.update(0.016f, isIntroPlaying = false).windStrength
        assertTrue("Gust should increase windStrength", peak > baseline + 0.015f)

        var after = peak
        repeat(160) {
            after = engine.update(0.05f, isIntroPlaying = false).windStrength
        }
        assertTrue("Gust should smoothly decay back near ambient breeze", after < baseline + 0.002f)

        // Disabling base breeze cleanly drops wind to ~0
        engine.baseBreezeEnabled = false
        val calm = engine.update(0.05f, isIntroPlaying = false)
        assertFalse(calm.isBreezeActive)
    }

    @Test
    fun boundaryAndDegradedInputsStayClampedAndSafeOnCleanup() {
        val engine = EmotionEngine(context = null)
        // Reverse boundary: extreme positive/negative interaction gains clamp to [0, 100]
        engine.onInteraction(affectionGain = 500f, blushBoost = 99f)
        assertEquals(100f, engine.affection, 0.001f)
        assertEquals(MoodTier.ECSTATIC, engine.currentMood())

        // Degraded dt inputs (zero, negative, huge frame hitch) must not produce NaN or break bounds
        val sZero = engine.update(0f, isIntroPlaying = false)
        val sNeg = engine.update(-10f, isIntroPlaying = false)
        val sHuge = engine.update(999f, isIntroPlaying = false)
        assertFalse(sZero.affection.isNaN())
        assertFalse(sNeg.blushAmount.isNaN())
        assertTrue(sHuge.affection in 0f..100f)
        assertTrue(sHuge.tearOpacity in 0f..1f)

        // Exit/cleanup persistence without Android Context must degrade gracefully without throwing
        engine.persistState()
    }
}
