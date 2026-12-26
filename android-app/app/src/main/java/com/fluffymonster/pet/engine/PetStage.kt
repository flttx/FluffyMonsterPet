package com.fluffymonster.pet.engine

import android.content.Context
import android.graphics.Bitmap
import android.opengl.Matrix
import android.os.Handler
import android.os.Looper
import android.view.Surface
import android.view.SurfaceView
import com.fluffymonster.pet.touch.TouchHit
import com.fluffymonster.pet.touch.TouchPicker
import com.google.android.filament.Box
import com.google.android.filament.Camera
import com.google.android.filament.Engine
import com.google.android.filament.EntityManager
import com.google.android.filament.Filament
import com.google.android.filament.IndexBuffer
import com.google.android.filament.Material
import com.google.android.filament.MaterialInstance
import com.google.android.filament.MaterialInstance.FloatElement
import com.google.android.filament.RenderTarget
import com.google.android.filament.RenderableManager
import com.google.android.filament.Renderer
import com.google.android.filament.SwapChain
import com.google.android.filament.Texture
import com.google.android.filament.TextureSampler
import com.google.android.filament.VertexBuffer
import com.google.android.filament.View
import com.google.android.filament.Viewport
import com.google.android.filament.android.DisplayHelper
import com.google.android.filament.android.UiHelper
import com.google.android.filament.gltfio.AssetLoader
import com.google.android.filament.gltfio.FilamentAsset
import com.google.android.filament.gltfio.Gltfio
import com.google.android.filament.gltfio.ResourceLoader
import com.google.android.filament.gltfio.UbershaderProvider
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.pow
import kotlin.math.sin
import kotlin.math.sqrt
import kotlin.math.tan

/** Raw asset bytes, read off the main thread before the stage is created. */
class StageAssets(context: Context) {
    private val assets = context.assets
    private val materialNames = assets.list("materials")!!.toList()
    val materials: Map<String, ByteBuffer> = materialNames.associate { it.removeSuffix(".filamat") to read("materials/$it") }
    val model = read("models/fluffy_monster.glb")
    val coat = read("models/coat.bin")
    val room = RoomData(assets)
    /** Written by scripts/build_lens_lod.py: body, shell, then the room parts in order. */
    val lensLod = read("models/lens_lod.bin").apply { int }
    val furVolume = read("textures/fur_volume.bin")
    val face = FaceTracks(assets.open("models/face_tracks.json").bufferedReader().readText())

    private fun read(path: String): ByteBuffer {
        val bytes = assets.open(path).use { it.readBytes() }
        return ByteBuffer.allocateDirect(bytes.size).order(ByteOrder.nativeOrder()).apply { put(bytes); flip() }
    }
}

/** A small toy drawn in the scene; the game owns its motion. */
class Toy internal constructor(internal val entity: Int, val material: MaterialInstance?) {
    var visible = false
    var x = 0f
    var y = 0f
    var z = 0f
    var radius = 0.05f
    var squash = 0f
    var heading = 0f
    var pitch = 0f
    var bank = 0f
}

/** Everything the fur shader needs to know about recent touches. Slots 0-1 are live fingers, 2-5 fading strokes. */
class TouchField {
    val pos = FloatArray(24)
    val dir = FloatArray(24)
    private var next = 2

    fun finger(slot: Int, x: Float, y: Float, z: Float) {
        pos[slot * 4] = x; pos[slot * 4 + 1] = y; pos[slot * 4 + 2] = z
    }

    fun imprint(slot: Int) {
        slot.let { pos.copyInto(pos, next * 4, it * 4, it * 4 + 3); dir.copyInto(dir, next * 4, it * 4, it * 4 + 4) }
        pos[next * 4 + 3] = 0f
        next = if (next == 5) 2 else next + 1
    }

    fun decay(dt: Float) {
        val k = exp(-0.55f * dt)
        for (i in 2..5) dir[i * 4 + 3] *= k
    }
}

/** Owns Filament: scene, materials, camera and picking. Contains no gameplay. */
class PetStage(context: Context, private val surfaceView: SurfaceView, private val assets: StageAssets) {
    companion object {
        /** Lands on the third 60 Hz refresh: drawing takes about two, so one is left to hide slow frames. */
        private const val DEEP_PRESENT_NANOS = 41_000_000L
        init {
            Filament.init()
            Gltfio.init()
        }

        private const val FOV = 26.0
        private const val FAR = 30.0
        private const val NEAR = 0.1
        private const val SHELLS = 8
        const val REST_ZOOM = 0.69f
        /** Centre of the wall clock, just off the wall. */
        val CLOCK = floatArrayOf(-0.145f, 1.30f, -1.335f)
        const val CLOCK_RADIUS = 0.115f
        private val PORTRAIT = floatArrayOf(-0.60f, 0.93f, -1.335f)
        private const val PORTRAIT_W = 0.165f
        private const val PORTRAIT_H = 0.258f
        private const val PHOTO_WIDTH = 720
        private val FAR_BLUR = floatArrayOf(0f, 2f, 3.5f)
        private val FAR_HAZE = floatArrayOf(0f, 0.18f, 0.40f)
        const val REST_Y = 0.53f
        const val BUBBLES = 14
        private val FACE_MESHES = listOf("MonsterHappyMouth", "MonsterOohMouth", "MonsterSadMouth", "MonsterTongue", "MonsterTear_L", "MonsterTear_R")
    }

    private val engine = Engine.create()
    private val renderer = engine.createRenderer()
    private val scene = engine.createScene()
    private val view = engine.createView()
    private val cameraEntity = EntityManager.get().create()
    private val camera: Camera = engine.createCamera(cameraEntity)
    private val uiHelper = UiHelper(UiHelper.ContextErrorPolicy.DONT_CHECK)
    private val displayHelper = DisplayHelper(context)
    private var swapChain: SwapChain? = null

