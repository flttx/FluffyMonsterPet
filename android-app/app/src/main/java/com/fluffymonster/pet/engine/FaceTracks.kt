package com.fluffymonster.pet.engine

import org.json.JSONObject

/** Facial morph keyframes. Kept out of the GLB because gltfio cannot cross-fade morph weights. */
class FaceTracks(json: String) {
    class Track(val times: FloatArray, val values: FloatArray)
    class Lid(val open: FloatArray, val closed: FloatArray)

    val targets: List<String>
    private val rest: FloatArray
    private val clips = HashMap<String, Track>()
    val lids = LinkedHashMap<String, Lid>()

    init {
        val o = JSONObject(json)
        targets = o.getJSONArray("targets").let { a -> List(a.length()) { a.getString(it) } }
        rest = floats(o.getJSONArray("rest"))
        val c = o.getJSONObject("clips")
        for (k in c.keys()) {
            val t = c.getJSONObject(k)
            clips[k] = Track(floats(t.getJSONArray("t")), floats(t.getJSONArray("v")))
        }
        val l = o.getJSONObject("lids")
        for (k in l.keys()) {
            val e = l.getJSONObject(k)
            lids[k] = Lid(floats(e.getJSONArray("open")), floats(e.getJSONArray("closed")))
        }
    }

    fun accumulate(clip: String, time: Float, weight: Float, out: FloatArray) {
        val n = targets.size
        val t = clips[clip]
        if (t == null) {
            for (i in 0 until n) out[i] += rest[i] * weight
            return
        }
        var hi = t.times.binarySearch(time).let { if (it < 0) -it - 1 else it }
        hi = hi.coerceIn(0, t.times.size - 1)
        val lo = (hi - 1).coerceAtLeast(0)
        val span = t.times[hi] - t.times[lo]
        val u = if (span > 1e-5f) ((time - t.times[lo]) / span).coerceIn(0f, 1f) else 1f
        for (i in 0 until n) {
            out[i] += weight * (t.values[lo * n + i] * (1f - u) + t.values[hi * n + i] * u)
        }
    }

    private fun floats(a: org.json.JSONArray) = FloatArray(a.length()) { a.getDouble(it).toFloat() }
}
