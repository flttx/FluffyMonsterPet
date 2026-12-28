package com.fluffymonster.pet.ui

import android.content.Context
import android.content.Intent
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.Settings
import android.view.SurfaceView
import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.scaleOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.MenuBook
import androidx.compose.material.icons.automirrored.rounded.VolumeOff
import androidx.compose.material.icons.automirrored.rounded.VolumeUp
import androidx.compose.material.icons.rounded.Lock
import androidx.compose.material.icons.rounded.PhotoCamera
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.positionChange
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.layout.positionInRoot
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.fluffymonster.pet.PetSession
import com.fluffymonster.pet.engine.StageAssets
import com.fluffymonster.pet.play.AlbumPhoto
import com.fluffymonster.pet.play.PetDirector
import com.fluffymonster.pet.play.PetMind
import com.fluffymonster.pet.play.PetStore
import com.fluffymonster.pet.play.PetUi
import com.fluffymonster.pet.play.Treat
import com.fluffymonster.pet.play.Unlock
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private val Cream = Color(0xFFFFF8EC)
private val Cocoa = Color(0xFF4A342A)
private val CocoaSoft = Color(0xFF8A7264)
private val Coral = Color(0xFFEE6E6E)
private val Lagoon = Color(0xFF3E9A9C)

private val HINTS = listOf(
    "用手指顺着毛，慢慢摸摸它",
    "把吃的拖到它嘴边",
    "按住爪爪，牵牵它的手",
    "两根手指捧住它的脸，抱一抱"
)