    private val materialProvider = UbershaderProvider(engine)
    private val loader = AssetLoader(engine, materialProvider, EntityManager.get())
    private val resources = ResourceLoader(engine, true)
    private val asset: FilamentAsset

    private val compiled = HashMap<String, Material>()
    private val shown = HashMap<String, Boolean>()
    private val materials = ArrayList<Material>()
    private val instances = ArrayList<MaterialInstance>()
    private val textures = ArrayList<Texture>()
    private val vertexBuffers = ArrayList<VertexBuffer>()
    private val indexBuffers = ArrayList<IndexBuffer>()
    private val entities = ArrayList<Int>()

    private val coat: Coat
    private val bodyBuffer: VertexBuffer
    private val furBuffer: VertexBuffer
    private val tinted = ArrayList<MaterialInstance>()
    private val eyes = ArrayList<MaterialInstance>()
    private val shells = ArrayList<Int>()
    private val shellInstances = ArrayList<MaterialInstance>()
    private var lightfield: Lightfield? = null
    private val detail = ArrayList<Detail>()
    private lateinit var weave: MaterialInstance
    private var weaveQuad = 0
    private var quality = 0
    private lateinit var room: MaterialInstance
    private lateinit var clock: MaterialInstance
    private lateinit var photo: MaterialInstance
    private var buntingEntity = 0
    private var portraitEntities = IntArray(0)
    private var portraitTexture: Texture? = null
    private var shutter: ((Bitmap) -> Unit)? = null
    private var darkroom: Darkroom? = null
    private val blobs = FloatArray(20)
    val props = LinkedHashMap<String, Prop>()
    private lateinit var tear: MaterialInstance
    private lateinit var bubbleMaterial: MaterialInstance

    val rig: PetRig
    val picker: TouchPicker
    val touch = TouchField()
    val bubbles: List<Toy>
    val ball: Toy
    val food: Toy
    val plane: Toy
    val crumbs: List<Toy>

    // Look, written by the director.
    val moodTint = floatArrayOf(1f, 1f, 1f)
    val roomTint = floatArrayOf(1f, 1f, 1f)
    /** 0 is daylight, 1 is lamps and moonlight. */
    var dusk = 0f
    var grounded = 1f
    var blush = 0.3f
    var pupil = 1f
    var sparkle = 0.2f
    var wet = 0f
    var windX = 0.92f
    var windZ = 0.34f
    var windStrength = 0.0042f
    var fluff = 1f
        set(v) {
            field = v
            coat.length = v
        }

    /** 0 crisp to 2 softest; only matters in 3D. */
    var soft = 1

    /** Non-null turns glasses-free 3D on. */
    var lens: Lens? = null
        set(v) {
            if (field == v) return
            field = v
            lightfield?.destroy()
            lightfield = v?.let { Lightfield(engine, scene, weave, weaveQuad, it) }
            for (d in detail) d.use(light = v != null)
            if (viewWidth > 1) {
                applyResolution()
                placeLens(viewWidth, viewHeight)
            }
            setQuality(quality)
        }
    // Camera rig.
    var orbit = 0f
    var zoom = REST_ZOOM
        private set
    var focusX = 0f
    var focusY = REST_Y
    var parallaxX = 0f
    var parallaxY = 0f
    private val eye = FloatArray(3)
    private val focus = FloatArray(3)
    private val forward = FloatArray(3)
    private val right = FloatArray(3)
    private val up = FloatArray(3)
    private var tanY = tan(Math.toRadians(FOV / 2)).toFloat()
    private var aspect = 0.65f

    var viewWidth = 1
        private set
    var viewHeight = 1
        private set
    var renderScale = 0.65f
        private set
    var onResize: (Int, Int) -> Unit = { _, _ -> }
    private var time = 0f
    private val scratch = FloatArray(16)
    private val rays = FloatArray(6)

    init {
        view.scene = scene
        view.camera = camera
        view.isPostProcessingEnabled = false
        view.isShadowingEnabled = false
        view.antiAliasing = View.AntiAliasing.NONE
        view.setScreenSpaceRefractionEnabled(false)

        asset = loader.createAsset(assets.model) ?: error("fluffy_monster.glb is not loadable")
        resources.loadResources(asset)
        asset.releaseSourceData()
        coat = Coat(assets.coat, engine.transformManager) { asset.getFirstEntityByName(it) }
        coat.touch = touch
        bodyBuffer = VertexBuffer.Builder().vertexCount(coat.count).bufferCount(1)
            .attribute(VertexBuffer.VertexAttribute.POSITION, 0, VertexBuffer.AttributeType.FLOAT3, 0, Coat.BODY_STRIDE)
            .attribute(VertexBuffer.VertexAttribute.COLOR, 0, VertexBuffer.AttributeType.UBYTE4, 12, Coat.BODY_STRIDE)
            .normalized(VertexBuffer.VertexAttribute.COLOR)
            .attribute(VertexBuffer.VertexAttribute.CUSTOM0, 0, VertexBuffer.AttributeType.BYTE4, 16, Coat.BODY_STRIDE)
            .normalized(VertexBuffer.VertexAttribute.CUSTOM0).build(engine)
        furBuffer = VertexBuffer.Builder().vertexCount(coat.furry).bufferCount(2)
            .attribute(VertexBuffer.VertexAttribute.POSITION, 0, VertexBuffer.AttributeType.FLOAT3, 0, Coat.FUR_STRIDE)
            .attribute(VertexBuffer.VertexAttribute.CUSTOM0, 0, VertexBuffer.AttributeType.FLOAT3, 12, Coat.FUR_STRIDE)
            .attribute(VertexBuffer.VertexAttribute.CUSTOM1, 0, VertexBuffer.AttributeType.FLOAT3, 24, Coat.FUR_STRIDE)
            .attribute(VertexBuffer.VertexAttribute.COLOR, 0, VertexBuffer.AttributeType.UBYTE4, 36, Coat.FUR_STRIDE)
            .normalized(VertexBuffer.VertexAttribute.COLOR)
            .attribute(VertexBuffer.VertexAttribute.CUSTOM2, 0, VertexBuffer.AttributeType.UBYTE4, 40, Coat.FUR_STRIDE)
            .normalized(VertexBuffer.VertexAttribute.CUSTOM2)
            .attribute(VertexBuffer.VertexAttribute.CUSTOM3, 1, VertexBuffer.AttributeType.FLOAT3, 0, 12).build(engine)
        furBuffer.setBufferAt(engine, 1, floats(coat.rest.copyOf(coat.furry * 3)))
        vertexBuffers += bodyBuffer; vertexBuffers += furBuffer
        dressPet()
        scene.addEntities(asset.entities)
        rig = PetRig(asset, engine.transformManager, assets.face)
        picker = TouchPicker(coat)

        buildRoom()
        decorate()
        buildWeave()
        val sphere = sphere(24, 16)
        bubbleMaterial = material("toy_bubble").apply { setParameter("time", 0f) }
        bubbles = List(BUBBLES) { toy(sphere, bubbleMaterial, 6) }
        ball = toy(sphere, toyFood(0.72f, 0.045f, 0.04f, 0.6f), 4)
        food = toy(sphere, toyFood(0.80f, 0.10f, 0.16f, 1f), 4)
        plane = toy(crafted(Craft.plane()), toyFood(0.92f, 0.86f, 0.74f, 0f), 4).apply { radius = 0.085f }
        val crumb = toyFood(0.85f, 0.42f, 0.18f, 0.2f)
        crumbs = List(10) { toy(sphere, crumb, 4) }
        attachSurface()
    }

