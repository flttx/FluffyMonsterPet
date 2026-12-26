package com.fluffymonster.pet.play

import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.exp
import kotlin.math.hypot
import kotlin.math.sin

/** Glides in one long curve in front of the pet, then sinks to the floor unless somebody takes it. */
class PaperPlane {
    enum class State { AWAY, HELD, FLYING, SINKING, LANDED, CARRIED }

    var state = State.AWAY
        private set
    val at = FloatArray(3)
    var heading = 0f
        private set
    var pitch = 0f
        private set
    var bank = 0f
        private set
    /** Thrown by the user, so the pet wants it. */
    var wanted = false
        private set
    var age = 0f
        private set
    private val from = FloatArray(3)
    val goal = FloatArray(3)
    private var u = 0f
    private var bend = 0f

    val catchable get() = wanted && (state == State.FLYING && u > 0.78f || state == State.SINKING || state == State.LANDED)

    private fun enter(s: State) { state = s; age = 0f }

    fun take(x: Float, y: Float, z: Float) {
        enter(State.HELD)
        wanted = false
        at[0] = x; at[1] = y.coerceAtLeast(FLOOR); at[2] = z
        heading = 0f; pitch = -12f; bank = 0f
    }

    fun drag(x: Float, y: Float) { at[0] = x; at[1] = y.coerceAtLeast(FLOOR) }

    /** A faster flick goes further to the side; an upward one goes deeper into the room. */
    fun throwBy(vx: Float, vy: Float) {
        val reach = if (abs(vx) < 0.15f) (if (at[0] > 0f) -0.2f else 0.2f) else vx * 0.35f
        fly((at[0] * 0.4f + reach).coerceIn(-REACH, REACH), HANDS, (0.34f - vy * 0.08f).coerceIn(0.10f, 0.40f), true)
    }

    fun fly(x: Float, y: Float, z: Float, wanted: Boolean) {
        enter(State.FLYING)
        this.wanted = wanted
        at.copyInto(from)
        goal[0] = x; goal[1] = y; goal[2] = z
        bend = if (x > from[0]) -0.14f else 0.14f
        u = 0f
    }

    fun caught() { enter(State.CARRIED); wanted = false }

    fun vanish() { enter(State.AWAY); wanted = false }

    fun step(dt: Float) {
        age += dt
        when (state) {
            State.FLYING -> {
                val x = at[0]; val y = at[1]; val z = at[2]
                u = (u + dt / FLIGHT).coerceAtMost(1f)
                at[0] = from[0] + (goal[0] - from[0]) * u + bend * sin(2f * PI.toFloat() * u)
                at[1] = from[1] + (goal[1] - from[1]) * u + 0.26f * sin(PI.toFloat() * u)
                at[2] = from[2] + (goal[2] - from[2]) * u + 0.16f * sin(PI.toFloat() * u)
                steer((at[0] - x) / dt, (at[1] - y) / dt, (at[2] - z) / dt, dt)
                if (u >= 1f) enter(State.SINKING)
            }
            State.SINKING -> {
                at[1] -= 0.30f * dt
                bank = 14f * sin(age * 5f)
                pitch *= exp(-4f * dt)
                if (at[1] <= FLOOR) { at[1] = FLOOR; bank = 0f; pitch = 0f; enter(State.LANDED) }
            }
            State.LANDED -> if (!wanted && age > 14f) vanish()
            else -> Unit
        }
    }

    private fun steer(vx: Float, vy: Float, vz: Float, dt: Float) {
        val k = 1f - exp(-9f * dt)
        val want = Math.toDegrees(atan2(vx, vz).toDouble()).toFloat()
        val turn = ((want - heading) % 360f + 540f) % 360f - 180f
        heading += turn * k
        bank += ((-turn).coerceIn(-45f, 45f) - bank) * k
        pitch += (-Math.toDegrees(atan2(vy, hypot(vx, vz)).toDouble()).toFloat().coerceIn(-40f, 40f) - pitch) * k
    }

    companion object {
        const val FLIGHT = 1.9f
        const val REACH = 0.30f
        const val FLOOR = 0.03f
        private const val HANDS = 0.40f
    }
}
