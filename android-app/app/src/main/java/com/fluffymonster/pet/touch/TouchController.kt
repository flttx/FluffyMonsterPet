package com.fluffymonster.pet.touch

import kotlin.math.hypot

interface TouchListener {
    /** Return true when a toy claimed the finger; it then receives the toy callbacks only. */
    fun onToyDown(id: Int, x: Float, y: Float): Boolean
    /** Return true when a moving finger ran into a toy; it stops petting and becomes a toy finger. */
    fun onSweep(id: Int, x: Float, y: Float): Boolean
    fun onToyMove(id: Int, x: Float, y: Float, dt: Float)
    fun onToyUp(id: Int, x: Float, y: Float)

    fun onContact(id: Int, hit: TouchHit)
    fun onRelease(id: Int)
    fun onTap(hit: TouchHit, x: Float, y: Float, count: Int)
    fun onHold(id: Int, hit: TouchHit)
    fun onHoldEnd(part: BodyPart, seconds: Float)

    /** [distance] in short-side fractions; [grain] is +1 with the fur, -1 against it. */
    fun onStroke(id: Int, hit: TouchHit, dx: Float, dy: Float, distance: Float, speed: Float, grain: Float)
    fun onScratch(hit: TouchHit, x: Float, y: Float)
    fun onHug(left: BodyPart, right: BodyPart)
    fun onOrbit(dx: Float)
    fun onPinch(scale: Float)
    fun onBackgroundTap(x: Float, y: Float)
}