    private fun dressPet() {
        val vol = assets.furVolume
        val size = vol.int
        val levels = vol.int
        val volume = Texture.Builder().width(size).height(size).depth(size).levels(levels)
            .sampler(Texture.Sampler.SAMPLER_3D).format(Texture.InternalFormat.RG8).build(engine)
        for (l in 0 until levels) {
            val s = size shr l
            val bytes = s * s * s * 2
            val slice = vol.slice().apply { limit(bytes) }
            vol.position(vol.position() + bytes)
            volume.setImage(engine, l, 0, 0, 0, s, s, s, Texture.PixelBufferDescriptor(slice, Texture.Format.RG, Texture.Type.UBYTE, 1))
        }
        textures.add(volume)
        val tiled = TextureSampler(TextureSampler.MinFilter.LINEAR_MIPMAP_NEAREST, TextureSampler.MagFilter.LINEAR, TextureSampler.WrapMode.REPEAT)

        val body = surface(bodyBuffer, coat.bodyIndices, listOf(material("pet_body"))) { 7 }
        detail += Detail(body, bodyBuffer, coat.bodyIndices.size, lod())
        val shellMaterial = compile("pet_fur_shell")
        shellInstances += List(SHELLS) { i ->
            newInstance(shellMaterial).apply {
                setParameter("shell", (i + 1f) / SHELLS)
                setParameter("furTile", 15f)
                setParameter("depthShade", 0.25f)
                setParameter("furVolume", volume, tiled)
            }
        }
        shells += surface(furBuffer, coat.shellIndices, shellInstances) { SHELLS - 1 - it }
        detail += Detail(shells, furBuffer, coat.shellIndices.size, lod())
        val lids = material("pet_lid").also { it.setCullingMode(Material.CullingMode.NONE) }
        val cavity = material("pet_mouth").also { it.setParameter("tongue", 0f) }
        val tongue = material("pet_mouth").also { it.setParameter("tongue", 1f) }
        tear = material("pet_tear").also { it.setParameter("opacity", 1f) }

        val names = asset.entities.associateWith { asset.getName(it) ?: "" }
        val rm = engine.renderableManager
        for ((entity, name) in names) {
            val ri = rm.getInstance(entity)
            if (ri == 0) continue
            rm.setCastShadows(ri, false)
            rm.setReceiveShadows(ri, false)
            rm.setCulling(ri, false)
            val mi = when {
                name.startsWith("MonsterEyelid") -> lids
                name.startsWith("MonsterEye_") -> material("pet_eye").also {
                    it.setParameter("side", if (name.endsWith("L")) 1f else -1f)
                    eyes += it
                }
                name.startsWith("MonsterTear") -> { rm.setPriority(ri, 6); tear }
                name == "MonsterTongue" -> tongue
                else -> cavity
            }
            for (p in 0 until rm.getPrimitiveCount(ri)) rm.setMaterialInstanceAt(ri, p, mi)
        }
    }

    /** The same vertices with fewer triangles, for eyes too small to show the difference. */
    private inner class Detail(val entities: List<Int>, val vertices: VertexBuffer, val fullCount: Int, light: ShortArray) {
        private val full = indexBuffers.last()
        private val lightCount = light.size
        private val lighter = indexBuffer(light)

        fun use(light: Boolean) {
            val rm = engine.renderableManager
            for (e in entities) rm.setGeometryAt(rm.getInstance(e), 0, RenderableManager.PrimitiveType.TRIANGLES, vertices,
                if (light) lighter else full, 0, if (light) lightCount else fullCount)
        }
    }

    private fun lod(): ShortArray {
        val d = assets.lensLod
        val n = d.int
        return ShortArray(n) { d.short }.also { if (n % 2 == 1) d.short }
    }

    private fun indexBuffer(idx: ShortArray): IndexBuffer {
        val ib = IndexBuffer.Builder().indexCount(idx.size).bufferType(IndexBuffer.Builder.IndexType.USHORT).build(engine)
        ib.setBuffer(engine, shorts(idx))
        indexBuffers += ib
        return ib
    }

