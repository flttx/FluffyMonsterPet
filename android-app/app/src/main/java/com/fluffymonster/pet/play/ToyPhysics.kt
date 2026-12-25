package com.fluffymonster.pet.play

import kotlin.math.abs
import kotlin.math.sqrt

enum class BallEvent { NONE, HEADED, FLOOR, WALL }

/** A light ball juggled between the user's finger and the pet's head. World units are metres. */
class RallyBall(private val radius: Float = 0.062f) {
    var x = 0f; var y = 0f
    var vx = 0f; var vy = 0f
    var active = false
    var held = false
    var rally = 0
        private set
    var idle = 0f
        private set
    private var armed = false
    private var grounded = false

    private val gravity get() = 1.45f + 0.05f * rally.coerceAtMost(16)

    fun spawn(px: Float, py: Float) {
        active = true; held = true; x = px; y = py; vx = 0f; vy = 0f
        rally = 0; idle = 0f; grounded = false
    }

    fun grab() {
        held = true
        if (grounded) rally = 0
        grounded = false
        idle = 0f
    }

    fun drag(px: Float, py: Float) {
        x = px.coerceIn(-WALL, WALL); y = py.coerceIn(radius, CEILING)
    }

    /** Lets go with the finger's velocity. A tap or weak flick is helped so it always reaches the pet. */
    fun release(fx: Float, fy: Float, headX: Float, headY: Float) {
        held = false
        armed = true
        if (fy < -0.35f) {
            vx = fx * 0.5f; vy = fy * 0.6f
            return
        }
        val top = headY + 0.13f
        val apex = maxOf(top + 0.14f, y + 0.10f)
        vy = sqrt(2f * gravity * (apex - y))
        val flight = vy / gravity + sqrt(2f * (apex - top) / gravity)
        val aim = headX + (fx * 0.10f).coerceIn(-0.12f, 0.12f)
        vx = (aim - x) / flight
    }

    fun step(dt: Float, headX: Float, headY: Float, returnX: Float): BallEvent {
        if (!active || held) return BallEvent.NONE
        idle += dt
        vy -= gravity * dt
        x += vx * dt
        y += vy * dt
        if (abs(x) > WALL) {
            x = WALL * if (x < 0) -1f else 1f
            vx = -vx * 0.7f
            return BallEvent.WALL
        }
        if (armed && vy < 0f && y < headY + 0.15f && y > headY - 0.05f && abs(x - headX) < 0.25f) {
            armed = false
            rally++
            idle = 0f
            val apex = y + 0.12f
            vy = sqrt(2f * gravity * (apex - y))
            val flight = vy / gravity + sqrt(2f * (apex - 0.26f) / gravity)
            vx = (returnX - x) / flight
            return BallEvent.HEADED
        }
        if (y < radius) {
            y = radius
            val first = !grounded
            grounded = true
            armed = false
            vy = if (abs(vy) > 0.25f) -vy * 0.55f else 0f
            vx *= 0.75f
            if (first) return BallEvent.FLOOR
        }
        return BallEvent.NONE
    }

    fun vanish() {
        active = false; held = false; rally = 0
    }

    companion object {
        const val WALL = 0.50f
        const val CEILING = 1.05f
    }
}
