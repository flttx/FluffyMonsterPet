package com.fluffymonster.pet.engine

import android.os.Environment
import android.util.Log
import com.google.android.filament.Camera
import com.google.android.filament.Engine
import com.google.android.filament.EntityManager
import com.google.android.filament.MaterialInstance
import com.google.android.filament.RenderTarget
import com.google.android.filament.Renderer
import com.google.android.filament.Scene
import com.google.android.filament.Texture
import com.google.android.filament.TextureSampler
import com.google.android.filament.View
import com.google.android.filament.Viewport
import java.io.File
import org.json.JSONObject

/** Lenticular sheet of this very panel. [pitch] and [offset] are in subpixels. */
data class Lens(val pitch: Float, val slope: Float, val offset: Float) {
    companion object {
        /** Factory calibration, stored per device; the same file PixelLeap reads. Null means it cannot be known, so no guess is made. */
        @Suppress("DEPRECATION")
        fun ofThisDevice(): Lens? = try {
            val file = File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOCUMENTS), "calibration_result.json")
            val j = JSONObject(file.readText())
            Lens(j.getDouble("pitch").toFloat(), j.getDouble("tan").toFloat(), j.getDouble("offset").toFloat()).takeIf { it.pitch > 0f }
        } catch (e: Exception) {
            Log.i("LensDisplay", "no calibration: $e")
            null
        }
    }
}

/**
 * Draws the scene once per eye position and weaves the pictures under the lenses.
 * All cameras share the plane through the pet, so it sits on the glass and the room falls away behind.
 */
class Lightfield(private val engine: Engine, scene: Scene, private val weave: MaterialInstance, quad: Int, private val lens: Lens) {
    private class Eye(val view: View, val camera: Camera, val entity: Int, val target: RenderTarget)

    private val color = Texture.Builder().width(WIDTH).height(HEIGHT).depth(EYES).levels(1).sampler(Texture.Sampler.SAMPLER_2D_ARRAY)
        .format(Texture.InternalFormat.RGBA8).usage(Texture.Usage.COLOR_ATTACHMENT or Texture.Usage.SAMPLEABLE).build(engine)
    private val depth = Texture.Builder().width(WIDTH).height(HEIGHT).levels(1).sampler(Texture.Sampler.SAMPLER_2D)
        .format(Texture.InternalFormat.DEPTH24).usage(Texture.Usage.DEPTH_ATTACHMENT).build(engine)
    private val eyes = List(EYES) { i ->
        val target = RenderTarget.Builder().texture(RenderTarget.AttachmentPoint.COLOR, color).layer(RenderTarget.AttachmentPoint.COLOR, i)
            .texture(RenderTarget.AttachmentPoint.DEPTH, depth).build(engine)
        val entity = EntityManager.get().create()
        val camera = engine.createCamera(entity)
        Eye(plainView(scene, camera).apply { renderTarget = target; viewport = Viewport(0, 0, WIDTH, HEIGHT) }, camera, entity, target)
    }
    private val sheet = engine.createScene().apply { addEntity(quad) }
    private val sheetEntity = EntityManager.get().create()
    private val sheetView = plainView(sheet, engine.createCamera(sheetEntity))

    private var turn = 0
    private var fresh = 3

    init {
        weave.setParameter("eyes", color, TextureSampler(TextureSampler.MinFilter.LINEAR, TextureSampler.MagFilter.LINEAR, TextureSampler.WrapMode.CLAMP_TO_EDGE))
        weave.setParameter("subpixel", 1f / lens.pitch)
        weave.setParameter("lastEye", (EYES - 1).toFloat())
    }

    private fun plainView(s: Scene, c: Camera) = engine.createView().apply {
        scene = s; camera = c
        isPostProcessingEnabled = false
        isShadowingEnabled = false
        antiAliasing = View.AntiAliasing.NONE
        setScreenSpaceRefractionEnabled(false)
    }

    /** The surface must match the panel pixel for pixel; [x], [y] place it on the panel. */
    fun resize(width: Int, height: Int, x: Int, y: Int) {
        sheetView.viewport = Viewport(0, 0, width, height)
        // base = offset + 3 slope row + 3 (width - 1 - column), rows from the top; gl_FragCoord sits on pixel centres, y up.
        val px = -3f / lens.pitch
        val py = -3f * lens.slope / lens.pitch
        val c = (lens.offset + 3f * (width - 1 - x) + 3f * lens.slope * (height - 1 + y)) / lens.pitch - 0.5f * (px + py)
        weave.setParameter("phase", px, py, c - kotlin.math.floor(c))
    }

    fun aim(eye: FloatArray, target: FloatArray, right: FloatArray, distance: Float, fov: Double, tanX: Float, aspect: Double, near: Double, far: Double) {
        val step = STEP * distance / REST_DISTANCE
        for ((i, e) in eyes.withIndex()) {
            val d = (i - (EYES - 1) / 2f) * step
            val dx = (right[0] * d).toDouble(); val dy = (right[1] * d).toDouble(); val dz = (right[2] * d).toDouble()
            e.camera.setProjection(fov, aspect, near, far, Camera.Fov.VERTICAL)
            // Filament counts shift in viewport widths, half of what clip space would say.
            e.camera.setShift((d / (2f * distance * tanX)).toDouble(), 0.0)
            e.camera.lookAt(eye[0] + dx, eye[1] + dy, eye[2] + dz, target[0] + dx, target[1] + dy, target[2] + dz, 0.0, 1.0, 0.0)
        }
    }

    fun render(renderer: Renderer) {
        // The GPU can afford about two pictures per frame, so the eyes take turns, never two neighbours at once.
        if (fresh > 0) {
            fresh--
            for (e in eyes) renderer.render(e.view)
        } else repeat(PER_FRAME) {
            renderer.render(eyes[turn].view)
            turn = (turn + 3) % EYES
        }
        renderer.render(sheetView)
    }

    fun destroy() {
        for (e in eyes) {
            engine.destroyView(e.view)
            engine.destroyRenderTarget(e.target)
            engine.destroyCameraComponent(e.entity)
            EntityManager.get().destroy(e.entity)
        }
        engine.destroyView(sheetView)
        engine.destroyScene(sheet)
        engine.destroyCameraComponent(sheetEntity)
        EntityManager.get().destroy(sheetEntity)
        engine.destroyTexture(color)
        engine.destroyTexture(depth)
    }

    companion object {
        const val EYES = 5
        /** One column per lens: 1200 px * 3 subpixels / pitch 10 leaves 360 distinct columns per eye. */
        const val WIDTH = 360
        const val HEIGHT = 576
        const val SHELLS = 4
        const val FUR_TILE = 9f
        const val FUR_SHADE = 0.3f
        private const val PER_FRAME = 2
        private const val STEP = 0.074f
        private const val REST_DISTANCE = 4.47f
    }
}