    private fun surface(vb: VertexBuffer, idx: ShortArray, looks: List<MaterialInstance>, priority: (Int) -> Int): List<Int> {
        val ib = indexBuffer(idx)
        // Outermost fur draws first so depth testing rejects the layers it hides.
        return looks.mapIndexed { i, mi ->
            val e = EntityManager.get().create()
            RenderableManager.Builder(1).boundingBox(Box(0f, 0.5f, 0f, 3f, 3f, 3f))
                .geometry(0, RenderableManager.PrimitiveType.TRIANGLES, vb, ib)
                .material(0, mi).culling(false).castShadows(false).receiveShadows(false).priority(priority(i)).build(engine, e)
            scene.addEntity(e)
            entities += e
            e
        }
    }

    private fun buildRoom() {
        val data = assets.room
        room = material("room")
        fun light(l: RoomData.Light): Texture {
            val levels = 32 - Integer.numberOfLeadingZeros(l.size)
            return Texture.Builder().width(l.size).height(l.size).levels(levels).sampler(Texture.Sampler.SAMPLER_2D)
                .usage(Texture.Usage.DEFAULT or Texture.Usage.GEN_MIPMAPPABLE).format(Texture.InternalFormat.RGBA8).build(engine).also {
                    it.setImage(engine, 0, Texture.PixelBufferDescriptor(l.pixels, Texture.Format.RGBA, Texture.Type.UBYTE))
                    it.generateMipmaps(engine)
                    textures.add(it)
                }
        }
        val smooth = TextureSampler(TextureSampler.MinFilter.LINEAR_MIPMAP_LINEAR, TextureSampler.MagFilter.LINEAR, TextureSampler.WrapMode.CLAMP_TO_EDGE)
        room.setParameter("day", light(data.day), smooth)
        room.setParameter("night", light(data.night), smooth)
        for (part in data.parts) {
            val vb = VertexBuffer.Builder().vertexCount(part.vertexCount).bufferCount(1)
                .attribute(VertexBuffer.VertexAttribute.POSITION, 0, VertexBuffer.AttributeType.FLOAT3, 0, RoomData.STRIDE)
                .attribute(VertexBuffer.VertexAttribute.UV0, 0, VertexBuffer.AttributeType.FLOAT2, 12, RoomData.STRIDE).build(engine)
            vb.setBufferAt(engine, 0, part.vertices)
            val ib = IndexBuffer.Builder().indexCount(part.indexCount).bufferType(IndexBuffer.Builder.IndexType.USHORT).build(engine)
            ib.setBuffer(engine, part.indices)
            vertexBuffers += vb; indexBuffers += ib
            val e = EntityManager.get().create()
            // The room itself draws last: everything in front has already claimed its pixels.
            RenderableManager.Builder(1).boundingBox(Box(0f, 0f, 0f, 9f, 9f, 9f))
                .geometry(0, RenderableManager.PrimitiveType.TRIANGLES, vb, ib)
                .material(0, room).culling(false).castShadows(false).receiveShadows(false).priority(if (part.name == "room") 7 else 0)
                .build(engine, e)
            engine.transformManager.create(e)
            scene.addEntity(e)
            entities += e
            detail += Detail(listOf(e), vb, part.indexCount, lod())
            if (part.name != "room") props[part.name] = Prop(e, part.pivot)
        }
    }

    private fun toyFood(r: Float, g: Float, b: Float, gloss: Float) = material("toy_food").apply {
        setParameter("tint", r, g, b); setParameter("gloss", gloss)
    }

    private fun toy(mesh: Triple<VertexBuffer, IndexBuffer, Int>, mi: MaterialInstance, priority: Int): Toy {
        val e = EntityManager.get().create()
        RenderableManager.Builder(1).boundingBox(Box(0f, 0f, 0f, 1f, 1f, 1f))
            .geometry(0, RenderableManager.PrimitiveType.TRIANGLES, mesh.first, mesh.second, 0, mesh.third)
            .material(0, mi).castShadows(false).receiveShadows(false).priority(priority).build(engine, e)
        engine.transformManager.create(e)
        engine.renderableManager.apply { setLayerMask(getInstance(e), 0xff, 0) }
        scene.addEntity(e)
        entities += e
        return Toy(e, mi)
    }

    private fun attachSurface() {
        uiHelper.renderCallback = object : UiHelper.RendererCallback {
            override fun onNativeWindowChanged(surface: Surface) {
                swapChain?.let { engine.destroySwapChain(it) }
                swapChain = engine.createSwapChain(surface, uiHelper.swapChainFlags)
                displayHelper.attach(renderer, surfaceView.display)
            }

            override fun onDetachedFromSurface() {
                displayHelper.detach()
                swapChain?.let {
                    engine.destroySwapChain(it)
                    engine.flushAndWait()
                }
                swapChain = null
            }

            override fun onResized(width: Int, height: Int) {
                view.viewport = Viewport(0, 0, width, height)
                if (lightfield != null) placeLens(width, height)
                aspect = width.toFloat() / height
                camera.setProjection(FOV, aspect.toDouble(), NEAR, FAR, Camera.Fov.VERTICAL)
            }
        }
        surfaceView.addOnLayoutChangeListener { _, l, t, r, b, _, _, _, _ ->
            if (r - l > 0 && b - t > 0 && (viewWidth != r - l || viewHeight != b - t)) {
                viewWidth = r - l
                viewHeight = b - t
                applyResolution()
                onResize(viewWidth, viewHeight)
            }
        }
        uiHelper.attachTo(surfaceView)
    }

    private fun applyResolution() {
        // Lens weaving only works when every rendered pixel is one panel pixel.
        val k = if (lightfield != null) 1f else renderScale
        val w = (viewWidth * k).toInt() and 1.inv()
        val h = (viewHeight * k).toInt() and 1.inv()
        uiHelper.setDesiredSize(w, h)
        surfaceView.holder.setFixedSize(w, h)
    }

