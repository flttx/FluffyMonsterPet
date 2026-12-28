package com.fluffymonster.pet.ui

import androidx.compose.foundation.Canvas
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.withTransform
import com.fluffymonster.pet.play.Spark
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.sin
import kotlin.random.Random

/** Pooled 2D feedback particles, drawn in one canvas that only ticks while something is alive. */
class SparkField {
    private class P(
        val kind: Spark, var x: Float, var y: Float, var vx: Float, var vy: Float,
        val size: Float, val spin: Float, val life: Float, var age: Float, val hue: Int
    )

    private val live = ArrayList<P>()
    var version by mutableIntStateOf(0)
        private set
    var clock by mutableLongStateOf(0L)
        private set

    fun emit(kind: Spark, x: Float, y: Float, n: Int, dp: Float) {
        repeat(n) {
            if (live.size > 48) live.removeAt(0)
            val burst = if (n > 1) 1f else 0.25f
            val a = Random.nextFloat() * 2 * PI.toFloat()
            val v = (60f + Random.nextFloat() * 130f) * dp * burst
            live += when (kind) {
                Spark.RING -> P(kind, x, y, 0f, 0f, 26f * dp, 0f, 0.42f, 0f, 0)
                Spark.SLEEP -> P(kind, x, y, 14f * dp, -34f * dp, 15f * dp, 0f, 2.6f, 0f, 0)
                else -> P(
                    kind, x + (Random.nextFloat() - 0.5f) * 26f * dp * burst, y, cos(a) * v, sin(a) * v - 60f * dp,
                    (if (kind == Spark.HEART) 13f else 8f) * dp * (0.75f + Random.nextFloat() * 0.6f),
                    (Random.nextFloat() - 0.5f) * 90f, 1.0f + Random.nextFloat() * 0.6f, -it * 0.03f, Random.nextInt(3)
                )
            }
        }
        version++
    }

    val idle get() = live.isEmpty()

    fun step(dt: Float) {
        val it = live.iterator()
        while (it.hasNext()) {
            val p = it.next()
            p.age += dt
            if (p.age < 0f) continue
            p.x += p.vx * dt; p.y += p.vy * dt
            if (p.kind != Spark.SLEEP) {
                val k = exp(-2.4f * dt)
                p.vx *= k; p.vy = p.vy * k - 22f * dt
            }
            if (p.age > p.life) it.remove()
        }
        clock++
    }

    fun draw(scope: DrawScope) = with(scope) {
        for (p in live) {
            if (p.age < 0f) continue
            val u = p.age / p.life
            val alpha = (1f - u * u * u).coerceIn(0f, 1f)
            val grow = (p.age * 9f).coerceAtMost(1f)
            when (p.kind) {
                Spark.RING -> drawCircle(Color.White, p.size * (0.35f + u), Offset(p.x, p.y), 0.55f * (1f - u), Stroke(p.size * 0.10f * (1f - u) + 1f))
                Spark.SLEEP -> zed(p.x + sin(p.age * 2.4f) * p.size * 0.4f, p.y, p.size * (0.6f + 0.6f * u), alpha)
                Spark.HEART -> stamp(p, grow, HEART, HEARTS[p.hue], alpha)
                Spark.STAR -> stamp(p, grow * (1f - 0.5f * u), STAR, STARS[p.hue], alpha)
                else -> drawCircle(Color(0xFFFFF6E8), p.size * 0.5f * (1f - 0.5f * u), Offset(p.x, p.y), alpha * 0.8f)
            }
        }
    }

    private fun DrawScope.stamp(p: P, scale: Float, path: Path, color: Color, alpha: Float) = withTransform({
        translate(p.x, p.y)
        rotate(p.spin * p.age, Offset.Zero)
        scale(p.size * scale, p.size * scale, Offset.Zero)
    }) { drawPath(path, color, alpha) }

    private fun DrawScope.zed(x: Float, y: Float, s: Float, alpha: Float) {
        val c = Color(0xFFFFF6E8)
        val w = s * 0.24f
        drawLine(c, Offset(x, y), Offset(x + s, y), w, StrokeCap.Round, alpha = alpha)
        drawLine(c, Offset(x + s, y), Offset(x, y + s), w, StrokeCap.Round, alpha = alpha)
        drawLine(c, Offset(x, y + s), Offset(x + s, y + s), w, StrokeCap.Round, alpha = alpha)
    }

    private companion object {
        val HEARTS = listOf(Color(0xFFF2607A), Color(0xFFFF8A8F), Color(0xFFE8486A))
        val STARS = listOf(Color(0xFFFFD25E), Color(0xFFFFF0B8), Color(0xFFFFB84A))
        val HEART = Path().apply {
            moveTo(0f, 0.85f)
            cubicTo(-1.25f, 0.05f, -0.95f, -0.85f, -0.42f, -0.85f)
            cubicTo(-0.15f, -0.85f, 0f, -0.62f, 0f, -0.45f)
            cubicTo(0f, -0.62f, 0.15f, -0.85f, 0.42f, -0.85f)
            cubicTo(0.95f, -0.85f, 1.25f, 0.05f, 0f, 0.85f)
        }
        val STAR = Path().apply {
            for (i in 0..7) {
                val r = if (i % 2 == 0) 1f else 0.36f
                val a = i * PI.toFloat() / 4f
                if (i == 0) moveTo(sin(a) * r, -cos(a) * r) else lineTo(sin(a) * r, -cos(a) * r)
            }
            close()
        }
    }
}

/** [minNanos] holds redraws back: each one repaints the full-screen overlay on the GPU that 3D needs. */
@Composable
fun SparkLayer(field: SparkField, minNanos: Long, modifier: Modifier) {
    LaunchedEffect(field.version, minNanos) {
        var last = withFrameNanos { it }
        while (!field.idle) withFrameNanos {
            if (it - last >= minNanos) {
                field.step(((it - last) * 1e-9f).coerceIn(0f, 0.05f))
                last = it
            }
        }
    }
    Canvas(modifier) {
        field.clock
        field.draw(this)
    }
}