@Composable
fun PetScreen() {
    val context = LocalContext.current
    val store = remember { PetStore(context) }
    val assets by produceState<StageAssets?>(null) { value = withContext(Dispatchers.IO) { StageAssets(context) } }
    val density = LocalDensity.current.density
    val sparks = remember { SparkField() }
    var session by remember { mutableStateOf<PetSession?>(null) }
    var ui by remember { mutableStateOf(PetUi()) }
    var toast by remember { mutableStateOf<Pair<Int, String>?>(null) }
    var journal by remember { mutableStateOf(false) }
    var photos by remember { mutableStateOf(emptyList<AlbumPhoto>()) }
    var opened by remember { mutableStateOf<Int?>(null) }
    val flash = remember { Animatable(0f) }
    val scope = rememberCoroutineScope()
    var depth by remember { mutableStateOf(store.depth) }
    var soft by remember { mutableStateOf(store.soft) }
    var muted by remember { mutableStateOf(store.muted) }
    var hint by remember { mutableStateOf<String?>(null) }
    var headX by remember { mutableFloatStateOf(0f) }
    var headY by remember { mutableFloatStateOf(0f) }

    val lifecycle = LocalLifecycleOwner.current.lifecycle
    DisposableEffect(lifecycle, session) {
        val s = session
        val obs = LifecycleEventObserver { _, e ->
            if (e == Lifecycle.Event.ON_RESUME) s?.start()
            if (e == Lifecycle.Event.ON_PAUSE) s?.stop()
        }
        lifecycle.addObserver(obs)
        onDispose { lifecycle.removeObserver(obs) }
    }
    DisposableEffect(Unit) { onDispose { session?.destroy() } }

    LaunchedEffect(toast) {
        if (toast != null) { delay(2600); toast = null }
    }
    LaunchedEffect(session) {
        if (session == null) return@LaunchedEffect
        delay(8500)
        while (store.hintsSeen < HINTS.size) {
            hint = HINTS[store.hintsSeen]
            delay(6500)
            hint = null
            store.hintsSeen += 1
            delay(9000)
        }
    }

    Box(Modifier.fillMaxSize().background(Brush.verticalGradient(listOf(Color(0xFFB3987A), Color(0xFFE5D0B6), Color(0xFFE8D3BB))))) {
        assets?.let { a ->
            AndroidView(modifier = Modifier.fillMaxSize(), factory = { ctx ->
                SurfaceView(ctx).also { view ->
                    val s = PetSession(
                        ctx, view, a, store,
                        onUi = { ui = it },
                        onToast = { toast = (toast?.first ?: 0) + 1 to it },
                        onSpark = { k, x, y, n -> sparks.emit(k, x, y, n, density) },
                        onAlbum = { photos = it }
                    )
                    // The overlay is a full-screen layer: moving the bubble every frame would redraw it and starve the fur.
                    s.onHead = { x, y ->
                        if (kotlin.math.hypot(x - headX, y - headY) > 40f * density) { headX = x; headY = y }
                    }
                    session = s
                    if (lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)) s.start()
                }
            })
        }
        SparkLayer(sparks, if (depth) PetSession.DEEP_FRAME_NANOS else 0L, Modifier.fillMaxSize())

        val dark = ui.dark
        val ink = if (dark) Cream else Cocoa
        Row(Modifier.fillMaxWidth().padding(start = 20.dp, end = 16.dp, top = 22.dp), verticalAlignment = Alignment.CenterVertically) {
            Bond(ui, ink)
            Spacer(Modifier.weight(1f))
            DepthButton(depth, ink) {
                store.depth = !store.depth
                if (session?.applyDepth() == false) {
                    store.depth = false
                    if (!openPanelAccess(context)) toast = (toast?.first ?: 0) + 1 to "没找到这块屏的光学参数，先用 2D"
                }
                depth = store.depth
            }
            Spacer(Modifier.width(4.dp))
            RoundButton(if (muted) Icons.AutoMirrored.Rounded.VolumeOff else Icons.AutoMirrored.Rounded.VolumeUp, if (muted) "打开声音" else "静音", ink) {
                muted = !muted
                store.muted = muted
                session?.voice?.muted = muted
            }
            Spacer(Modifier.width(4.dp))
            RoundButton(Icons.Rounded.PhotoCamera, "给它拍照", ink) {
                scope.launch { flash.snapTo(0.8f); flash.animateTo(0f, tween(420)) }
                session?.photograph { toast = (toast?.first ?: 0) + 1 to "拍好啦，收进小本本的相册" }
            }
            Spacer(Modifier.width(4.dp))
            RoundButton(Icons.AutoMirrored.Rounded.MenuBook, "小本本", ink) { journal = true }
        }

        ui.wish?.let { wish ->
            WishBubble(wish.zh, Modifier.offset {
                val w = 168.dp.toPx()
                IntOffset(
                    (headX - w * 0.06f).coerceIn(12.dp.toPx(), 600.dp.toPx() - w - 12.dp.toPx()).toInt(),
                    (headY - 62.dp.toPx()).coerceAtLeast(92.dp.toPx()).toInt()
                )
            }) { session?.director?.skipWish() }
        }

        if (ui.rally > 0 || ui.combo > 1) {
            Counter(if (ui.rally > 0) ui.rally else ui.combo, if (ui.rally > 0) "连顶" else "连戳", ink, Modifier.align(Alignment.TopCenter).padding(top = 12.dp))
        }

        Column(Modifier.align(Alignment.BottomCenter).padding(bottom = 18.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Notice(toast?.second ?: hint, toast != null)
            Spacer(Modifier.height(12.dp))
            ToyShelf(session?.director, ui.level)
        }

        Journal(journal, ui, if (depth) soft else null, { soft = it; store.soft = it; session?.applyDepth() }, photos, { opened = it }, { journal = false }, onScene = {
            store.scene = it
            session?.director?.scene = it
        }, onReplay = { journal = false; session?.director?.replayIntro() })
        opened?.let { first ->
            if (photos.isEmpty()) opened = null
            else PhotoViewer(photos, first, Unlock.PORTRAIT.openAt(ui.level), { opened = null }, { session?.forget(it) }) {
                session?.frame(it)
                opened = null
                journal = false
                toast = (toast?.first ?: 0) + 1 to "挂到墙上啦"
            }
        }
        if (flash.value > 0f) Box(Modifier.fillMaxSize().background(Color.White.copy(alpha = flash.value)))
    }
}