/** Turns raw multi-touch samples into petting vocabulary. Free of Android types so it can be unit tested. */
class TouchController(
    private val pick: (Float, Float) -> TouchHit?,
    private val listener: TouchListener
) {
    private class Finger(val id: Int, var x: Float, var y: Float, val downAt: Long) {
        var hit: TouchHit? = null
        var startedOnPet = false
        var toy = false
        var travel = 0f
        var lastAt = downAt
        var holding = false
        var hold: TouchHit? = null
        var runX = 0f
        var runY = 0f
        var reversals = 0
        var reversalAt = 0L
    }

    private val fingers = LinkedHashMap<Int, Finger>()
    private var shortSide = 1000f
    private var lastTapAt = 0L
    private var tapCount = 0
    private var lastTapX = 0f
    private var lastTapY = 0f
    private var pinchSpan = 0f
    private var hugged = false

    val petFingers get() = fingers.values.count { it.hit != null && !it.toy }

    fun resize(width: Int, height: Int) {
        shortSide = minOf(width, height).toFloat().coerceAtLeast(1f)
    }

    fun down(id: Int, x: Float, y: Float, now: Long) {
        val f = Finger(id, x, y, now)
        fingers[id] = f
        if (listener.onToyDown(id, x, y)) {
            f.toy = true
            return
        }
        f.hit = pick(x, y)?.also {
            f.startedOnPet = true
            listener.onContact(id, it)
        }
        if (fingers.size == 2) {
            pinchSpan = span()
            hugged = false
        }
    }

    fun move(id: Int, x: Float, y: Float, now: Long) {
        val f = fingers[id] ?: return
        val dx = (x - f.x) / shortSide
        val dy = (y - f.y) / shortSide
        val dt = ((now - f.lastAt) / 1000f).coerceIn(0.004f, 0.1f)
        val dist = hypot(dx, dy)
        f.x = x; f.y = y; f.lastAt = now
        if (f.toy) {
            listener.onToyMove(id, x, y, dt)
            return
        }
        f.travel += dist
        if (f.travel > SLOP && listener.onSweep(id, x, y)) {
            if (f.holding) endHold(f, now)
            if (f.startedOnPet) listener.onRelease(id)
            f.hit = null
            f.toy = true
            return
        }
        val backgroundOnly = fingers.values.none { it.startedOnPet || it.toy }
        if (backgroundOnly) {
            if (fingers.size >= 2) {
                val s = span()
                if (pinchSpan > 0f && s > 0f) listener.onPinch(s / pinchSpan)
                pinchSpan = s
            } else if (f.travel > SLOP) {
                listener.onOrbit(dx)
            }
            return
        }
        if (!f.startedOnPet) return
        val hit = pick(x, y) ?: return
        f.hit = hit
        if (f.travel < SLOP) return
        if (f.holding && f.travel > HOLD_SLOP) endHold(f, now)
        if (dist < 1e-4f) return
        listener.onStroke(id, hit, dx, dy, dist, dist / dt, dy / dist)
        trackScratch(f, hit, dx, dy, now)
    }

    private fun trackScratch(f: Finger, hit: TouchHit, dx: Float, dy: Float, now: Long) {
        val dot = f.runX * dx + f.runY * dy
        if (dot < 0f && hypot(f.runX, f.runY) > 0.012f) {
            f.reversals = if (now - f.reversalAt < SCRATCH_MS) f.reversals + 1 else 1
            f.reversalAt = now
            f.runX = dx; f.runY = dy
            if (f.reversals >= 3) {
                f.reversals = 1
                listener.onScratch(hit, f.x, f.y)
            }
        } else {
            f.runX += dx; f.runY += dy
        }
    }

    fun up(id: Int, x: Float, y: Float, now: Long, cancelled: Boolean = false) {
        val f = fingers.remove(id) ?: return
        if (f.toy) {
            listener.onToyUp(id, x, y)
            return
        }
        val quick = !cancelled && now - f.downAt < TAP_MS && f.travel < TAP_SLOP
        if (f.holding) endHold(f, now)
        val hit = f.hit
        if (hit != null) listener.onRelease(id)
        if (!quick) return
        if (hit != null) {
            val near = hypot(x - lastTapX, y - lastTapY) / shortSide < 0.12f
            tapCount = if (now - lastTapAt < 380L && near) tapCount + 1 else 1
            lastTapAt = now; lastTapX = x; lastTapY = y
            listener.onTap(hit, x, y, tapCount)
        } else {
            listener.onBackgroundTap(x, y)
        }
    }

    /** Called once per frame so still fingers can become holds and hugs. */
    fun tick(now: Long) {
        for (f in fingers.values) {
            val hit = f.hit
            if (!f.toy && !f.holding && hit != null && f.startedOnPet && f.travel < HOLD_SLOP && now - f.downAt > HOLD_MS) {
                f.holding = true
                f.hold = hit
                listener.onHold(f.id, hit)
            }
        }
        if (!hugged && fingers.size >= 2) {
            val pair = fingers.values.filter { it.startedOnPet && it.hit != null }
            if (pair.size >= 2 && pair.all { now - it.downAt > 260L }) {
                val (a, b) = pair
                val ha = a.hit!!; val hb = b.hit!!
                if (ha.side != hb.side) {
                    hugged = true
                    val left = if (ha.side < 0) ha else hb
                    listener.onHug(left.part, (if (left === ha) hb else ha).part)
                }
            }
        }
    }

    fun cancelAll(now: Long) {
        fingers.keys.toList().forEach { id -> fingers[id]?.let { up(id, it.x, it.y, now, cancelled = true) } }
    }

    private fun endHold(f: Finger, now: Long) {
        f.holding = false
        f.hold?.let { listener.onHoldEnd(it.part, (now - f.downAt) / 1000f) }
        f.hold = null
    }

    private fun span(): Float {
        val it = fingers.values.iterator()
        val a = it.next(); val b = it.next()
        return hypot(a.x - b.x, a.y - b.y)
    }

    companion object {
        private const val SLOP = 0.012f
        private const val TAP_SLOP = 0.028f
        private const val HOLD_SLOP = 0.030f
        private const val TAP_MS = 260L
        private const val HOLD_MS = 420L

        /** Longest gap between direction changes that still tickles; slower rubbing is petting. */
        private const val SCRATCH_MS = 230L
    }
}