    /** Trades shell count for frame rate. Level 0 is best. */
    fun setQuality(level: Int) {
        val rm = engine.renderableManager
        quality = level
        val skip = if (lightfield != null) SHELLS - Lightfield.SHELLS else level
        val keep = shells.size - skip
        for ((i, e) in shells.withIndex()) {
            val on = i < keep
            rm.setLayerMask(rm.getInstance(e), 0xff, if (on) 1 else 0)
            if (!on) continue
            val h = (i + 1f) / keep
            // With few layers the lowest one sits closer to the skin, or bare spots show between tufts.
            shellInstances[i].setParameter("shell", if (lightfield != null) h.pow(1.3f) else h)
            // Each eye has far fewer pixels, so 3D gets thicker tufts with more shade between them.
            shellInstances[i].setParameter("furTile", if (lightfield != null) Lightfield.FUR_TILE else 15f)
            shellInstances[i].setParameter("depthShade", if (lightfield != null) Lightfield.FUR_SHADE else 0.25f)
        }
    }

    fun update(dt: Float) {
        time += dt
        rig.update(dt)
        touch.decay(dt)
        placeCamera()
        solveCoat()
        pushUniforms()
        placeToys()
    }

    /** Zooms while keeping the world point under the finger where it is on screen. */
    fun zoomAbout(next: Float, x: Float, y: Float) {
        val k = zoom / next
        focusX = x + (focusX - x) * k
        focusY = y + (focusY - y) * k
        zoom = next
    }

    private fun placeCamera() {
        val halfWidth = 0.445f
        val fit = maxOf(halfWidth / (tanY * aspect), 0.60f / tanY)
        val dist = fit / zoom
        val a = orbit + parallaxX * 0.10f
        // From across the room the camera looks slightly down; up close it meets the pet at eye level.
        val lift = 0.07f + 0.15f * ((1f - zoom) / (1f - REST_ZOOM)).coerceIn(0f, 1f)
        eye[0] = focusX + sin(a) * dist
        eye[1] = focusY + lift + parallaxY * 0.10f
        eye[2] = cos(a) * dist
        camera.lookAt(eye[0].toDouble(), eye[1].toDouble(), eye[2].toDouble(), focusX.toDouble(), focusY.toDouble(), 0.0, 0.0, 1.0, 0.0)
        val fx = focusX - eye[0]; val fy = focusY - eye[1]; val fz = -eye[2]
        val l = 1f / sqrt(fx * fx + fy * fy + fz * fz)
        forward[0] = fx * l; forward[1] = fy * l; forward[2] = fz * l
        val rl = 1f / sqrt(forward[2] * forward[2] + forward[0] * forward[0])
        right[0] = -forward[2] * rl; right[1] = 0f; right[2] = forward[0] * rl
        up[0] = right[1] * forward[2] - right[2] * forward[1]
        up[1] = right[2] * forward[0] - right[0] * forward[2]
        up[2] = right[0] * forward[1] - right[1] * forward[0]
        focus[0] = focusX; focus[1] = focusY
        lightfield?.aim(eye, focus, right, dist, FOV, tanY * aspect, aspect.toDouble(), NEAR, FAR)
    }

    private fun solveCoat() {
        moodTint.copyInto(coat.tint)
        eye.copyInto(coat.eye)
        rig.inertia.copyInto(coat.inertia)
        coat.mouth[0] = rig.hideSmile; coat.mouth[1] = rig.sadMouth; coat.mouth[2] = rig.openLaugh; coat.mouth[3] = rig.openOoh
        coat.blush = blush; coat.time = time
        coat.windX = windX; coat.windZ = windZ; coat.wind = windStrength
        coat.solve(rig.morphs)
        bodyBuffer.setBufferAt(engine, 0, coat.bodyVertices)
        furBuffer.setBufferAt(engine, 0, coat.furVertices)
    }

    private fun pushUniforms() {
        for (m in tinted) m.setParameter("moodTint", moodTint[0], moodTint[1], moodTint[2])
        for (m in eyes) {
            m.setParameter("wet", wet); m.setParameter("pupil", pupil); m.setParameter("sparkle", sparkle)
        }
        room.setParameter("roomTint", roomTint[0], roomTint[1], roomTint[2])
        room.setParameter("dusk", dusk)
        val far = if (lightfield != null) soft else 0
        room.setParameter("far", FAR_BLUR[far], FAR_HAZE[far])
        clock.setParameter("far", FAR_BLUR[far], FAR_HAZE[far])
        for (m in arrayOf(clock, photo)) {
            m.setParameter("roomTint", roomTint[0], roomTint[1], roomTint[2])
            m.setParameter("dusk", dusk)
        }
        room.setParameter("grounded", grounded)
        room.setParameter("blobs", FloatElement.FLOAT4, blobs, 0, 5)
        room.setParameter("footL", rig.footL[0], rig.footL[1], rig.footL[2])
        room.setParameter("footR", rig.footR[0], rig.footR[1], rig.footR[2])
        room.setParameter("pelvis", rig.pelvis[0], rig.pelvis[1], rig.pelvis[2])
        bubbleMaterial.setParameter("time", time)

        val rm = engine.renderableManager
        for (name in assets.face.lids.keys) {
            val side = if (name.endsWith("L")) 0 else 1
            show("Monster$name", rig.lidClosed[side] > 0.03f)
        }
        for (name in FACE_MESHES) {
            val s = when (name) {
                "MonsterHappyMouth", "MonsterTongue" -> rig.mouthScale
                "MonsterOohMouth" -> rig.oohScale
                "MonsterSadMouth" -> rig.sadScale
                else -> rig.tearScale
            }
            show(name, s > 0.02f)
        }
    }

    private fun show(name: String, on: Boolean) {
        if (shown.put(name, on) == on) return
        val rm = engine.renderableManager
        val ri = rm.getInstance(asset.getFirstEntityByName(name))
        if (ri != 0) rm.setLayerMask(ri, 0xff, if (on) 1 else 0)
    }