@Composable
private fun Bond(ui: PetUi, ink: Color) {
    val progress by animateFloatAsState(ui.progress, spring(stiffness = Spring.StiffnessLow), label = "bond")
    Row(verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(52.dp), contentAlignment = Alignment.Center) {
            Canvas(Modifier.fillMaxSize()) {
                val w = 5.dp.toPx()
                val s = Size(size.width - w, size.height - w)
                drawArc(ink.copy(alpha = 0.16f), 0f, 360f, false, Offset(w / 2, w / 2), s, style = Stroke(w))
                drawArc(Coral, -90f, 360f * progress, false, Offset(w / 2, w / 2), s, style = Stroke(w, cap = StrokeCap.Round))
            }
            Text("${ui.level}", fontSize = 21.sp, fontWeight = FontWeight.Black, color = ink)
        }
        Spacer(Modifier.width(12.dp))
        Column {
            AnimatedContent(ui.mood.zh, transitionSpec = { fadeIn(tween(260)) togetherWith fadeOut(tween(160)) }, label = "mood") {
                Text(it, fontSize = 21.sp, fontWeight = FontWeight.Bold, color = ink)
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(PetMind.TITLES[ui.level - 1], fontSize = 14.sp, color = ink.copy(alpha = 0.72f))
                Spacer(Modifier.width(9.dp))
                repeat(3) {
                    Box(Modifier.padding(end = 4.dp).size(8.dp).background(if (it < ui.save.wishesToday) Coral else ink.copy(alpha = 0.18f), CircleShape))
                }
            }
        }
    }
}

@Composable
private fun RoundButton(icon: ImageVector, label: String, ink: Color, onClick: () -> Unit) {
    Box(Modifier.size(56.dp).clip(CircleShape).clickable(onClickLabel = label, onClick = onClick), contentAlignment = Alignment.Center) {
        Icon(icon, label, tint = ink, modifier = Modifier.size(27.dp))
    }
}

@Composable
private fun DepthButton(on: Boolean, ink: Color, onClick: () -> Unit) {
    Box(
        Modifier.size(56.dp).clip(CircleShape).clickable(onClickLabel = if (on) "切换为 2D" else "切换为裸眼 3D", onClick = onClick),
        contentAlignment = Alignment.Center
    ) { Text(if (on) "3D" else "2D", fontSize = 19.sp, fontWeight = FontWeight.Black, color = ink) }
}

/** Reading the panel calibration needs all-files access from Android 11 on. Returns false when access is already granted. */
private fun openPanelAccess(context: Context): Boolean {
    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R || Environment.isExternalStorageManager()) return false
    context.startActivity(Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION, Uri.parse("package:${context.packageName}")))
    return true
}

@Composable
private fun WishBubble(text: String, modifier: Modifier, onSkip: () -> Unit) {
    var shown by remember(text) { mutableStateOf(false) }
    LaunchedEffect(text) { shown = true }
    val s by animateFloatAsState(if (shown) 1f else 0.3f, spring(0.55f, Spring.StiffnessMediumLow), label = "wish")
    Box(modifier.scale(s)) {
        Canvas(Modifier.size(168.dp, 66.dp)) {
            drawCircle(Cream, 6.dp.toPx(), Offset(22.dp.toPx(), size.height - 11.dp.toPx()))
            drawCircle(Cream, 3.5.dp.toPx(), Offset(13.dp.toPx(), size.height - 2.dp.toPx()))
        }
        Box(
            Modifier.width(168.dp).height(50.dp).background(Cream, RoundedCornerShape(25.dp))
                .clip(RoundedCornerShape(25.dp)).clickable(onClickLabel = "换个心愿", onClick = onSkip),
            contentAlignment = Alignment.Center
        ) { Text(text, fontSize = 16.sp, fontWeight = FontWeight.SemiBold, color = Cocoa) }
    }
}

@Composable
private fun Counter(n: Int, label: String, ink: Color, modifier: Modifier) {
    val pop = remember { androidx.compose.animation.core.Animatable(1f) }
    LaunchedEffect(n) { pop.snapTo(1.35f); pop.animateTo(1f, spring(0.45f)) }
    Row(modifier.scale(pop.value), verticalAlignment = Alignment.Bottom) {
        Text("$n", fontSize = 54.sp, fontWeight = FontWeight.Black, color = ink)
        Text(label, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = ink.copy(alpha = 0.8f), modifier = Modifier.padding(start = 6.dp, bottom = 10.dp))
    }
}

@Composable
private fun Notice(text: String?, strong: Boolean) {
    var last by remember { mutableStateOf("") }
    if (text != null) last = text
    AnimatedVisibility(text != null, enter = fadeIn() + slideInVertically { it / 2 }, exit = fadeOut()) {
        Text(
            last, fontSize = 17.sp, fontWeight = FontWeight.SemiBold, color = if (strong) Cream else Cocoa,
            modifier = Modifier.background(if (strong) Cocoa else Cream, RoundedCornerShape(22.dp)).padding(horizontal = 20.dp, vertical = 11.dp)
        )
    }
}

