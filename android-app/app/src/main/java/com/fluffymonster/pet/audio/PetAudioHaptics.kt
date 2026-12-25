package com.fluffymonster.pet.audio

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.os.Build
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import java.util.concurrent.Executors
import kotlin.math.PI
import kotlin.math.exp
import kotlin.math.sin
import kotlin.random.Random

/**
 * Procedural Pixar-creature vocalization synthesizer & Android tactile haptic purring engine.
 * Zero external audio assets needed; produces genuinely cute chirps, giggles, purrs, soft footsteps,
 * happy chomps, sad whimpers, and iridescent bubble pops!
 */
class PetAudioHaptics(context: Context) {

    private val executor = Executors.newSingleThreadExecutor()
    private val sampleRate = 22050
    private var lastPurrMs = 0L
    var muted: Boolean = false

    private val vibrator: Vibrator? = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
        (context.getSystemService(Context.VIBRATOR_MANAGER_SERVICE) as? VibratorManager)?.defaultVibrator
    } else {
        @Suppress("DEPRECATION")
        context.getSystemService(Context.VIBRATOR_SERVICE) as? Vibrator
    }

    fun playPeekCurious() = playAsync {
        // Cute rising questioning "mrrp?"
        val pcm = synthChirp(durSec = 0.24, fStart = 390.0, fEnd = 690.0, vibratoHz = 18.0, volume = 0.28)
        emitPcm(pcm)
    }

    fun playPlushFootstep() = playAsync {
        // Soft muffled padded plush step thump
        val n = (sampleRate * 0.09).toInt()
        val pcm = ShortArray(n)
        for (i in 0 until n) {
            val t = i.toDouble() / sampleRate
            val env = exp(-t * 42.0)
            val freq = 145.0 * exp(-t * 14.0) + 52.0
            val s = sin(2.0 * PI * freq * t) * env * 0.30
            pcm[i] = (s * 32767.0).toInt().coerceIn(-32767, 32767).toShort()
        }
        emitPcm(pcm)
    }

    fun playGreetWave() {
        hapticTick(22, 65)
        playAsync {
            // Cheerful two-syllable monster greeting "pi-pa!"
            val a = synthChirp(0.14, 520.0, 760.0, 14.0, 0.30)
            val gap = ShortArray((sampleRate * 0.04).toInt())
            val b = synthChirp(0.22, 620.0, 920.0, 20.0, 0.32)
            emitPcm(a + gap + b)
        }
    }

    fun playPetPurr() {
        val now = System.currentTimeMillis()
        if (now - lastPurrMs < 380L) return
        lastPurrMs = now
        hapticPurrPulse()
        playAsync {
            // Cozy warm rhythmic cat-monster purr
            val dur = 0.36
            val n = (sampleRate * dur).toInt()
            val pcm = ShortArray(n)
            for (i in 0 until n) {
                val t = i.toDouble() / sampleRate
                val env = sin(PI * (t / dur))
                val pulse = 0.55 + 0.45 * sin(2.0 * PI * 24.0 * t)
                val tone = sin(2.0 * PI * 165.0 * t) * 0.6 + sin(2.0 * PI * 330.0 * t) * 0.25
                val s = tone * pulse * env * 0.22
                pcm[i] = (s * 32767.0).toInt().coerceIn(-32767, 32767).toShort()
            }
            emitPcm(pcm)
        }
    }

    fun playTickleGiggle() {
        hapticTick(30, 80)
        playAsync {
            // Bubbly rapid 4-note monster giggle!
            val notes = doubleArrayOf(640.0, 790.0, 720.0, 920.0)
            var combined = ShortArray(0)
            for (f in notes) {
                combined += synthChirp(0.095, f, f * 1.18, 22.0, 0.28)
                combined += ShortArray((sampleRate * 0.025).toInt())
            }
            emitPcm(combined)
        }
    }

    fun playPokeSqueak() {
        hapticTick(18, 95)
        playAsync {
            emitPcm(synthChirp(0.16, 780.0, 1180.0, 12.0, 0.28))
        }
    }

    fun playFeedChomp() {
        hapticTick(28, 85)
        playAsync {
            // Crunchy happy nibbles + joyful chirp
            var out = ShortArray(0)
            repeat(3) {
                val n = (sampleRate * 0.11).toInt()
                val bite = ShortArray(n)
                for (i in 0 until n) {
                    val t = i.toDouble() / sampleRate
                    val env = exp(-t * 28.0)
                    val noise = (Random.nextDouble() * 2.0 - 1.0) * 0.55
                    val thump = sin(2.0 * PI * 220.0 * t) * 0.45
                    bite[i] = ((noise + thump) * env * 0.30 * 32767.0).toInt().coerceIn(-32767, 32767).toShort()
                }
                out += bite + ShortArray((sampleRate * 0.06).toInt())
            }
            out += synthChirp(0.24, 580.0, 960.0, 16.0, 0.30)
            emitPcm(out)
        }
    }

    fun playSadWhimper() = playAsync {
        // Soft descending sympathetic "mmm-ooo..."
        emitPcm(synthChirp(0.42, 460.0, 310.0, 9.0, 0.22))
    }

    fun playComfortHeal() {
        hapticPurrPulse()
        playAsync {
            val sigh = synthChirp(0.22, 370.0, 440.0, 8.0, 0.22)
            val gap = ShortArray((sampleRate * 0.06).toInt())
            val bloom = synthChirp(0.32, 480.0, 880.0, 16.0, 0.30)
            emitPcm(sigh + gap + bloom)
        }
    }

    fun playBubblePop() {
        hapticTick(14, 55)
        playAsync {
            emitPcm(synthChirp(0.085, 420.0, 1450.0, 0.0, 0.26))
        }
    }

    fun playBreezeWhoosh() = playAsync {
        val dur = 0.65
        val n = (sampleRate * dur).toInt()
        val pcm = ShortArray(n)
        var lp = 0.0
        for (i in 0 until n) {
            val t = i.toDouble() / sampleRate
            val env = sin(PI * (t / dur)) * sin(PI * (t / dur))
            val white = Random.nextDouble() * 2.0 - 1.0
            lp += (white - lp) * 0.08
            val s = lp * env * 0.42
            pcm[i] = (s * 32767.0).toInt().coerceIn(-32767, 32767).toShort()
        }
        emitPcm(pcm)
    }

    private fun synthChirp(
        durSec: Double,
        fStart: Double,
        fEnd: Double,
        vibratoHz: Double,
        volume: Double
    ): ShortArray {
        val n = (sampleRate * durSec).toInt()
        val pcm = ShortArray(n)
        var phase = 0.0
        for (i in 0 until n) {
            val u = i.toDouble() / n
            val t = i.toDouble() / sampleRate
            val env = sin(PI * u) * (1.0 - 0.15 * u)
            val f = fStart + (fEnd - fStart) * (u * u * (3.0 - 2.0 * u)) +
                if (vibratoHz > 0.0) sin(2.0 * PI * vibratoHz * t) * 18.0 else 0.0
            phase += 2.0 * PI * f / sampleRate
            // Warm harmonic creature formant (fundamental + gentle 2nd & 3rd)
            val wave = sin(phase) * 0.70 + sin(phase * 2.0) * 0.22 + sin(phase * 3.0) * 0.08
            pcm[i] = (wave * env * volume * 32767.0).toInt().coerceIn(-32767, 32767).toShort()
        }
        return pcm
    }

    private fun emitPcm(pcm: ShortArray) {
        if (muted || pcm.isEmpty()) return
        val minBuf = AudioTrack.getMinBufferSize(
            sampleRate, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT
        ).coerceAtLeast(pcm.size * 2)
        val track = AudioTrack.Builder()
            .setAudioAttributes(
                AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_GAME)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                    .build()
            )
            .setAudioFormat(
                AudioFormat.Builder()
                    .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                    .setSampleRate(sampleRate)
                    .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                    .build()
            )
            .setBufferSizeInBytes(minBuf)
            .setTransferMode(AudioTrack.MODE_STATIC)
            .build()
        try {
            track.write(pcm, 0, pcm.size)
            track.play()
            val sleepMs = ((pcm.size.toDouble() / sampleRate) * 1000.0).toLong() + 30L
            Thread.sleep(sleepMs)
        } catch (_: Throwable) {
            // Non-fatal audio playback interruption on background/shutdown
        } finally {
            runCatching { track.stop() }
            runCatching { track.release() }
        }
    }

    private fun hapticTick(durationMs: Long, amplitude: Int) {
        val v = vibrator ?: return
        runCatching {
            v.vibrate(VibrationEffect.createOneShot(durationMs, amplitude.coerceIn(1, 255)))
        }
    }

    private fun hapticPurrPulse() {
        val v = vibrator ?: return
        runCatching {
            val timings = longArrayOf(0, 35, 30, 45, 30, 35)
            val amps = intArrayOf(0, 42, 0, 58, 0, 36)
            v.vibrate(VibrationEffect.createWaveform(timings, amps, -1))
        }
    }

    private fun playAsync(block: () -> Unit) {
        if (!executor.isShutdown) {
            executor.execute(block)
        }
    }

    fun release() {
        executor.shutdownNow()
    }
}