    private fun placeToys() {
        bubbles.forEach(::place)
        crumbs.forEach(::place)
        place(ball)
        place(food)
        place(plane)
        var i = 0
        (if (plane.visible) plane else ball).let { shade(i++, it.visible, it.x, it.y, it.z, it.radius) }
        shade(i++, food.visible, food.x, food.y, food.z, food.radius)
        for ((name, p) in props) {
            place(p)
            if (name != "blanket" && name != "ball") shade(i++, p.visible, p.at[0], p.at[1], p.at[2], 0.07f)
        }
    }

    /** Soft contact shadow that spreads and fades as the thing leaves the floor. */
    private fun shade(i: Int, on: Boolean, x: Float, y: Float, z: Float, r: Float) {
        val air = (y - r).coerceAtLeast(0f)
        blobs[i * 4] = x - air * 0.15f; blobs[i * 4 + 1] = z - air * 0.1f
        blobs[i * 4 + 2] = r * (1.2f + air * 2f)
        blobs[i * 4 + 3] = if (on) 0.6f * exp(-air * 4f) else 0f
    }

    private fun place(p: Prop) {
        val rm = engine.renderableManager
        rm.setLayerMask(rm.getInstance(p.entity), 0xff, if (p.visible) 1 else 0)
        if (!p.visible) return
        Matrix.setIdentityM(scratch, 0)
        Matrix.translateM(scratch, 0, p.at[0], p.at[1], p.at[2])
        if (p.roll != 0f) Matrix.rotateM(scratch, 0, p.roll, 0f, 0f, 1f)
        if (p.height != 1f) Matrix.scaleM(scratch, 0, 1f, p.height, 1f)
        engine.transformManager.setTransform(engine.transformManager.getInstance(p.entity), scratch)
    }

    /** Where a point on the resting head is right now. */
    fun onHead(x: Float, y: Float, z: Float, out: FloatArray) = coat.follow("Head", x, y, z, out)

    private fun place(t: Toy) {
        val rm = engine.renderableManager
        rm.setLayerMask(rm.getInstance(t.entity), 0xff, if (t.visible) 1 else 0)
        if (!t.visible) return
        Matrix.setIdentityM(scratch, 0)
        Matrix.translateM(scratch, 0, t.x, t.y, t.z)
        if (t.heading != 0f || t.pitch != 0f || t.bank != 0f) {
            Matrix.rotateM(scratch, 0, t.heading, 0f, 1f, 0f)
            Matrix.rotateM(scratch, 0, t.pitch, 1f, 0f, 0f)
            Matrix.rotateM(scratch, 0, t.bank, 0f, 0f, 1f)
        }
        Matrix.scaleM(scratch, 0, t.radius * (1f + t.squash * 0.5f), t.radius * (1f - t.squash), t.radius * (1f + t.squash * 0.5f))
        engine.transformManager.setTransform(engine.transformManager.getInstance(t.entity), scratch)
    }

    private fun placeLens(width: Int, height: Int) {
        val at = IntArray(2).also(surfaceView::getLocationOnScreen)
        lightfield?.resize(width, height, at[0], at[1])
    }

    private fun hang(mesh: Triple<VertexBuffer, IndexBuffer, Int>, mi: MaterialInstance): Int {
        val e = EntityManager.get().create()
        RenderableManager.Builder(1).boundingBox(Box(0f, 1f, -1.3f, 2f, 1f, 0.2f))
            .geometry(0, RenderableManager.PrimitiveType.TRIANGLES, mesh.first, mesh.second, 0, mesh.third)
            .material(0, mi).castShadows(false).receiveShadows(false).priority(0).build(engine, e)
        scene.addEntity(e)
        entities += e
        return e
    }

    private fun crafted(c: Craft): Triple<VertexBuffer, IndexBuffer, Int> {
        val stride = Craft.FLOATS * 4
        val vb = VertexBuffer.Builder().vertexCount(c.count).bufferCount(1)
            .attribute(VertexBuffer.VertexAttribute.POSITION, 0, VertexBuffer.AttributeType.FLOAT3, 0, stride)
            .attribute(VertexBuffer.VertexAttribute.UV0, 0, VertexBuffer.AttributeType.FLOAT2, 12, stride)
            .attribute(VertexBuffer.VertexAttribute.TANGENTS, 0, VertexBuffer.AttributeType.FLOAT4, 20, stride).build(engine)
        vb.setBufferAt(engine, 0, floats(c.vertices))
        vertexBuffers += vb
        return Triple(vb, indexBuffer(c.indices), c.indices.size)
    }

    private fun decorate() {
        clock = material("clock").apply { setParameter("turns", 0f, 0f, 0f) }
        hang(crafted(Craft.clock(CLOCK, CLOCK_RADIUS)), clock)
        buntingEntity = hang(crafted(Craft.bunting()), clock)
        photo = material("photo")
        val picture = Craft(PORTRAIT[0], PORTRAIT[1], PORTRAIT[2]).apply { panel(0f, 0f, 0.006f, PORTRAIT_W, PORTRAIT_H) }
        portraitEntities = intArrayOf(hang(crafted(Craft.frame(PORTRAIT, PORTRAIT_W, PORTRAIT_H)), clock), hang(crafted(picture), photo))
        bunting = false
        setPortrait(null)
    }

    private fun reveal(e: Int, on: Boolean) = engine.renderableManager.run { setLayerMask(getInstance(e), 0xff, if (on) 1 else 0) }

    var bunting = false
        set(v) { field = v; reveal(buntingEntity, v) }