/** Real things to pick up: every item is dragged, thrown or held rather than pressed. */
@Composable
private fun ToyShelf(d: PetDirector?, level: Int) {
    Row(
        Modifier.shadow(10.dp, RoundedCornerShape(34.dp), ambientColor = Cocoa, spotColor = Cocoa)
            .background(Cream, RoundedCornerShape(34.dp)).padding(horizontal = 14.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        for (treat in Treat.entries) {
            ShelfItem(treat.zh, "拖到嘴边喂${treat.zh}", { treatArt(treat) },
                onDown = { _, _ -> }, onDrag = { x, y, first, _ -> if (first) d?.takeTreat(treat, x, y) else d?.moveTreat(x, y) }, onUp = { if (it) d?.dropTreat() })
        }
        Box(Modifier.padding(horizontal = 6.dp).width(1.5.dp).height(48.dp).background(Color(0x22402A20)))
        ShelfItem("皮球", "拖出皮球抛给它", { orb(Color(0xFFF26157), Color(0xFFB92F33)) },
            onDown = { _, _ -> }, onDrag = { x, y, first, dt -> if (first) d?.takeBall(x, y) else d?.moveBall(x, y, dt) }, onUp = { if (it) d?.throwBall() })
        if (Unlock.PLANE.openAt(level)) ShelfItem("纸飞机", "拖出纸飞机扔给它", { planeArt() },
            onDown = { _, _ -> }, onDrag = { x, y, first, dt -> if (first) d?.takePlane(x, y) else d?.movePlane(x, y, dt) }, onUp = { if (it) d?.throwPlane() })
        ShelfItem("泡泡", "按住吹泡泡", { bubbleArt() },
            onDown = { _, _ -> d?.blowing = true }, onDrag = { _, _, _, _ -> }, onUp = { d?.blowing = false })
    }
}

@Composable
private fun ShelfItem(
    label: String, description: String, art: DrawScope.() -> Unit,
    onDown: (Float, Float) -> Unit, onDrag: (Float, Float, Boolean, Float) -> Unit, onUp: (Boolean) -> Unit
) {
    var origin by remember { mutableStateOf(Offset.Zero) }
    var pressed by remember { mutableStateOf(false) }
    val s by animateFloatAsState(if (pressed) 1.18f else 1f, spring(0.5f, Spring.StiffnessMedium), label = "lift")
    Column(
        Modifier.width(84.dp).onGloballyPositioned { origin = it.positionInRoot() }
            .semantics { contentDescription = description }
            .pointerInput(Unit) {
                awaitEachGesture {
                    val down = awaitFirstDown()
                    down.consume()
                    pressed = true
                    onDown(down.position.x, down.position.y)
                    var travel = Offset.Zero
                    var dragging = false
                    var last = down.uptimeMillis
                    try {
                        while (true) {
                            val change = awaitPointerEvent().changes.firstOrNull { it.id == down.id } ?: break
                            if (!change.pressed) break
                            travel += change.positionChange()
                            change.consume()
                            val pos = origin + change.position
                            val dt = ((change.uptimeMillis - last) / 1000f).coerceAtLeast(0.004f)
                            last = change.uptimeMillis
                            if (!dragging && travel.getDistance() > 8.dp.toPx()) {
                                dragging = true
                                onDrag(pos.x, pos.y, true, dt)
                            } else if (dragging) onDrag(pos.x, pos.y, false, dt)
                        }
                    } finally {
                        pressed = false
                        onUp(dragging)
                    }
                }
            }.padding(vertical = 6.dp),
        horizontalAlignment = Alignment.CenterHorizontally
    ) {
        Canvas(Modifier.size(52.dp).scale(s)) { art() }
        Text(label, fontSize = 14.sp, fontWeight = FontWeight.Medium, color = Cocoa, modifier = Modifier.padding(top = 3.dp))
    }
}

private fun DrawScope.orb(light: Color, deep: Color, r: Float = size.minDimension * 0.44f) {
    drawOval(Color(0x26402A20), Offset(center.x - r * 0.8f, center.y + r * 0.86f), Size(r * 1.6f, r * 0.3f))
    drawCircle(Brush.radialGradient(listOf(light, deep), center + Offset(-r * 0.3f, -r * 0.4f), r * 1.5f), r)
    drawCircle(Color.White.copy(alpha = 0.75f), r * 0.17f, center + Offset(-r * 0.36f, -r * 0.42f))
}

private fun DrawScope.treatArt(t: Treat) {
    when (t) {
        Treat.BERRY -> {
            orb(Color(0xFFF0586A), Color(0xFFA5152F))
            val leaf = Color(0xFF5B9A55)
            drawOval(leaf, Offset(center.x - size.width * 0.02f, size.height * 0.01f), Size(size.width * 0.26f, size.height * 0.13f))
        }
        Treat.PUMPKIN -> {
            orb(Color(0xFFFFAE55), Color(0xFFD06A14))
            val r = size.minDimension * 0.44f
            for (k in listOf(0.35f, 0.85f)) drawOval(Color(0x55A24A08), Offset(center.x - r * k, center.y - r), Size(r * 2 * k, r * 2), style = Stroke(r * 0.07f))
        }
        Treat.MINT -> {
            orb(Color(0xFFA6EBD2), Color(0xFF35A884))
            val r = size.minDimension * 0.44f
            drawArc(Color(0xCCFFFFFF), 20f, 130f, false, center - Offset(r * 0.55f, r * 0.55f), Size(r * 1.1f, r * 1.1f), style = Stroke(r * 0.2f, cap = StrokeCap.Round))
        }
    }
}

private fun DrawScope.planeArt() {
    val w = size.width; val h = size.height
    fun wing(color: Color, vararg p: Float) = drawPath(Path().apply {
        moveTo(w * p[0], h * p[1])
        for (i in 2 until p.size step 2) lineTo(w * p[i], h * p[i + 1])
        close()
    }, color)
    wing(Color(0xFF7FBEC2), 0.95f, 0.10f, 0.05f, 0.48f, 0.34f, 0.62f)
    wing(Color(0xFF3E8F93), 0.95f, 0.10f, 0.34f, 0.62f, 0.40f, 0.92f)
    wing(Color(0xFF5FAAAE), 0.95f, 0.10f, 0.44f, 0.66f, 0.74f, 0.82f)
}

private fun DrawScope.bubbleArt() {
    fun b(c: Offset, r: Float) {
        drawCircle(Brush.radialGradient(listOf(Color(0x1488D8E8), Color(0x5588D8E8), Color(0xAAE0A8E8)), c, r), r, c)
        drawCircle(Color(0xFF7CC4D6), r, c, style = Stroke(r * 0.09f))
        drawCircle(Color.White, r * 0.16f, c + Offset(-r * 0.4f, -r * 0.42f))
    }
    val u = size.minDimension
    b(Offset(u * 0.42f, u * 0.56f), u * 0.33f)
    b(Offset(u * 0.78f, u * 0.28f), u * 0.17f)
}

@Composable
private fun Journal(open: Boolean, ui: PetUi, soft: Int?, onSoft: (Int) -> Unit, photos: List<AlbumPhoto>, onPhoto: (Int) -> Unit, onClose: () -> Unit, onScene: (Int) -> Unit, onReplay: () -> Unit) {
    AnimatedVisibility(open, enter = fadeIn(tween(180)), exit = fadeOut(tween(160))) {
        Box(Modifier.fillMaxSize().background(Color(0x73301E16)).clickable(remember { MutableInteractionSource() }, null, onClick = onClose))
    }
    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.BottomCenter) {
        AnimatedVisibility(open, enter = slideInVertically(spring(0.85f, Spring.StiffnessMediumLow)) { it }, exit = slideOutVertically(tween(200)) { it }) {
            val s = ui.save
            Column(
                Modifier.fillMaxWidth().background(Cream, RoundedCornerShape(topStart = 32.dp, topEnd = 32.dp))
                    .clickable(remember { MutableInteractionSource() }, null) {}.heightIn(max = 900.dp).verticalScroll(rememberScrollState()).padding(horizontal = 28.dp, vertical = 26.dp),
                verticalArrangement = Arrangement.spacedBy(20.dp)
            ) {
                Text("小本本", fontSize = 28.sp, fontWeight = FontWeight.Black, color = Cocoa)
                Text("在一起的第 ${s.daysTogether.coerceAtLeast(1)} 天，今天满足了 ${s.wishesToday} 个心愿", fontSize = 16.sp, color = CocoaSoft)

                Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    val pet = remember(s.seed) { PetMind(s) }
                    Secret("最爱被摸", if (s.foundLove) pet.lovedSpot.zh else null, "慢慢摸不同的地方试试")
                    Secret("最怕痒", if (s.foundTickle) pet.tickleSpot.zh else null, "快速挠挠看")
                    Secret("最爱吃", if (s.foundTreat) pet.lovedTreat.zh else null, "三种点心都喂一喂")
                }
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                    Record(s.bestRally, "最多连顶"); Record(s.bestPop, "最多连戳"); Record(s.hugs, "抱抱"); Record(s.naps, "哄睡")
                }
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    val sky = PetDirector.SCENES
                    SceneChip("跟着时间", sky[2].mid, sky[3].mid, ui.scene == -1, true, 1, Modifier.weight(1f)) { onScene(-1) }
                    PetDirector.SCENES.forEachIndexed { i, look ->
                        SceneChip(look.zh, look.mid, look.top, ui.scene == i, ui.level >= look.level, look.level, Modifier.weight(1f)) { onScene(i) }
                    }
                }
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    for (u in Unlock.entries) Gift(u, u.openAt(ui.level), Modifier.weight(1f))
                }
                if (soft != null) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text("3D 远景", fontSize = 17.sp, fontWeight = FontWeight.SemiBold, color = Cocoa)
                    listOf("清晰", "柔和", "更柔").forEachIndexed { i, name ->
                        WideButton(name, if (soft == i) Coral else Color(0xFFF1E3CF), if (soft == i) Color.White else Cocoa, Modifier.weight(1f)) { onSoft(i) }
                    }
                }
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("相册", fontSize = 17.sp, fontWeight = FontWeight.SemiBold, color = Cocoa)
                    if (photos.isEmpty()) Text("点上面的相机给它拍一张，抱抱和升级时也会自动留念", fontSize = 16.sp, color = CocoaSoft)
                    else LazyRow(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                        itemsIndexed(photos, key = { _, p -> p.file.name }) { i, p ->
                            Column(Modifier.width(84.dp).clickable(onClickLabel = "打开照片") { onPhoto(i) }, horizontalAlignment = Alignment.CenterHorizontally) {
                                Picture(p, 4, Modifier.size(84.dp, 112.dp).clip(RoundedCornerShape(14.dp)))
                                Text(p.caption, fontSize = 13.sp, color = CocoaSoft, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(top = 4.dp))
                            }
                        }
                    }
                }
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    WideButton("重看初次登场", Color(0xFFF1E3CF), Cocoa, Modifier.weight(1f), onReplay)
                    WideButton("回去陪它", Lagoon, Color.White, Modifier.weight(1f), onClose)
                }
            }
        }
    }
}

