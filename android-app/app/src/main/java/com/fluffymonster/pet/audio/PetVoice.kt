package com.fluffymonster.pet.audio

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.media.SoundPool
import android.os.VibrationEffect
import android.os.Vibrator
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.Executors
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.sin
import kotlin.random.Random

enum class Sound { HELLO, CURIOUS, COO, GIGGLE, SQUEAK, YUM, CHEW, YAWN, SNEEZE, HUFF, SIGH, SNORE, WHIMPER, POP, BOING, STEP, CHIME, LEVEL, WHOOSH, GROWL }

/** Synthesised creature voice (glottal pulse through moving formants) with overlapping playback and a live purr. */
class PetVoice(context: Context) {
    private val rate = 22050
    private val worker = Executors.newSingleThreadExecutor()
    private val attributes = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_GAME)
        .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build()
    private val pool = SoundPool.Builder().setMaxStreams(10).setAudioAttributes(attributes).build()
    private val clips = HashMap<Sound, List<Int>>()
    private var purr: AudioTrack? = null
    private var purrVolume = 0f
    private var purring = false
    @Suppress("DEPRECATION")
    private val vibrator = (context.getSystemService(Context.VIBRATOR_SERVICE) as? Vibrator)?.takeIf { it.hasVibrator() }
    @Volatile private var ready = false
    private var released = false
    private var nextPulse = 0L

    var muted = false
        set(v) {
            field = v
            if (v) purr?.setVolume(0f)
        }

    init {
        val dir = File(context.cacheDir, "voice").apply { mkdirs() }
        worker.execute {
            val built = Sound.entries.associateWith { s ->
                variants(s).mapIndexed { i, x ->
                    val f = File(dir, "${s.name}_$i.wav")
                    f.writeBytes(wav(x))
                    pool.load(f.path, 1)
                }
            }
            val p = loopTrack(purrLoop())
            synchronized(clips) {
                if (released) p.release()
                else {
                    clips.putAll(built)
                    purr = p
                    ready = true
                }
            }
        }
    }

    fun play(s: Sound, volume: Float = 1f, pitch: Float = 1f) {
        if (muted || !ready) return
        pool.play(clips.getValue(s).random(), volume, volume, 1, 0, pitch * (0.96f + Random.nextFloat() * 0.08f))
    }

    /** [level] 0..1; follows the hand, so stopping the stroke lets the purr fade. */
    fun purr(level: Float, dt: Float) {
        val p = purr ?: return
        purrVolume += (level - purrVolume) * (1f - exp(-3f * dt))
        if (purrVolume > 0.02f && !purring) { p.play(); purring = true }
        if (purrVolume <= 0.01f && purring) { p.pause(); purring = false }
        if (purring) {
            p.setVolume(if (muted) 0f else purrVolume * 0.9f)
            p.playbackRate = (rate * (0.92f + 0.16f * purrVolume)).toInt()
        }
    }

    fun purrHaptic(level: Float, now: Long) {
        if (level < 0.15f || now < nextPulse) return
        nextPulse = now + 74L
        buzz(16L, (18 + 52 * level).toInt())
    }

    fun buzz(ms: Long, amplitude: Int) {
        runCatching { vibrator?.vibrate(VibrationEffect.createOneShot(ms, amplitude.coerceIn(1, 255))) }
    }

    fun pause() {
        purrVolume = 0f
        if (purring) { purr?.pause(); purring = false }
    }

    fun release() {
        synchronized(clips) {
            released = true
            ready = false
            clips.clear()
            pool.release()
            purr?.release()
            purr = null
        }
        worker.shutdown()
    }

    private fun variants(s: Sound): List<FloatArray> = when (s) {
        Sound.HELLO -> List(2) { voice(0.16f, 430f, 620f, 0.35f, 0.8f) + silence(0.03f) + voice(0.30f, 560f, 700f + it * 60f, 0.9f, 0.5f, 6f) }
        Sound.CURIOUS -> List(2) { voice(0.26f, 380f, 640f + it * 50f, 0.2f, 0.75f) }
        Sound.COO -> List(3) { voice(0.42f, 420f + it * 25f, 350f, 0.15f, 0.35f, 5f) }
        Sound.GIGGLE -> List(3) { k -> (0..4).map { voice(0.075f, 640f - it * 22f + k * 30f, 720f - it * 18f, 0.85f, 0.6f) + silence(0.035f) }.reduce { a, b -> a + b } }
        Sound.SQUEAK -> List(3) { voice(0.14f, 620f + it * 60f, 980f, 0.6f, 0.25f) }
        Sound.YUM -> List(2) { voice(0.18f, 390f, 430f, 0.1f, 0.2f) + voice(0.34f, 480f, 640f + it * 40f, 0.3f, 0.95f, 6f) }
        Sound.CHEW -> List(2) { (0..3).map { crunch(0.07f) + silence(0.09f) }.reduce { a, b -> a + b } }
        Sound.YAWN -> List(1) { voice(0.95f, 330f, 520f, 0.2f, 1f, 3f, 0.12f) }
        Sound.SNEEZE -> List(1) { voice(0.22f, 420f, 640f, 0.4f, 0.8f, 0f, 0.2f) + silence(0.09f) + noise(0.16f, 0.5f, 26f) }
        Sound.HUFF -> List(2) { noise(0.24f, 0.10f, 10f) }
        Sound.SIGH -> List(2) { voice(0.6f, 410f, 300f, 0.35f, 0.1f, 0f, 0.35f) }
        Sound.SNORE -> List(2) { voice(0.8f, 120f, 150f, 0.1f, 0.2f, 0f, 0.5f) }
        Sound.WHIMPER -> List(2) { voice(0.4f, 520f, 370f, 0.2f, 0.1f, 8f, 0.1f) }
        Sound.POP -> List(5) { tone(0.055f) { t -> 520f + 9000f * t } }
        Sound.BOING -> List(3) { tone(0.20f) { t -> 210f + 90f * sin(60f * t) * exp(-9f * t) + 160f * exp(-26f * t) } }
        Sound.STEP -> List(3) { tone(0.09f) { t -> 60f + 100f * exp(-40f * t) } }
        Sound.CHIME -> List(2) { bells(floatArrayOf(1046f, 1318f, 1568f)) }
        Sound.LEVEL -> List(1) { bells(floatArrayOf(784f, 988f, 1175f, 1568f, 1976f)) }
        Sound.GROWL -> List(2) { voice(0.85f, 95f + it * 12f, 62f, 0.15f, 0.55f, 13f, 0.18f) }
        Sound.WHOOSH -> List(2) { noise(0.35f, 0.06f, 5f) }
    }

    private fun silence(sec: Float) = FloatArray((rate * sec).toInt())

    /** Vowel glides from [v0] to [v1] where 0 is a closed "oo" and 1 an open "ah". */
    private fun voice(sec: Float, f0: Float, f1: Float, v0: Float, v1: Float, vibrato: Float = 0f, breath: Float = 0.04f): FloatArray {
        val n = (rate * sec).toInt()
        val out = FloatArray(n)
        var phase = 0f
        val y = FloatArray(6)
        for (i in 0 until n) {
            val u = i.toFloat() / n
            val t = i.toFloat() / rate
            val s = u * u * (3 - 2 * u)
            val f = f0 + (f1 - f0) * s + vibrato * sin(2 * PI.toFloat() * 6.2f * t)
            phase += f / rate
            phase -= phase.toInt()
            val open = 0.62f
            val pulse = if (phase < open) 0.5f * (1f - cos(2 * PI.toFloat() * phase / open)) else 0f
            val src = pulse - 0.31f + (Random.nextFloat() - 0.5f) * breath * 2f
            val v = v0 + (v1 - v0) * s
            val a = resonate(src, 480f + 620f * v, 130f, y, 0)
            val b = resonate(src, 1250f + 750f * v, 190f, y, 2)
            val c = resonate(src, 3300f, 320f, y, 4)
            val env = (u / 0.12f).coerceAtMost(1f) * ((1f - u) / 0.30f).coerceAtMost(1f)
            out[i] = (src * 0.35f + a * 0.9f + b * 0.45f + c * 0.15f) * env
        }
        return normalise(out, 0.42f)
    }

    private fun resonate(x: Float, f: Float, bw: Float, y: FloatArray, o: Int): Float {
        val r = exp(-PI.toFloat() * bw / rate)
        val c = 2f * r * cos(2f * PI.toFloat() * f / rate)
        val v = (1f - r) * x + c * y[o] - r * r * y[o + 1]
        y[o + 1] = y[o]
        y[o] = v
        return v
    }

    private fun tone(sec: Float, freq: (Float) -> Float): FloatArray {
        val n = (rate * sec).toInt()
        var p = 0f
        return normalise(FloatArray(n) {
            val t = it.toFloat() / rate
            p += freq(t) / rate
            sin(2 * PI.toFloat() * p) * exp(-t * 5f / sec) * (it / 40f).coerceAtMost(1f)
        }, 0.45f)
    }

    private fun bells(notes: FloatArray): FloatArray {
        val n = (rate * (0.09f * notes.size + 0.7f)).toInt()
        val out = FloatArray(n)
        notes.forEachIndexed { k, f ->
            val start = (rate * 0.09f * k).toInt()
            for (i in start until n) {
                val t = (i - start).toFloat() / rate
                out[i] += (sin(2 * PI.toFloat() * f * t) + 0.3f * sin(2 * PI.toFloat() * f * 2.76f * t) * exp(-9f * t)) * exp(-5f * t) * (t * 400f).coerceAtMost(1f)
            }
        }
        return normalise(out, 0.32f)
    }

    private fun noise(sec: Float, colour: Float, decay: Float): FloatArray {
        val n = (rate * sec).toInt()
        var lp = 0f
        return normalise(FloatArray(n) {
            lp += (Random.nextFloat() * 2 - 1 - lp) * colour
            val u = it.toFloat() / n
            lp * sin(PI.toFloat() * (u * 0.9f + 0.1f)) * exp(-decay * it / rate * 0.3f)
        }, 0.3f)
    }

    private fun crunch(sec: Float): FloatArray {
        val n = (rate * sec).toInt()
        var lp = 0f
        return normalise(FloatArray(n) {
            if (it % 5 == 0) lp += (Random.nextFloat() * 2 - 1 - lp) * 0.6f
            lp * exp(-34f * it / rate)
        }, 0.34f)
    }

    private fun purrLoop(): FloatArray {
        val n = rate * 2
        var lp = 0f
        val out = FloatArray(n) {
            val t = it.toFloat() / rate
            val cycle = 0.5f - 0.5f * cos(2 * PI.toFloat() * 0.5f * t)
            val pulse = exp(-((t * 25f) % 1f) * 5f)
            lp += ((Random.nextFloat() * 2 - 1) - lp) * 0.10f
            (sin(2 * PI.toFloat() * 75f * t) * 0.5f + sin(2 * PI.toFloat() * 150f * t) * 0.45f + sin(2 * PI.toFloat() * 300f * t) * 0.18f + lp * 1.6f) *
                pulse * (0.45f + 0.55f * cycle)
        }
        return normalise(out, 0.5f)
    }

    private fun normalise(x: FloatArray, peak: Float): FloatArray {
        val m = x.maxOfOrNull { kotlin.math.abs(it) } ?: return x
        if (m > 1e-6f) for (i in x.indices) x[i] *= peak / m
        return x
    }

    private fun pcm(x: FloatArray) = ShortArray(x.size) { (x[it] * 32767f).toInt().toShort() }

    private fun wav(x: FloatArray): ByteArray {
        val data = pcm(x)
        val b = ByteBuffer.allocate(44 + data.size * 2).order(ByteOrder.LITTLE_ENDIAN)
        b.put("RIFF".toByteArray()).putInt(36 + data.size * 2).put("WAVEfmt ".toByteArray()).putInt(16)
        b.putShort(1).putShort(1).putInt(rate).putInt(rate * 2).putShort(2).putShort(16)
        b.put("data".toByteArray()).putInt(data.size * 2)
        data.forEach(b::putShort)
        return b.array()
    }

    private fun loopTrack(x: FloatArray): AudioTrack {
        val data = pcm(x)
        return AudioTrack.Builder().setAudioAttributes(attributes)
            .setAudioFormat(AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_16BIT).setSampleRate(rate).setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
            .setBufferSizeInBytes(data.size * 2)
            .setTransferMode(AudioTrack.MODE_STATIC)
            .build().apply { write(data, 0, data.size); setLoopPoints(0, data.size, -1); setVolume(0f) }
    }
}