    /** The framed picture over the bed; null takes it down. */
    fun setPortrait(picture: Bitmap?) {
        portraitEntities.forEach { reveal(it, picture != null) }
        if (picture == null) return
        val w = 256; val h = 400
        val small = Bitmap.createScaledBitmap(picture, w, h, true)
        val pixels = ByteBuffer.allocateDirect(w * h * 4).order(ByteOrder.nativeOrder())
        small.copyPixelsToBuffer(pixels)
        pixels.flip()
        val next = Texture.Builder().width(w).height(h).levels(6).sampler(Texture.Sampler.SAMPLER_2D)
            .usage(Texture.Usage.DEFAULT or Texture.Usage.GEN_MIPMAPPABLE).format(Texture.InternalFormat.RGBA8).build(engine)
        next.setImage(engine, 0, Texture.PixelBufferDescriptor(pixels, Texture.Format.RGBA, Texture.Type.UBYTE))
        next.generateMipmaps(engine)
        photo.setParameter("photo", next, TextureSampler(TextureSampler.MinFilter.LINEAR_MIPMAP_LINEAR, TextureSampler.MagFilter.LINEAR, TextureSampler.WrapMode.CLAMP_TO_EDGE))
        portraitTexture?.let { textures.remove(it); engine.destroyTexture(it) }
        portraitTexture = next
        textures += next
    }

    /** One plain picture of the room without buttons or lens weaving, handed over on the main thread. */
    fun photograph(done: (Bitmap) -> Unit) { shutter = done }

    private inner class Darkroom(val width: Int, val height: Int) {
        private val color = Texture.Builder().width(width).height(height).levels(1).sampler(Texture.Sampler.SAMPLER_2D)
            .format(Texture.InternalFormat.RGBA8).usage(Texture.Usage.COLOR_ATTACHMENT or Texture.Usage.SAMPLEABLE).build(engine)
        private val depth = Texture.Builder().width(width).height(height).levels(1).sampler(Texture.Sampler.SAMPLER_2D)
            .format(Texture.InternalFormat.DEPTH24).usage(Texture.Usage.DEPTH_ATTACHMENT).build(engine)
        private val target = RenderTarget.Builder().texture(RenderTarget.AttachmentPoint.COLOR, color)
            .texture(RenderTarget.AttachmentPoint.DEPTH, depth).build(engine)
        private val shot = engine.createView().also {
            it.scene = scene; it.camera = camera; it.renderTarget = target
            it.viewport = Viewport(0, 0, width, height)
            it.isPostProcessingEnabled = false
            it.isShadowingEnabled = false
            it.antiAliasing = View.AntiAliasing.NONE
            it.setScreenSpaceRefractionEnabled(false)
        }

        fun develop(done: (Bitmap) -> Unit) {
            renderer.render(shot)
            val pixels = ByteBuffer.allocateDirect(width * height * 4).order(ByteOrder.nativeOrder())
            renderer.readPixels(target, 0, 0, width, height, Texture.PixelBufferDescriptor(
                pixels, Texture.Format.RGBA, Texture.Type.UBYTE, 1, 0, 0, 0, Handler(Looper.getMainLooper())
            ) {
                pixels.rewind()
                done(Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888).apply { copyPixelsFromBuffer(pixels); setHasAlpha(false) })
            })
        }