@Composable
private fun Gift(u: Unlock, open: Boolean, modifier: Modifier) {
    Column(
        modifier.background(if (open) Color(0xFFF1E3CF) else Color(0x14402A20), RoundedCornerShape(20.dp)).padding(horizontal = 8.dp, vertical = 12.dp).height(72.dp),
        horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(4.dp, Alignment.CenterVertically)
    ) {
        Text(u.zh, fontSize = 15.sp, fontWeight = FontWeight.Bold, color = if (open) Cocoa else CocoaSoft, maxLines = 1)
        Text(if (open) u.how else "${u.level} 级解锁", fontSize = 13.sp, lineHeight = 16.sp, color = CocoaSoft, textAlign = TextAlign.Center)
    }
}

@Composable
private fun Picture(photo: AlbumPhoto, shrink: Int, modifier: Modifier) {
    val image by produceState<ImageBitmap?>(null, photo.file) {
        value = withContext(Dispatchers.IO) {
            BitmapFactory.decodeFile(photo.file.path, BitmapFactory.Options().apply { inSampleSize = shrink })?.asImageBitmap()
        }
    }
    Box(modifier.background(Color(0xFFE5D0B6))) {
        image?.let { Image(it, photo.caption, Modifier.fillMaxSize(), contentScale = ContentScale.Crop) }
    }
}

