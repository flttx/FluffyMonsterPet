package com.fluffymonster.pet.engine

import android.content.Context
import android.graphics.BitmapFactory
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.opengl.Matrix
import android.view.Choreographer
import android.view.MotionEvent
import android.view.Surface
import android.view.SurfaceView
import com.fluffymonster.pet.audio.PetAudioHaptics
import com.google.android.filament.Box
import com.google.android.filament.Camera
import com.google.android.filament.ColorGrading
import com.google.android.filament.Engine
import com.google.android.filament.EntityManager
import com.google.android.filament.Filament
import com.google.android.filament.IndexBuffer
import com.google.android.filament.IndirectLight
import com.google.android.filament.LightManager
import com.google.android.filament.Material
import com.google.android.filament.MaterialInstance
import com.google.android.filament.RenderableManager
import com.google.android.filament.Renderer
import com.google.android.filament.Scene
import com.google.android.filament.SwapChain
import com.google.android.filament.Texture
import com.google.android.filament.TextureSampler
import com.google.android.filament.VertexBuffer
import com.google.android.filament.View
import com.google.android.filament.Viewport
import com.google.android.filament.android.DisplayHelper
import com.google.android.filament.android.TextureHelper
import com.google.android.filament.android.UiHelper
import com.google.android.filament.gltfio.AssetLoader
import com.google.android.filament.gltfio.FilamentAsset
import com.google.android.filament.gltfio.Gltfio
import com.google.android.filament.gltfio.ResourceLoader
import com.google.android.filament.gltfio.UbershaderProvider
import com.google.android.filament.utils.KTX1Loader
import com.google.android.filament.utils.Utils
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.hypot
import kotlin.math.sin
import kotlin.math.sqrt
import kotlin.random.Random

enum class TouchZone { HEAD, BELLY, CHEEK, PAW, BACKGROUND }

data class ParticleEvent(
    val id: Long,
    val normX: Float,
    val normY: Float,
    val kind: String // "heart", "sparkle", "bubble_pop", "crumb", "breeze"
)

private data class BubbleEntity(
    val entity: Int,
    var active: Boolean = false,
    var x: Float = 0f,
    var y: Float = 0f,
    var z: Float = 0f,
    var vx: Float = 0f,
    var vy: Float = 0f,
    var radius: Float = 0.08f,
    var age: Float = 0f,
    var phase: Float = 0f
)

/**
 * Google Filament 1.82.0 Studio PBR + 36-Shell Wind/Inertia Plush Renderer.
 * Drives custom compiled .filamat shaders, studio IBL lighting, soft shadows,
 * interactive 3D soap bubbles, drag-to-feed snack, gyro camera parallax, and zone-based touch!
 */
