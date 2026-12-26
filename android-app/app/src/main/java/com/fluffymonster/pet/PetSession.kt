package com.fluffymonster.pet

import android.content.Context
import android.graphics.BitmapFactory
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.os.Handler
import android.os.Looper
import android.util.Log
import android.view.Choreographer
import android.view.MotionEvent
import android.view.SurfaceView
import com.fluffymonster.pet.audio.PetVoice
import com.fluffymonster.pet.engine.Lens
import com.fluffymonster.pet.engine.PetStage
import com.fluffymonster.pet.engine.StageAssets
import com.fluffymonster.pet.play.Album
import com.fluffymonster.pet.play.AlbumPhoto
import com.fluffymonster.pet.play.PetDirector
import com.fluffymonster.pet.play.PetMind
import com.fluffymonster.pet.play.PetStore
import com.fluffymonster.pet.play.PetUi
import com.fluffymonster.pet.play.Spark
import com.fluffymonster.pet.play.Unlock
import java.io.File
import java.time.LocalDate
import java.time.LocalTime
import java.util.concurrent.Executors
import kotlin.math.sqrt

/** Glue between Android (touch, sensors, vsync, lifecycle) and the pet. Main thread only. */
class PetSession(
    context: Context,
    surface: SurfaceView,
    assets: StageAssets,
    private val store: PetStore,
    onUi: (PetUi) -> Unit,
    onToast: (String) -> Unit,
    onSpark: (Spark, Float, Float, Int) -> Unit,
    private val onAlbum: (List<AlbumPhoto>) -> Unit
) : Choreographer.FrameCallback, SensorEventListener {
    private val mind = PetMind(store.load())
    val voice = PetVoice(context).apply { muted = store.muted }
    private val stage = PetStage(context, surface, assets)
    val director: PetDirector
    private val sensors = context.getSystemService(Context.SENSOR_SERVICE) as SensorManager
    private val accelerometer = sensors.getDefaultSensor(Sensor.TYPE_ACCELEROMETER)
    private var running = false
    private var lastNanos = 0L
    private var lastSave = 0L
    private var clockSecond = -1
    private var hour = 12f
    private var lastShake = 0L
    private var restX = 0f
    private var restY = Float.NaN
    private val pacer = FramePacer()
    private val head = FloatArray(2)
    var onHead: (Float, Float) -> Unit = { _, _ -> }

    private val main = Handler(Looper.getMainLooper())
    private val album = Album(File(context.filesDir, "album"))
    private val io = Executors.newSingleThreadExecutor()
    /** Milestones already in the album; each is kept once. */
    private val seen = album.photos().mapTo(HashSet()) { it.tag }

    init {
        director = PetDirector(stage, mind, voice, onSpark, onToast, onUi) { tag ->
            if (seen.add(tag)) photograph(tag) {}
        }
        director.scene = store.scene
        director.snapScene()
        stage.onResize = director.touch::resize
        surface.setOnTouchListener { v, e -> onTouch(e).also { if (e.actionMasked == MotionEvent.ACTION_UP) v.performClick() } }
    }

    private fun onTouch(e: MotionEvent): Boolean {
        val c = director.touch
        val i = e.actionIndex
        when (e.actionMasked) {
            MotionEvent.ACTION_DOWN, MotionEvent.ACTION_POINTER_DOWN -> c.down(e.getPointerId(i), e.getX(i), e.getY(i), e.eventTime)
            MotionEvent.ACTION_MOVE -> for (k in 0 until e.pointerCount) c.move(e.getPointerId(k), e.getX(k), e.getY(k), e.eventTime)
            MotionEvent.ACTION_UP, MotionEvent.ACTION_POINTER_UP -> c.up(e.getPointerId(i), e.getX(i), e.getY(i), e.eventTime)
            MotionEvent.ACTION_CANCEL -> c.cancelAll(e.eventTime)
        }
        return true
    }

    fun photograph(tag: String = Album.SNAP, saved: () -> Unit) = stage.photograph { picture ->
        filed({ album.save(picture, tag, System.currentTimeMillis()) }, saved)
    }

    fun forget(photo: AlbumPhoto) = filed({ photo.file.delete() })

    fun frame(photo: AlbumPhoto) {
        store.portrait = photo.file.name
        filed({})
    }

    /** Changes the album off the main thread, then refreshes the list and the picture on the wall. */
    private fun filed(change: () -> Unit, done: () -> Unit = {}) {
        if (io.isShutdown) return
        val hung = Unlock.PORTRAIT.openAt(mind.level)
        val chosen = store.portrait
        io.execute {
            change()
            val photos = album.photos()
            val picture = if (hung) (photos.firstOrNull { it.file.name == chosen } ?: photos.firstOrNull())?.let { BitmapFactory.decodeFile(it.file.path) } else null
            main.post {
                if (io.isShutdown) return@post
                stage.setPortrait(picture)
                onAlbum(photos)
                done()
            }
        }
    }

    /** Returns false when 3D was asked for but the panel's calibration cannot be read. */
    fun applyDepth(): Boolean {
        val lens = if (store.depth) Lens.ofThisDevice() else null
        stage.lens = lens
        stage.soft = store.soft
        return lens != null || !store.depth
    }

    fun start() {
        if (running) return
        applyDepth()
        running = true
        lastNanos = 0L
        readClock()
        mind.open(System.currentTimeMillis(), LocalDate.now().toEpochDay(), hour)
        director.arrive()
        filed({})
        Choreographer.getInstance().postFrameCallback(this)
        accelerometer?.let { sensors.registerListener(this, it, SensorManager.SENSOR_DELAY_GAME) }
    }

    fun stop() {
        if (!running) return
        running = false
        Choreographer.getInstance().removeFrameCallback(this)
        sensors.unregisterListener(this)
        director.settle()
        mind.close(System.currentTimeMillis())
        store.store(mind.save)
    }

    fun destroy() {
        stop()
        io.shutdown()
        voice.release()
        stage.destroy()
    }

    private fun readClock() {
        val time = LocalTime.now()
        if (time.second == clockSecond) return
        clockSecond = time.second
        hour = time.toSecondOfDay() / 3600f
        mind.clock(System.currentTimeMillis(), hour)
        stage.setClock(time.toSecondOfDay())
    }

    override fun doFrame(nanos: Long) {
        if (!running) return
        Choreographer.getInstance().postFrameCallback(this)
        // Five eyes take longer than one refresh; an even 30 looks smoother than a mix of 60 and 30.
        val deep = stage.lens != null
        if (deep && nanos - lastNanos < DEEP_FRAME_NANOS) return
        val raw = if (lastNanos == 0L) 1f / 60f else (nanos - lastNanos) * 1e-9f
        lastNanos = nanos
        if (!deep) pacer.frame(raw)?.let(stage::setQuality)
        readClock()
        val began = System.nanoTime()
        director.update(raw.coerceIn(0.001f, 0.05f), android.os.SystemClock.uptimeMillis())
        pacer.work += System.nanoTime() - began
        if (stage.render(nanos)) pacer.shown++
        director.headPixel(head)
        onHead(head[0], head[1])
        val now = System.currentTimeMillis()
        if (now - lastSave > 5000L) {
            lastSave = now
            mind.close(now)
            store.store(mind.save)
        }
    }

    override fun onSensorChanged(e: SensorEvent) {
        val (x, y, z) = e.values
        if (restY.isNaN()) { restX = x; restY = y }
        // Drifting baseline: any resting angle feels neutral after a few seconds.
        restX += (x - restX) * 0.006f
        restY += (y - restY) * 0.006f
        director.tiltX = (-(x - restX) / 5f).coerceIn(-1f, 1f)
        director.tiltY = ((y - restY) / 5f).coerceIn(-1f, 1f)
        val g = sqrt(x * x + y * y + z * z) / 9.81f
        if (g > 2.3f && e.timestamp - lastShake > 1_500_000_000L) {
            lastShake = e.timestamp
            director.shake()
        }
    }

    override fun onAccuracyChanged(s: Sensor?, a: Int) = Unit

    private companion object {
        /** A little under 1/30 s, so vsync jitter never costs an extra refresh. */
        const val DEEP_FRAME_NANOS = 29_000_000L
    }
}

/** Lowers fur quality when frames run long and raises it again only after a long calm stretch. */
class FramePacer {
    var work = 0L
    /** Frames that really reached the display; Filament skips when the GPU is behind. */
    var shown = 0
    private var time = 0f
    private var frames = 0
    private var level = 0
    private var good = 0
    private var floor = 0
    private var warmup = 4f

    fun frame(dt: Float): Int? {
        if (dt > 0.5f) return null
        if (warmup > 0f) { warmup -= dt; shown = 0; work = 0L; return null }
        time += dt
        frames++
        if (time < 2f) return null
        val fps = shown / time
        shown = 0
        val cpu = work / 1e6f / frames
        time = 0f
        frames = 0
        Log.d("PetPacer", "fps=%.1f level=%d cpu=%.1fms".format(fps, level, cpu))
        work = 0L
        if (fps < 50f && level < 2) {
            floor = level + 1
            good = 0
            return ++level
        }
        good = if (fps > 58f) good + 1 else 0
        if (good > 15 && level > floor) {
            good = 0
            return --level
        }
        return null
    }
}