@Composable
private fun PhotoViewer(photos: List<AlbumPhoto>, first: Int, canHang: Boolean, onClose: () -> Unit, onDelete: (AlbumPhoto) -> Unit, onHang: (AlbumPhoto) -> Unit) {
    val pager = rememberPagerState(first) { photos.size }
    val photo = photos.getOrNull(pager.currentPage) ?: return
    var sure by remember(photo.file) { mutableStateOf(false) }
    BackHandler(onBack = onClose)
    Column(
        Modifier.fillMaxSize().background(Color(0xF230201A)).clickable(remember { MutableInteractionSource() }, null, onClick = onClose).padding(vertical = 28.dp),
        horizontalAlignment = Alignment.CenterHorizontally
    ) {
        HorizontalPager(pager, Modifier.weight(1f).fillMaxWidth()) {
            Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                photos.getOrNull(it)?.let { p -> Picture(p, 1, Modifier.fillMaxHeight().aspectRatio(0.625f).clip(RoundedCornerShape(24.dp))) }
            }
        }
        Text(photo.caption, fontSize = 22.sp, fontWeight = FontWeight.Bold, color = Cream, modifier = Modifier.padding(top = 16.dp))
        Text(remember(photo.time) { SimpleDateFormat("M月d日 HH:mm", Locale.CHINA).format(Date(photo.time)) }, fontSize = 15.sp, color = Cream.copy(alpha = 0.7f))
        Row(Modifier.fillMaxWidth().padding(start = 28.dp, end = 28.dp, top = 18.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            WideButton(if (sure) "再点一次删除" else "删除", if (sure) Coral else Color(0x33FFF8EC), Cream, Modifier.weight(1f)) { if (sure) onDelete(photo) else sure = true }
            if (canHang) WideButton("挂到墙上", Lagoon, Color.White, Modifier.weight(1f)) { onHang(photo) }
            WideButton("返回", Color(0xFFF1E3CF), Cocoa, Modifier.weight(1f), onClose)
        }
    }
}