        fun destroy() {
            engine.destroyView(shot)
            engine.destroyRenderTarget(target)
            engine.destroyTexture(color)
            engine.destroyTexture(depth)
        }
    }

    fun setClock(secondOfDay: Int) {
        clock.setParameter("turns", secondOfDay % 43200 / 43200f, secondOfDay % 3600 / 3600f, secondOfDay % 60 / 60f)
    }

    private fun buildWeave() {
        weave = material("lens_weave")
        val vb = VertexBuffer.Builder().vertexCount(3).bufferCount(1)
            .attribute(VertexBuffer.VertexAttribute.POSITION, 0, VertexBuffer.AttributeType.FLOAT3, 0, 20)
            .attribute(VertexBuffer.VertexAttribute.UV0, 0, VertexBuffer.AttributeType.FLOAT2, 12, 20).build(engine)
        vb.setBufferAt(engine, 0, floats(floatArrayOf(-1f, -1f, 1f, 0f, 0f, 3f, -1f, 1f, 2f, 0f, -1f, 3f, 1f, 0f, 2f)))
        val ib = IndexBuffer.Builder().indexCount(3).bufferType(IndexBuffer.Builder.IndexType.USHORT).build(engine)
        ib.setBuffer(engine, shorts(shortArrayOf(0, 1, 2)))
        vertexBuffers += vb; indexBuffers += ib
        weaveQuad = EntityManager.get().create()
        RenderableManager.Builder(1).boundingBox(Box(0f, 0f, 0f, 9f, 9f, 9f))
            .geometry(0, RenderableManager.PrimitiveType.TRIANGLES, vb, ib)
            .material(0, weave).culling(false).castShadows(false).receiveShadows(false).build(engine, weaveQuad)
        entities += weaveQuad
    }

    fun render(frameTimeNanos: Long): Boolean {
        val sc = swapChain ?: return false
        if (!uiHelper.isReadyToRender) return false
        // A quick 3D frame waits for its slot; shown early, it would leave a gap before the next one.
        // beginFrame consumes this, so set later it would apply to the following frame.
        if (lightfield != null) renderer.setPresentationTime(frameTimeNanos + DEEP_PRESENT_NANOS)
        if (!renderer.beginFrame(sc, frameTimeNanos)) return false
        shutter?.let {
            shutter = null
            val room = darkroom ?: Darkroom(PHOTO_WIDTH, (PHOTO_WIDTH / aspect).toInt() and 1.inv()).also { d -> darkroom = d }
            room.develop(it)
        }
        lightfield?.render(renderer) ?: renderer.render(view)
        renderer.endFrame()
        return true
    }

    private fun ray(px: Float, py: Float) {
        val nx = (px / viewWidth * 2f - 1f) * tanY * aspect
        val ny = (1f - py / viewHeight * 2f) * tanY
        for (i in 0..2) {
            rays[i] = eye[i]
            rays[3 + i] = forward[i] + right[i] * nx + up[i] * ny
        }
    }

    /** A fingertip is wide: when its centre just misses the silhouette, its edge still counts. */
    fun pick(px: Float, py: Float): TouchHit? {
        val r = minOf(viewWidth, viewHeight) * 0.038f
        return pickPoint(px, py) ?: pickPoint(px + r, py) ?: pickPoint(px - r, py) ?: pickPoint(px, py + r) ?: pickPoint(px, py - r)
    }

    private fun pickPoint(px: Float, py: Float): TouchHit? {
        ray(px, py)
        return picker.pick(rays.copyOfRange(0, 3), rays.copyOfRange(3, 6))
    }

    /** World point under a pixel on the plane facing the user at depth [z]. */
    fun unproject(px: Float, py: Float, z: Float, out: FloatArray) {
        ray(px, py)
        val t = (z - rays[2]) / rays[5]
        for (i in 0..2) out[i] = rays[i] + rays[3 + i] * t
    }

    /** Returns pixel x, y for a world point. */
    fun project(x: Float, y: Float, z: Float, out: FloatArray) {
        val dx = x - eye[0]; val dy = y - eye[1]; val dz = z - eye[2]
        val d = dx * forward[0] + dy * forward[1] + dz * forward[2]
        val sx = (dx * right[0] + dy * right[1] + dz * right[2]) / (d * tanY * aspect)
        val sy = (dx * up[0] + dy * up[1] + dz * up[2]) / (d * tanY)
        out[0] = (sx * 0.5f + 0.5f) * viewWidth
        out[1] = (0.5f - sy * 0.5f) * viewHeight
    }

    fun destroy() {
        uiHelper.detach()
        lightfield?.destroy()
        darkroom?.destroy()
        coat.release()
        scene.removeEntities(asset.entities)
        loader.destroyAsset(asset)
        entities.forEach {
            scene.remove(it)
            engine.destroyEntity(it)
            EntityManager.get().destroy(it)
        }
        instances.forEach(engine::destroyMaterialInstance)
        materials.forEach(engine::destroyMaterial)
        textures.forEach(engine::destroyTexture)
        vertexBuffers.forEach(engine::destroyVertexBuffer)
        indexBuffers.forEach(engine::destroyIndexBuffer)
        resources.destroy()
        materialProvider.destroyMaterials()
        materialProvider.destroy()
        loader.destroy()
        engine.destroyCameraComponent(cameraEntity)
        EntityManager.get().destroy(cameraEntity)
        engine.destroyRenderer(renderer)
        engine.destroyView(view)
        engine.destroyScene(scene)
        engine.destroy()
    }

    private fun compile(name: String): Material = compiled.getOrPut(name) {
        val buf = assets.materials.getValue(name)
        Material.Builder().payload(buf, buf.remaining()).build(engine).also {
            materials += it
            // Otherwise the first yawn or tear freezes the picture for half a second while its shader builds.
            it.compile(Material.CompilerPriorityQueue.HIGH, Material.UserVariantFilterBit.SKINNING, null, null)
        }
    }

    private fun newInstance(m: Material): MaterialInstance = m.createInstance().also {
        instances += it
        if (m.hasParameter("moodTint")) tinted += it
    }

    private fun material(name: String) = newInstance(compile(name))

    private fun sphere(segments: Int, rings: Int): Triple<VertexBuffer, IndexBuffer, Int> {
        val count = (rings + 1) * (segments + 1)
        val pos = FloatArray(count * 3)
        val tan = FloatArray(count * 4)
        var i = 0
        for (r in 0..rings) for (s in 0..segments) {
            val phi = r * PI / rings
            val th = s * 2 * PI / segments
            val nx = (sin(phi) * cos(th)).toFloat(); val ny = cos(phi).toFloat(); val nz = (sin(phi) * sin(th)).toFloat()
            pos[i * 3] = nx; pos[i * 3 + 1] = ny; pos[i * 3 + 2] = nz
            // Quaternion taking +Z to the normal.
            val w = (1f + nz).coerceAtLeast(1e-4f)
            val l = 1f / sqrt(nx * nx + ny * ny + w * w)
            tan[i * 4] = -ny * l; tan[i * 4 + 1] = nx * l; tan[i * 4 + 3] = w * l
            i++
        }
        val idx = ShortArray(segments * rings * 6)
        i = 0
        for (r in 0 until rings) for (s in 0 until segments) {
            val a = r * (segments + 1) + s
            val b = a + segments + 1
            for (v in intArrayOf(a, a + 1, b, b, a + 1, b + 1)) idx[i++] = v.toShort()
        }
        val vb = VertexBuffer.Builder().vertexCount(count).bufferCount(2)
            .attribute(VertexBuffer.VertexAttribute.POSITION, 0, VertexBuffer.AttributeType.FLOAT3, 0, 12)
            .attribute(VertexBuffer.VertexAttribute.TANGENTS, 1, VertexBuffer.AttributeType.FLOAT4, 0, 16)
            .build(engine)
        vb.setBufferAt(engine, 0, floats(pos))
        vb.setBufferAt(engine, 1, floats(tan))
        val ib = IndexBuffer.Builder().indexCount(idx.size).bufferType(IndexBuffer.Builder.IndexType.USHORT).build(engine)
        ib.setBuffer(engine, shorts(idx))
        vertexBuffers += vb; indexBuffers += ib
        return Triple(vb, ib, idx.size)
    }

    private fun floats(d: FloatArray): ByteBuffer = ByteBuffer.allocateDirect(d.size * 4).order(ByteOrder.nativeOrder()).apply {
        asFloatBuffer().put(d)
    }

    private fun shorts(d: ShortArray): ByteBuffer = ByteBuffer.allocateDirect(d.size * 2).order(ByteOrder.nativeOrder()).apply {
        asShortBuffer().put(d)
    }
}
