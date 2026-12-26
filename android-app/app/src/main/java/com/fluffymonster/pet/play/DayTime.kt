package com.fluffymonster.pet.play

/** The pet's day, in the user's local hours. */
object DayTime {
    const val UP = 7f
    const val DROWSY = 20.5f
    const val BED = 22f

    fun night(hour: Float) = hour < UP || hour >= BED
    fun evening(hour: Float) = hour in DROWSY..BED
    fun untilMorning(hour: Float) = (UP - hour + 24f) % 24f
    fun sinceMorning(hour: Float) = (hour - UP + 24f) % 24f

    fun words(hour: Int, minute: Int): String {
        val part = when (hour) {
            in 0..4 -> "凌晨"; in 5..10 -> "早上"; in 11..12 -> "中午"; in 13..17 -> "下午"; else -> "晚上"
        }
        return "$part ${if (hour > 12) hour - 12 else hour}:${minute.toString().padStart(2, '0')}"
    }

    /** Hour, darkness, then the colour of the light. */
    private val SKY = arrayOf(
        floatArrayOf(0f, 1f, 1f, 1f, 1f),
        floatArrayOf(5f, 1f, 1f, 1f, 1f),
        floatArrayOf(6.5f, 0.40f, 1.00f, 0.92f, 0.94f),
        floatArrayOf(8f, 0f, 0.98f, 1.02f, 1.00f),
        floatArrayOf(11f, 0f, 1f, 1f, 1f),
        floatArrayOf(16f, 0f, 1f, 1f, 1f),
        floatArrayOf(17.5f, 0.15f, 1.06f, 0.90f, 0.80f),
        floatArrayOf(18.7f, 0.70f, 1.06f, 0.88f, 0.86f),
        floatArrayOf(19.5f, 1f, 1f, 1f, 1f),
        floatArrayOf(24f, 1f, 1f, 1f, 1f)
    )

    /** Writes red, green, blue of the light into [tint] and returns how dark it is, 0..1. */
    fun sky(hour: Float, tint: FloatArray): Float {
        val i = SKY.indexOfLast { it[0] <= hour }.coerceIn(0, SKY.size - 2)
        val a = SKY[i]; val b = SKY[i + 1]
        val k = ((hour - a[0]) / (b[0] - a[0])).coerceIn(0f, 1f)
        for (c in 0..2) tint[c] = a[2 + c] + (b[2 + c] - a[2 + c]) * k
        return a[1] + (b[1] - a[1]) * k
    }
}