@Composable
private fun Secret(title: String, answer: String?, clue: String) {
    Row(Modifier.fillMaxWidth().heightIn(min = 30.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(title, fontSize = 17.sp, fontWeight = FontWeight.SemiBold, color = Cocoa, modifier = Modifier.width(100.dp))
        Text(answer ?: clue, fontSize = if (answer != null) 18.sp else 16.sp, fontWeight = if (answer != null) FontWeight.Bold else FontWeight.Normal, color = if (answer != null) Coral else CocoaSoft)
    }
}

@Composable
private fun Record(n: Int, label: String) {
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        Text("$n", fontSize = 27.sp, fontWeight = FontWeight.Black, color = Cocoa)
        Text(label, fontSize = 14.sp, color = CocoaSoft)
    }
}

@Composable
private fun SceneChip(name: String, mid: FloatArray, top: FloatArray, selected: Boolean, unlocked: Boolean, level: Int, modifier: Modifier, onClick: () -> Unit) {
    fun g(v: Float) = Math.pow(v.toDouble().coerceIn(0.0, 1.0), 1 / 2.2).toFloat()
    val shape = RoundedCornerShape(20.dp)
    Column(modifier, horizontalAlignment = Alignment.CenterHorizontally) {
        Box(
            Modifier.fillMaxWidth().height(64.dp).background(if (selected) Coral else Color.Transparent, shape).padding(3.dp)
                .clip(RoundedCornerShape(17.dp))
                .background(Brush.verticalGradient(listOf(Color(g(top[0]), g(top[1]), g(top[2])), Color(g(mid[0]), g(mid[1]), g(mid[2])))))
                .clickable(enabled = unlocked, onClickLabel = name, onClick = onClick),
            contentAlignment = Alignment.Center
        ) { if (!unlocked) Icon(Icons.Rounded.Lock, "未解锁", tint = Cream, modifier = Modifier.size(22.dp)) }
        Text(if (unlocked) name else "$level 级解锁", fontSize = 14.sp, color = if (unlocked) Cocoa else CocoaSoft, modifier = Modifier.padding(top = 6.dp))
    }
}

@Composable
private fun WideButton(text: String, bg: Color, fg: Color, modifier: Modifier, onClick: () -> Unit) {
    Box(modifier.height(56.dp).clip(RoundedCornerShape(28.dp)).background(bg).clickable(onClick = onClick), contentAlignment = Alignment.Center) {
        Text(text, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = fg, textAlign = TextAlign.Center)
    }
}