class PetSceneRenderer(
    private val context: Context,
    private val surfaceView: SurfaceView,
    val emotionEngine: EmotionEngine,
    val audioHaptics: PetAudioHaptics,
    private val onSnapshot: (EmotionSnapshot) -> Unit,
    private val onParticle: (ParticleEvent) -> Unit
) : SensorEventListener {

    companion object {
        init {
            Filament.init()
            Gltfio.init()
            Utils.init()
        }
        private const val MAX_BUBBLES = 7
    }

    private val engine: Engine = Engine.create()
    private val renderer: Renderer = engine.createRenderer()
    private val scene: Scene = engine.createScene()
    private val view: View = engine.createView()
    private val cameraEntity: Int = EntityManager.get().create()
    private val camera: Camera = engine.createCamera(cameraEntity)
    private val uiHelper = UiHelper(UiHelper.ContextErrorPolicy.DONT_CHECK)
    private val displayHelper = DisplayHelper(context)
    private var swapChain: SwapChain? = null

    private val assetLoader = AssetLoader(engine, UbershaderProvider(engine), EntityManager.get())
    private val resourceLoader = ResourceLoader(engine, true)
    private var monsterAsset: FilamentAsset? = null
    private var animController: AnimationController? = null

    // Custom compiled Filament materials & instances
    private val materials = mutableListOf<Material>()
    private val textures = mutableListOf<Texture>()
    private val buffersToDestroy = mutableListOf<Any>()
    private val sceneEntities = mutableListOf<Int>()

    private var furShellMatInst: MaterialInstance? = null
    private var bodyMatInst: MaterialInstance? = null
    private var eyeMatInst: MaterialInstance? = null
    private var tearMatInst: MaterialInstance? = null
    private var backdropMatInst: MaterialInstance? = null
    private var bubbleMatInst: MaterialInstance? = null
    private var snackMatInst: MaterialInstance? = null
    private var indirectLight: IndirectLight? = null

    // Interactive 3D toys
    private val bubbles = mutableListOf<BubbleEntity>()
    private var snackEntity: Int = 0
    private var snackActive: Boolean = false
    private var snackX = 0f
    private var snackY = 0.55f
    private var snackZ = 0.36f

    // Real-time finger petting & brushing state (fed directly into PlushFurShell vertex shader!)
    private var petWorldX = 0f
    private var petWorldY = 0.55f
    private var petWorldZ = 0.25f
    private var petDirX = 0f
    private var petDirY = 0f
    private var petDirZ = 0f
    private var petStrength = 0f
    private var lastTouchX = 0f
    private var lastTouchY = 0f
    private var touchDownMs = 0L
    private var isDraggingPet = false
    private var activeTouchZone = TouchZone.BACKGROUND
    private var strokeAccum = 0f

    // Adjustable user controls
    var furThickness: Float = 1.04f

    // Gyroscope / Accelerometer parallax + shake detection
    private val sensorManager = context.getSystemService(Context.SENSOR_SERVICE) as? SensorManager
    private var gyroTargetX = 0f
    private var gyroTargetY = 0f
    private var gyroCamX = 0f
    private var gyroCamY = 0f
    private var lastShakeMs = 0L

    // Render loop state
    private val choreographer = Choreographer.getInstance()
    private var isRunning = false
    private var lastFrameNanos = 0L
    private var totalTimeSec = 0f
    private var lastUiEmitMs = 0L
    private var lastSadWhimperMs = 0L
    private var nextParticleId = 1L
    private var viewportW = 1080
    private var viewportH = 1920
    private val xformScratch = FloatArray(16)

    private val frameCallback = object : Choreographer.FrameCallback {
        override fun doFrame(frameTimeNanos: Long) {
            if (!isRunning) return
            choreographer.postFrameCallback(this)

            val dt = if (lastFrameNanos == 0L) 1f / 60f else {
                ((frameTimeNanos - lastFrameNanos) * 1e-9f).coerceIn(0.001f, 0.05f)
            }
            lastFrameNanos = frameTimeNanos
            totalTimeSec += dt

            stepSimulation(dt)
            renderFrame(frameTimeNanos)
        }
    }

    init {
        configureView()
        setupStudioLighting()
        setupBackdropAndShadowFloor()
        setupInteractiveToys()
        loadMonsterAsset()
        attachSurfaceHelper()
    }

    private fun configureView() {
        view.scene = scene
        view.camera = camera
        view.antiAliasing = View.AntiAliasing.FXAA
        view.multiSampleAntiAliasingOptions = View.MultiSampleAntiAliasingOptions().apply {
            enabled = true
            sampleCount = 4
        }
        view.ambientOcclusionOptions = View.AmbientOcclusionOptions().apply {
            enabled = true
            radius = 0.22f
            intensity = 0.72f
        }
        view.colorGrading = ColorGrading.Builder()
            .toneMapping(ColorGrading.ToneMapping.ACES_LEGACY)
            .build(engine)
        view.isShadowingEnabled = true
    }

    private fun setupStudioLighting() {
        // 1. Studio softbox IBL baked with cmgen
        val iblBuf = readAssetByteBuffer("ibl/ibl_ibl.ktx")
        indirectLight = KTX1Loader.createIndirectLight(engine, iblBuf).indirectLight?.apply {
            intensity = 34_000f
            scene.indirectLight = this
        }

        // 2. Warm Key Sun Light (top-right-front) casting soft shadows on floor
        val keyLight = EntityManager.get().create()
        LightManager.Builder(LightManager.Type.DIRECTIONAL)
            .color(1.0f, 0.95f, 0.88f)
            .intensity(72_000f)
            .direction(-0.42f, -0.68f, -0.60f)
            .castShadows(true)
            .shadowOptions(LightManager.ShadowOptions().apply {
                mapSize = 1024
                shadowCascades = 1
                constantBias = 0.002f
                normalBias = 0.45f
            })
            .build(engine, keyLight)
        scene.addEntity(keyLight)
        sceneEntities.add(keyLight)

        // 3. Golden Backlit Rim Light (makes the 36-shell silky plush fur edges glow!)
        val rimLight = EntityManager.get().create()
        LightManager.Builder(LightManager.Type.DIRECTIONAL)
            .color(1.0f, 0.93f, 0.80f)
            .intensity(52_000f)
            .direction(0.32f, -0.45f, 0.83f)
            .castShadows(false)
            .build(engine, rimLight)
        scene.addEntity(rimLight)
        sceneEntities.add(rimLight)

        // 4. Cool Sky Fill Light (keeps shadow folds lush & luminous)
        val fillLight = EntityManager.get().create()
        LightManager.Builder(LightManager.Type.DIRECTIONAL)
            .color(0.80f, 0.92f, 1.0f)
            .intensity(24_000f)
            .direction(0.75f, -0.25f, -0.58f)
            .castShadows(false)
            .build(engine, fillLight)
        scene.addEntity(fillLight)
        sceneEntities.add(fillLight)
    }

    private fun setupBackdropAndShadowFloor() {
        // Fullscreen device-space mood gradient backdrop quad
        val bgMat = loadMaterial("materials/cozy_backdrop.filamat")
        val bgInst = bgMat.createInstance().also { backdropMatInst = it }
        bgInst.setParameter("topColor", 0.84f, 0.73f, 0.61f)
        bgInst.setParameter("midColor", 0.92f, 0.84f, 0.74f)
        bgInst.setParameter("bottomColor", 0.96f, 0.91f, 0.84f)

        // Clip-space quad vertices (x, y, z, u, v)
        val quadVerts = floatArrayOf(
            -1f, -1f, 0.9999f, 0f, 0f,
             1f, -1f, 0.9999f, 1f, 0f,
             1f,  1f, 0.9999f, 1f, 1f,
            -1f,  1f, 0.9999f, 0f, 1f
        )
        val quadIdx = shortArrayOf(0, 1, 2, 0, 2, 3)
        val bgVb = VertexBuffer.Builder()
            .vertexCount(4)
            .bufferCount(1)
            .attribute(VertexBuffer.VertexAttribute.POSITION, 0, VertexBuffer.AttributeType.FLOAT3, 0, 20)
            .attribute(VertexBuffer.VertexAttribute.UV0, 0, VertexBuffer.AttributeType.FLOAT2, 12, 20)
            .build(engine)
        bgVb.setBufferAt(engine, 0, floatBuffer(quadVerts))
        val bgIb = IndexBuffer.Builder().indexCount(6).bufferType(IndexBuffer.Builder.IndexType.USHORT).build(engine)
        bgIb.setBuffer(engine, shortBuffer(quadIdx))
        buffersToDestroy.add(bgVb); buffersToDestroy.add(bgIb)

        val bgEntity = EntityManager.get().create()
        RenderableManager.Builder(1)
            .boundingBox(Box(0f, 0f, 0f, 10f, 10f, 10f))
            .geometry(0, RenderableManager.PrimitiveType.TRIANGLES, bgVb, bgIb)
            .material(0, bgInst)
            .culling(false)
            .receiveShadows(false)
            .castShadows(false)
            .priority(0)
            .build(engine, bgEntity)
        scene.addEntity(bgEntity)
        sceneEntities.add(bgEntity)

        // Soft studio contact shadow catcher floor plane at Y = 0
        val shMat = loadMaterial("materials/shadow_catcher.filamat")
        val shInst = shMat.createInstance()
        shInst.setParameter("shadowStrength", 0.28f)

        val s = 3.2f
        val flVerts = floatArrayOf(
            -s, 0f, -s,   s, 0f, -s,   s, 0f, s,   -s, 0f, s
        )
        val flVb = VertexBuffer.Builder()
            .vertexCount(4)
            .bufferCount(1)
            .attribute(VertexBuffer.VertexAttribute.POSITION, 0, VertexBuffer.AttributeType.FLOAT3, 0, 12)
            .build(engine)
        flVb.setBufferAt(engine, 0, floatBuffer(flVerts))
        val flIb = IndexBuffer.Builder().indexCount(6).bufferType(IndexBuffer.Builder.IndexType.USHORT).build(engine)
        flIb.setBuffer(engine, shortBuffer(shortArrayOf(0, 2, 1, 0, 3, 2)))
        buffersToDestroy.add(flVb); buffersToDestroy.add(flIb)

        val flEntity = EntityManager.get().create()
        RenderableManager.Builder(1)
            .boundingBox(Box(0f, 0f, 0f, s, 0.05f, s))
            .geometry(0, RenderableManager.PrimitiveType.TRIANGLES, flVb, flIb)
            .material(0, shInst)
            .receiveShadows(true)
            .castShadows(false)
            .priority(1)
            .build(engine, flEntity)
        scene.addEntity(flEntity)
        sceneEntities.add(flEntity)
    }

    private fun setupInteractiveToys() {
        // Shared smooth UV sphere geometry for iridescent soap bubbles & floating berry snack!
        val (sphVb, sphIb, sphIdxCount) = buildSphereMesh(16, 12)
        val bubMat = loadMaterial("materials/toy_bubble.filamat")
        val bubInst = bubMat.createInstance().also { bubbleMatInst = it }
        bubInst.setParameter("time", 0f)
        bubInst.setParameter("opacity", 0.86f)

        repeat(MAX_BUBBLES) {
            val e = EntityManager.get().create()
            RenderableManager.Builder(1)
                .boundingBox(Box(0f, 0f, 0f, 1.2f, 1.2f, 1.2f))
                .geometry(0, RenderableManager.PrimitiveType.TRIANGLES, sphVb, sphIb, 0, sphIdxCount)
                .material(0, bubInst)
                .castShadows(false)
                .receiveShadows(false)
                .priority(6)
                .build(engine, e)
            setEntityTransform(e, 0f, -10f, 0f, 0.001f)
            scene.addEntity(e)
            sceneEntities.add(e)
            bubbles.add(BubbleEntity(entity = e))
        }

        // Cute glowing berry snack orb (uses tear_drop glossy clearcoat material tinted warm berry-peach!)
        val tearMat = loadMaterial("materials/tear_drop.filamat")
        val snInst = tearMat.createInstance().also { snackMatInst = it }
        snInst.setParameter("tearOpacity", 0.95f)
        snInst.setParameter("time", 0f)
        snackEntity = EntityManager.get().create()
        RenderableManager.Builder(1)
            .boundingBox(Box(0f, 0f, 0f, 1.2f, 1.2f, 1.2f))
            .geometry(0, RenderableManager.PrimitiveType.TRIANGLES, sphVb, sphIb, 0, sphIdxCount)
            .material(0, snInst)
            .castShadows(true)
            .receiveShadows(false)
            .priority(5)
            .build(engine, snackEntity)
        setEntityTransform(snackEntity, 0f, -10f, 0f, 0.001f)
        scene.addEntity(snackEntity)
        sceneEntities.add(snackEntity)
    }

    private fun loadMonsterAsset() {
        val glbBuf = readAssetByteBuffer("models/fluffy_monster.glb")
        val asset = assetLoader.createAsset(glbBuf) ?: return
        resourceLoader.loadResources(asset)
        asset.releaseSourceData()
        monsterAsset = asset
        scene.addEntities(asset.entities)

        // Load high-res textures for our custom Filament Cloth/Fur/Eye shaders
        val baseColorTex = loadTexture("textures/monster_base_color.png", srgb = true)
        val furNoiseTex = loadTexture("textures/fur_strands.png", srgb = false)
        val furNormalTex = loadTexture("textures/fur_normal.png", srgb = false)
        val eyeColorTex = loadTexture("textures/eye_color.png", srgb = true)

        val repeatSampler = TextureSampler(
            TextureSampler.MinFilter.LINEAR_MIPMAP_LINEAR,
            TextureSampler.MagFilter.LINEAR,
            TextureSampler.WrapMode.REPEAT
        )
        val clampSampler = TextureSampler(
            TextureSampler.MinFilter.LINEAR_MIPMAP_LINEAR,
            TextureSampler.MagFilter.LINEAR,
            TextureSampler.WrapMode.CLAMP_TO_EDGE
        )

        // Compile & bind custom material instances
        val furMat = loadMaterial("materials/plush_fur_shell.filamat")
        val furInst = furMat.createInstance().also { furShellMatInst = it }
        furInst.setParameter("baseColorMap", baseColorTex, clampSampler)
        furInst.setParameter("furNoiseMap", furNoiseTex, repeatSampler)
        furInst.setParameter("furTile", 2.7f)
        furInst.setParameter("furThickness", furThickness)
        furInst.setParameter("blushAmount", 0.25f)
        furInst.setParameter("time", 0f)
        furInst.setParameter("windStrength", 0.0055f)
        furInst.setParameter("windDir", 0.92f, 0.12f, 0.36f)
        furInst.setParameter("petWorldPos", 0f, -5f, 0f)
        furInst.setParameter("petDir", 0f, 0f, 0f)
        furInst.setParameter("petStrength", 0f)
        furInst.setParameter("inertiaOffset", 0f, 0f, 0f)

        val bodyMat = loadMaterial("materials/plush_body.filamat")
        val bodyInst = bodyMat.createInstance().also { bodyMatInst = it }
        bodyInst.setParameter("baseColorMap", baseColorTex, clampSampler)
        bodyInst.setParameter("furNormalMap", furNormalTex, repeatSampler)
        bodyInst.setParameter("blushAmount", 0.25f)
        bodyInst.setParameter("furTile", 14.0f)

        val eyeMat = loadMaterial("materials/wet_eye.filamat")
        val eyeInst = eyeMat.createInstance().also { eyeMatInst = it }
        eyeInst.setParameter("eyeColorMap", eyeColorTex, clampSampler)
        eyeInst.setParameter("pupilScale", 1.04f)
        eyeInst.setParameter("sparkleBoost", 0.45f)

        val tearMat = loadMaterial("materials/tear_drop.filamat")
        val tearInst = tearMat.createInstance().also { tearMatInst = it }
        tearInst.setParameter("tearOpacity", 0f)
        tearInst.setParameter("time", 0f)

        // Swap custom materials cleanly onto each named GLB mesh entity!
        val rm = engine.renderableManager
        for (entity in asset.renderableEntities) {
            val name = asset.getName(entity) ?: continue
            val ri = rm.getInstance(entity)
            if (ri == 0) continue
            when {
                name.contains("MonsterFurShells") -> {
                    rm.setMaterialInstanceAt(ri, 0, furInst)
                    rm.setCastShadows(ri, false)
                    rm.setReceiveShadows(ri, true)
                }
                name.contains("MonsterBody") -> {
                    rm.setMaterialInstanceAt(ri, 0, bodyInst)
                    rm.setCastShadows(ri, true)
                    rm.setReceiveShadows(ri, true)
                }
                name.contains("MonsterEye_") -> {
                    rm.setMaterialInstanceAt(ri, 0, eyeInst)
                    rm.setCastShadows(ri, false)
                }
                name.contains("MonsterTear_") -> {
                    rm.setMaterialInstanceAt(ri, 0, tearInst)
                    rm.setCastShadows(ri, false)
                }
            }
        }

        animController = AnimationController(asset, engine.transformManager)
    }

    private fun attachSurfaceHelper() {
        uiHelper.renderCallback = object : UiHelper.RendererCallback {
            override fun onNativeWindowChanged(surface: Surface) {
                swapChain?.let { engine.destroySwapChain(it) }
                swapChain = engine.createSwapChain(surface)
                displayHelper.attach(renderer, surfaceView.display)
            }

            override fun onDetachedFromSurface() {
                displayHelper.detach()
                swapChain?.let {
                    engine.destroySwapChain(it)
                    engine.flushAndWait()
                    swapChain = null
                }
            }

            override fun onResized(width: Int, height: Int) {
                viewportW = width.coerceAtLeast(1)
                viewportH = height.coerceAtLeast(1)
                view.viewport = Viewport(0, 0, viewportW, viewportH)
                val aspect = viewportW.toDouble() / viewportH.toDouble()
                camera.setProjection(36.0, aspect, 0.08, 30.0, Camera.Fov.VERTICAL)
            }
        }
        uiHelper.attachTo(surfaceView)
    }

    fun start() {
        if (isRunning) return
        isRunning = true
        lastFrameNanos = 0L
        choreographer.postFrameCallback(frameCallback)
        sensorManager?.getDefaultSensor(Sensor.TYPE_ACCELEROMETER)?.let { acc ->
            sensorManager.registerListener(this, acc, SensorManager.SENSOR_DELAY_GAME)
        }
    }

    fun stop() {
        isRunning = false
        choreographer.removeFrameCallback(frameCallback)
        sensorManager?.unregisterListener(this)
        emotionEngine.persistState()
    }

    fun destroy() {
        stop()
        uiHelper.detach()
        monsterAsset?.let {
            scene.removeEntities(it.entities)
            assetLoader.destroyAsset(it)
        }
        resourceLoader.destroy()
        assetLoader.destroy()
        indirectLight?.let { engine.destroyIndirectLight(it) }
        sceneEntities.forEach {
            scene.remove(it)
            engine.destroyEntity(it)
            EntityManager.get().destroy(it)
        }
        buffersToDestroy.forEach {
            when (it) {
                is VertexBuffer -> engine.destroyVertexBuffer(it)
                is IndexBuffer -> engine.destroyIndexBuffer(it)
            }
        }
        textures.forEach { engine.destroyTexture(it) }
        materials.forEach { engine.destroyMaterial(it) }
        engine.destroyCameraComponent(cameraEntity)
        EntityManager.get().destroy(cameraEntity)
        engine.destroyRenderer(renderer)
        engine.destroyView(view)
        engine.destroyScene(scene)
        engine.destroy()
    }

    // =========================================================================
    // Public Interactive Actions (from Compose HUD & Touch Gestures)
    // =========================================================================

    fun replayIntro() {
        animController?.startIntro()
        emotionEngine.triggerWindGust(0.010f)
    }

    fun triggerWave() {
        val healed = emotionEngine.onInteraction(10f, blushBoost = 0.65f)
        animController?.playReaction(if (healed) PetClip.REACT_COMFORT_HEAL else PetClip.REACT_WAVE)
        if (healed) audioHaptics.playComfortHeal() else audioHaptics.playGreetWave()
        emitParticle(0.5f, 0.36f, "heart")
    }

    fun triggerBreezeGust() {
        emotionEngine.triggerWindGust(0.022f)
        audioHaptics.playBreezeWhoosh()
        animController?.addFurImpulse(0.18f, 0.04f, 0.05f)
        repeat(4) { i ->
            emitParticle(0.18f + i * 0.20f, 0.38f + (i % 2) * 0.14f, "breeze")
        }
    }

    fun spawnBubbles() {
        val healed = emotionEngine.onInteraction(8f, blushBoost = 0.45f)
        if (healed) {
            animController?.playReaction(PetClip.REACT_COMFORT_HEAL)
            audioHaptics.playComfortHeal()
        } else {
            audioHaptics.playBubblePop()
        }
        var spawned = 0
        for (b in bubbles) {
            if (!b.active && spawned < 4) {
                b.active = true
                b.x = (Random.nextFloat() - 0.5f) * 0.72f
                b.y = 0.16f + Random.nextFloat() * 0.25f
                b.z = 0.22f + Random.nextFloat() * 0.25f
                b.vx = (Random.nextFloat() - 0.5f) * 0.10f
                b.vy = 0.18f + Random.nextFloat() * 0.12f
                b.radius = 0.055f + Random.nextFloat() * 0.035f
                b.age = 0f
                b.phase = Random.nextFloat() * 6.28f
                spawned++
            }
        }
    }

    fun feedSnackQuick() {
        val healed = emotionEngine.onInteraction(16f, blushBoost = 0.72f)
        animController?.playReaction(if (healed) PetClip.REACT_COMFORT_HEAL else PetClip.REACT_FEED_CHOMP)
        if (healed) audioHaptics.playComfortHeal() else audioHaptics.playFeedChomp()
        animController?.addFurImpulse(0f, -0.14f, 0.06f)
        emitParticle(0.5f, 0.45f, "crumb")
        emitParticle(0.52f, 0.34f, "heart")
    }

    fun startDragSnack(normX: Float, normY: Float) {
        snackActive = true
        updateDragSnack(normX, normY)
    }

    fun updateDragSnack(normX: Float, normY: Float) {
        if (!snackActive) return
        snackX = (normX - 0.5f) * 1.15f
        snackY = (1f - normY) * 1.25f - 0.10f
        snackZ = 0.36f
        animController?.setLookTarget((normX - 0.5f) * 2f, (0.5f - normY) * 2f, holdSec = 0.8f)
    }

    fun finishDragSnack() {
        if (!snackActive) return
        snackActive = false
        setEntityTransform(snackEntity, 0f, -10f, 0f, 0.001f)
        // If released near monster mouth/face -> chomp joyfully!
        val distMouth = hypot(snackX.toDouble(), (snackY - 0.56f).toDouble())
        if (distMouth < 0.36) {
            feedSnackQuick()
        }
    }

    fun previewMood(tier: MoodTier) {
        emotionEngine.previewMood(tier)
        val clip = when (tier) {
            MoodTier.ECSTATIC, MoodTier.HAPPY -> PetClip.IDLE_HAPPY
            MoodTier.CALM -> PetClip.IDLE_CALM
            MoodTier.LONELY -> PetClip.IDLE_LONELY
            MoodTier.SAD -> PetClip.IDLE_SAD
        }
        animController?.playReaction(clip, blendSec = 0.45f)
        if (tier == MoodTier.SAD) audioHaptics.playSadWhimper()
    }

    // =========================================================================
    // Direct 3D Zone Touch & Real-Time Fur Brushing
    // =========================================================================

    fun handleTouchEvent(event: MotionEvent): Boolean {
        val nx = (event.x / viewportW).coerceIn(0f, 1f)
        val ny = (event.y / viewportH).coerceIn(0f, 1f)
        val wx = (nx - 0.5f) * 1.25f
        val wy = (1f - ny) * 1.38f - 0.16f

        when (event.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                lastTouchX = nx
                lastTouchY = ny
                touchDownMs = System.currentTimeMillis()
                strokeAccum = 0f

                // First check if tapping an active floating 3D soap bubble!
                for (b in bubbles) {
                    if (b.active && hypot((wx - b.x).toDouble(), (wy - b.y).toDouble()) < b.radius * 2.2) {
                        popBubble(b, nx, ny)
                        return true
                    }
                }

                activeTouchZone = classifyZone(nx, ny)
                isDraggingPet = activeTouchZone != TouchZone.BACKGROUND
                petWorldX = wx
                petWorldY = wy
                petWorldZ = 0.22f
                animController?.setLookTarget((nx - 0.5f) * 2f, (0.5f - ny) * 2f, holdSec = 2.0f)
                return true
            }

            MotionEvent.ACTION_MOVE -> {
                val dx = nx - lastTouchX
                val dy = ny - lastTouchY
                val speed = hypot(dx.toDouble(), dy.toDouble()).toFloat()
                lastTouchX = nx
                lastTouchY = ny

                animController?.setLookTarget((nx - 0.5f) * 2f, (0.5f - ny) * 2f, holdSec = 1.6f)

                if (isDraggingPet) {
                    petWorldX = wx
                    petWorldY = wy
                    petWorldZ = 0.22f
                    val invS = if (speed > 1e-4f) 1f / speed else 0f
                    petDirX = (dx * invS).coerceIn(-1f, 1f)
                    petDirY = (-dy * invS).coerceIn(-1f, 1f)
                    petDirZ = 0.2f
                    petStrength = (petStrength + speed * 14f).coerceIn(0f, 1.35f)
                    strokeAccum += speed

                    if (strokeAccum > 0.085f) {
                        strokeAccum = 0f
                        when (activeTouchZone) {
                            TouchZone.HEAD, TouchZone.CHEEK -> {
                                val healed = emotionEngine.onInteraction(4.5f, blushBoost = 0.78f)
                                animController?.playReaction(if (healed) PetClip.REACT_COMFORT_HEAL else PetClip.REACT_PET_HAPPY, 0.28f)
                                if (healed) audioHaptics.playComfortHeal() else audioHaptics.playPetPurr()
                                emitParticle(nx, ny, "heart")
                            }
                            TouchZone.BELLY -> {
                                val healed = emotionEngine.onInteraction(5.5f, blushBoost = 0.85f)
                                animController?.playReaction(if (healed) PetClip.REACT_COMFORT_HEAL else PetClip.REACT_TICKLE_LAUGH, 0.22f)
                                if (healed) audioHaptics.playComfortHeal() else audioHaptics.playTickleGiggle()
                                emitParticle(nx, ny, "sparkle")
                            }
                            else -> Unit
                        }
                    }
                } else if (speed > 0.03f) {
                    // Swiping across empty air creates a soft playful breeze gust that ripples the monster's fur!
                    emotionEngine.triggerWindGust(0.014f)
                    animController?.addFurImpulse(dx * 2.2f, -dy * 1.4f, 0f)
                }
                return true
            }

            MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                val tapDur = System.currentTimeMillis() - touchDownMs
                if (tapDur < 260L && strokeAccum < 0.04f) {
                    onTapZone(activeTouchZone, nx, ny)
                }
                isDraggingPet = false
                return true
            }
        }
        return false
    }

    private fun classifyZone(nx: Float, ny: Float): TouchZone {
        // Portrait framing: head sits around nx in [0.22, 0.78], ny in [0.26, 0.50]
        // Belly sits around nx in [0.32, 0.68], ny in [0.50, 0.68]
        val dx = nx - 0.5f
        return when {
            ny in 0.24f..0.49f && kotlin.math.abs(dx) < 0.30f -> {
                if (ny in 0.38f..0.48f && kotlin.math.abs(dx) in 0.10f..0.24f) TouchZone.CHEEK else TouchZone.HEAD
            }
            ny in 0.49f..0.67f && kotlin.math.abs(dx) < 0.17f -> TouchZone.BELLY
            ny in 0.48f..0.66f && kotlin.math.abs(dx) in 0.17f..0.33f -> TouchZone.PAW
            else -> TouchZone.BACKGROUND
        }
    }

    private fun onTapZone(zone: TouchZone, nx: Float, ny: Float) {
        when (zone) {
            TouchZone.HEAD -> {
                val healed = emotionEngine.onInteraction(7f, blushBoost = 0.62f)
                animController?.playReaction(if (healed) PetClip.REACT_COMFORT_HEAL else PetClip.REACT_PET_HAPPY)
                if (healed) audioHaptics.playComfortHeal() else audioHaptics.playPetPurr()
                animController?.addFurImpulse(0f, -0.10f, 0f)
                emitParticle(nx, ny, "heart")
            }
            TouchZone.CHEEK -> {
                val healed = emotionEngine.onInteraction(6.5f, blushBoost = 0.95f)
                animController?.playReaction(if (healed) PetClip.REACT_COMFORT_HEAL else PetClip.REACT_POKE_SURPRISE)
                if (healed) audioHaptics.playComfortHeal() else audioHaptics.playPokeSqueak()
                animController?.addFurImpulse((nx - 0.5f) * 0.25f, 0.08f, 0f)
                emitParticle(nx, ny, "sparkle")
            }
            TouchZone.BELLY -> {
                val healed = emotionEngine.onInteraction(8f, blushBoost = 0.75f)
                animController?.playReaction(if (healed) PetClip.REACT_COMFORT_HEAL else PetClip.REACT_TICKLE_LAUGH)
                if (healed) audioHaptics.playComfortHeal() else audioHaptics.playTickleGiggle()
                emitParticle(nx, ny, "sparkle")
            }
            TouchZone.PAW -> triggerWave()
            TouchZone.BACKGROUND -> {
                // Monster looks curiously toward tap spot
                animController?.setLookTarget((nx - 0.5f) * 2f, (0.5f - ny) * 2f, holdSec = 2.0f)
            }
        }
    }

    private fun popBubble(b: BubbleEntity, nx: Float, ny: Float) {
        b.active = false
        setEntityTransform(b.entity, 0f, -10f, 0f, 0.001f)
        audioHaptics.playBubblePop()
        emotionEngine.onInteraction(6f, blushBoost = 0.55f)
        animController?.playReaction(PetClip.REACT_WAVE, 0.20f)
        emitParticle(nx, ny, "bubble_pop")
    }

    // =========================================================================
    // Per-Frame Simulation & Filament Render
    // =========================================================================

    private fun stepSimulation(dt: Float) {
        val ac = animController
        val snap = emotionEngine.update(dt, isIntroPlaying = ac?.isIntroPlaying() ?: false)

        // Occasional gentle whimper when left sad for a while
        if (snap.mood == MoodTier.SAD && System.currentTimeMillis() - lastSadWhimperMs > 12_000L) {
            lastSadWhimperMs = System.currentTimeMillis()
            audioHaptics.playSadWhimper()
        }

        // 1. Update animation blender + look-at + 2nd-order fur motion inertia spring!
        ac?.update(
            dt = dt,
            mood = snap.mood,
            onIntroPeek = { audioHaptics.playPeekCurious() },
            onIntroFootstep = { audioHaptics.playPlushFootstep() },
            onIntroGreetWave = { audioHaptics.playGreetWave() }
        )

        // 2. Smooth petting fur displacement spring decay
        if (!isDraggingPet) {
            petStrength *= exp(-4.8f * dt)
        }

        // 3. Update 36-Shell Plush Fur Shader uniforms (Travelling Breeze + Motion Inertia + Petting + Blush!)
        val inertia = ac?.furInertiaOffset ?: floatArrayOf(0f, 0f, 0f)
        // Wind gently drifts in direction over time like a cozy open window breeze!
        val windAngle = sin(totalTimeSec * 0.28f) * 0.45f
        furShellMatInst?.apply {
            setParameter("time", totalTimeSec)
            setParameter("furThickness", furThickness)
            setParameter("blushAmount", snap.blushAmount)
            setParameter("windStrength", snap.windStrength)
            setParameter("windDir", cos(windAngle), 0.14f, sin(windAngle))
            setParameter("petWorldPos", petWorldX, petWorldY, petWorldZ)
            setParameter("petDir", petDirX, petDirY, petDirZ)
            setParameter("petStrength", petStrength)
            setParameter("inertiaOffset", inertia[0], inertia[1], inertia[2])
        }

        bodyMatInst?.setParameter("blushAmount", snap.blushAmount)
        eyeMatInst?.apply {
            setParameter("pupilScale", snap.pupilScale)
            setParameter("sparkleBoost", snap.sparkleBoost)
        }
        tearMatInst?.apply {
            setParameter("tearOpacity", snap.tearOpacity)
            setParameter("time", totalTimeSec)
        }
        backdropMatInst?.apply {
            setParameter("topColor", snap.backdrop.top[0], snap.backdrop.top[1], snap.backdrop.top[2])
            setParameter("midColor", snap.backdrop.mid[0], snap.backdrop.mid[1], snap.backdrop.mid[2])
            setParameter("bottomColor", snap.backdrop.bottom[0], snap.backdrop.bottom[1], snap.backdrop.bottom[2])
        }

        // 4. Update floating iridescent soap bubbles (and make monster track nearest bubble!)
        bubbleMatInst?.setParameter("time", totalTimeSec)
        var trackedBubble: BubbleEntity? = null
        for (b in bubbles) {
            if (!b.active) continue
            b.age += dt
            b.y += b.vy * dt
            b.x += (b.vx + sin(totalTimeSec * 2.4f + b.phase) * 0.08f) * dt
            if (b.age > 6.5f || b.y > 1.55f) {
                b.active = false
                setEntityTransform(b.entity, 0f, -10f, 0f, 0.001f)
            } else {
                val pulse = b.radius * (1f + 0.06f * sin(totalTimeSec * 5f + b.phase))
                setEntityTransform(b.entity, b.x, b.y, b.z, pulse)
                if (trackedBubble == null) trackedBubble = b
            }
        }
        if (trackedBubble != null && !isDraggingPet && !snackActive) {
            ac?.setLookTarget((trackedBubble.x / 0.65f).coerceIn(-1f, 1f), ((trackedBubble.y - 0.55f) / 0.55f).coerceIn(-1f, 1f), 0.35f)
        }

        // 5. Update 3D floating snack if dragging
        if (snackActive) {
            val bob = 0.055f * (1f + 0.08f * sin(totalTimeSec * 7f))
            setEntityTransform(snackEntity, snackX, snackY, snackZ, bob)
        }

        // 6. Smooth Studio Camera with subtle handheld breathing + gyroscope 3D parallax!
        val camK = 1f - exp(-5.0f * dt)
        gyroCamX += (gyroTargetX - gyroCamX) * camK
        gyroCamY += (gyroTargetY - gyroCamY) * camK
        val breatheY = sin(totalTimeSec * 1.15f) * 0.008f
        camera.lookAt(
            (gyroCamX * 0.24).toDouble(),
            (0.54 + breatheY + gyroCamY * 0.12).toDouble(),
            2.38,
            0.0, 0.48, 0.0,
            0.0, 1.0, 0.0
        )

        // 7. Throttled Compose UI snapshot update (~15 Hz -> zero Compose recomposition jank!)
        val now = System.currentTimeMillis()
        if (now - lastUiEmitMs >= 66L) {
            lastUiEmitMs = now
            onSnapshot(snap)
        }
    }

    private fun renderFrame(frameTimeNanos: Long) {
        val sc = swapChain ?: return
        if (renderer.beginFrame(sc, frameTimeNanos)) {
            renderer.render(view)
            renderer.endFrame()
        }
    }

    // =========================================================================
    // Gyroscope / Accelerometer Parallax & Shake-to-Wobble
    // =========================================================================

    override fun onSensorChanged(event: SensorEvent) {
        if (event.sensor.type != Sensor.TYPE_ACCELEROMETER) return
        val ax = event.values[0]
        val ay = event.values[1]
        val az = event.values[2]
        // Gentle tilt parallax
        gyroTargetX = (-ax / 9.8f).coerceIn(-0.6f, 0.6f)
        gyroTargetY = ((ay - 7.5f) / 9.8f).coerceIn(-0.4f, 0.4f)

        // Detect playful phone shake -> monster wobbles & fur bounces!
        val gForce = sqrt(ax * ax + ay * ay + az * az) / 9.81f
        val now = System.currentTimeMillis()
        if (gForce > 2.15f && now - lastShakeMs > 1200L) {
            lastShakeMs = now
            animController?.playReaction(PetClip.REACT_POKE_SURPRISE, 0.18f)
            animController?.addFurImpulse(ax * 0.04f, ay * 0.03f, 0f)
            emotionEngine.triggerWindGust(0.018f)
            audioHaptics.playPokeSqueak()
        }
    }

    override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) = Unit

    // =========================================================================
    // Filament Asset & Geometry Helpers
    // =========================================================================

    private fun readAssetByteBuffer(path: String): ByteBuffer {
        val bytes = context.assets.open(path).use { it.readBytes() }
        return ByteBuffer.allocateDirect(bytes.size).apply {
            put(bytes)
            flip()
        }
    }

    private fun loadMaterial(path: String): Material {
        val buf = readAssetByteBuffer(path)
        return Material.Builder().payload(buf, buf.remaining()).build(engine).also {
            materials.add(it)
        }
    }

    private fun loadTexture(path: String, srgb: Boolean): Texture {
        val opts = BitmapFactory.Options().apply { inPremultiplied = false }
        val bmp = context.assets.open(path).use { BitmapFactory.decodeStream(it, null, opts)!! }
        val format = if (srgb) Texture.InternalFormat.SRGB8_A8 else Texture.InternalFormat.RGBA8
        val tex = Texture.Builder()
            .width(bmp.width)
            .height(bmp.height)
            .levels(0xff)
            .sampler(Texture.Sampler.SAMPLER_2D)
            .format(format)
            .usage(Texture.Usage.DEFAULT or Texture.Usage.GEN_MIPMAPPABLE)
            .build(engine)
        TextureHelper.setBitmap(engine, tex, 0, bmp)
        tex.generateMipmaps(engine)
        bmp.recycle()
        textures.add(tex)
        return tex
    }

    private fun setEntityTransform(entity: Int, x: Float, y: Float, z: Float, scale: Float) {
        val tm = engine.transformManager
        val inst = tm.getInstance(entity)
        if (inst == 0) return
        Matrix.setIdentityM(xformScratch, 0)
        Matrix.translateM(xformScratch, 0, x, y, z)
        Matrix.scaleM(xformScratch, 0, scale, scale, scale)
        tm.setTransform(inst, xformScratch)
    }

    private fun buildSphereMesh(segs: Int, rings: Int): Triple<VertexBuffer, IndexBuffer, Int> {
        val verts = ArrayList<Float>()
        val norms = ArrayList<Float>()
        val uvs = ArrayList<Float>()
        val indices = ArrayList<Short>()
        for (r in 0..rings) {
            val v = r.toFloat() / rings
            val phi = v * PI
            for (s in 0..segs) {
                val u = s.toFloat() / segs
                val theta = u * 2.0 * PI
                val nx = (sin(phi) * cos(theta)).toFloat()
                val ny = cos(phi).toFloat()
                val nz = (sin(phi) * sin(theta)).toFloat()
                verts.add(nx); verts.add(ny); verts.add(nz)
                // Unit tangent-frame quaternion rotating +Z (0,0,1) to surface normal (nx,ny,nz)
                if (nz < -0.9995f) {
                    norms.add(1f); norms.add(0f); norms.add(0f); norms.add(0f)
                } else {
                    val qx = -ny
                    val qy = nx
                    val qz = 0f
                    val qw = 1f + nz
                    val invLen = 1f / sqrt(qx * qx + qy * qy + qw * qw)
                    norms.add(qx * invLen); norms.add(qy * invLen); norms.add(qz); norms.add(qw * invLen)
                }
                uvs.add(u); uvs.add(v)
            }
        }
        val stride = segs + 1
        for (r in 0 until rings) {
            for (s in 0 until segs) {
                val a = (r * stride + s).toShort()
                val b = ((r + 1) * stride + s).toShort()
                val c = ((r + 1) * stride + s + 1).toShort()
                val d = (r * stride + s + 1).toShort()
                indices.add(a); indices.add(b); indices.add(d)
                indices.add(b); indices.add(c); indices.add(d)
            }
        }
        val vCount = (rings + 1) * (segs + 1)
        val vb = VertexBuffer.Builder()
            .vertexCount(vCount)
            .bufferCount(3)
            .attribute(VertexBuffer.VertexAttribute.POSITION, 0, VertexBuffer.AttributeType.FLOAT3, 0, 12)
            .attribute(VertexBuffer.VertexAttribute.TANGENTS, 1, VertexBuffer.AttributeType.FLOAT4, 0, 16)
            .attribute(VertexBuffer.VertexAttribute.UV0, 2, VertexBuffer.AttributeType.FLOAT2, 0, 8)
            .build(engine)
        vb.setBufferAt(engine, 0, floatBuffer(verts.toFloatArray()))
        vb.setBufferAt(engine, 1, floatBuffer(norms.toFloatArray()))
        vb.setBufferAt(engine, 2, floatBuffer(uvs.toFloatArray()))
        val ib = IndexBuffer.Builder().indexCount(indices.size).bufferType(IndexBuffer.Builder.IndexType.USHORT).build(engine)
        ib.setBuffer(engine, shortBuffer(indices.toShortArray()))
        buffersToDestroy.add(vb); buffersToDestroy.add(ib)
        return Triple(vb, ib, indices.size)
    }

    private fun floatBuffer(data: FloatArray): ByteBuffer =
        ByteBuffer.allocateDirect(data.size * 4).order(ByteOrder.nativeOrder()).apply {
            asFloatBuffer().put(data)
            rewind()
        }

    private fun shortBuffer(data: ShortArray): ByteBuffer =
        ByteBuffer.allocateDirect(data.size * 2).order(ByteOrder.nativeOrder()).apply {
            asShortBuffer().put(data)
            rewind()
        }

    private fun emitParticle(nx: Float, ny: Float, kind: String) {
        onParticle(ParticleEvent(nextParticleId++, nx, ny, kind))
    }
}
