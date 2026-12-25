package com.fluffymonster.pet.ui

import android.view.SurfaceView
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearOutSlowInEasing
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Air
import androidx.compose.material.icons.rounded.AutoAwesome
import androidx.compose.material.icons.rounded.BubbleChart
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Cookie
import androidx.compose.material.icons.rounded.Favorite
import androidx.compose.material.icons.rounded.Replay
import androidx.compose.material.icons.rounded.Tune
import androidx.compose.material.icons.rounded.VolumeOff
import androidx.compose.material.icons.rounded.VolumeUp
import androidx.compose.material.icons.rounded.WavingHand
import androidx.compose.material3.Icon
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.fluffymonster.pet.audio.PetAudioHaptics
import com.fluffymonster.pet.engine.EmotionEngine
import com.fluffymonster.pet.engine.EmotionSnapshot
import com.fluffymonster.pet.engine.MoodTier
import com.fluffymonster.pet.engine.ParticleEvent
import com.fluffymonster.pet.engine.PetSceneRenderer
import kotlin.math.roundToInt

@Composable
fun PetScreen() {
    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current

    val emotionEngine = remember { EmotionEngine(context) }
    val audioHaptics = remember { PetAudioHaptics(context) }
    var rendererRef by remember { mutableStateOf<PetSceneRenderer?>(null) }
    var snapshot by remember { mutableStateOf<EmotionSnapshot?>(null) }
    val particles = remember { mutableStateListOf<ParticleEvent>() }

    var showDrawer by remember { mutableStateOf(false) }
    var isMuted by remember { mutableStateOf(false) }
    var breezeOn by remember { mutableStateOf(true) }
    var furDensity by remember { mutableFloatStateOf(1.04f) }

    DisposableEffect(lifecycleOwner) {
        val obs = LifecycleEventObserver { _, event ->
            when (event) {
                Lifecycle.Event.ON_RESUME -> rendererRef?.start()
                Lifecycle.Event.ON_PAUSE -> rendererRef?.stop()
                else -> Unit
            }
        }
        lifecycleOwner.lifecycle.addObserver(obs)
        onDispose {
            lifecycleOwner.lifecycle.removeObserver(obs)
            rendererRef?.destroy()
            audioHaptics.release()
        }
    }

    BoxWithConstraints(modifier = Modifier.fillMaxSize()) {
        val widthPx = with(LocalDensity.current) { maxWidth.toPx() }
        val heightPx = with(LocalDensity.current) { maxHeight.toPx() }

        // 1. Fullscreen Native Google Filament 3D Surface
        AndroidView(
            modifier = Modifier.fillMaxSize(),
            factory = { ctx ->
                SurfaceView(ctx).apply {
                    val r = PetSceneRenderer(
                        context = ctx,
                        surfaceView = this,
                        emotionEngine = emotionEngine,
                        audioHaptics = audioHaptics,
                        onSnapshot = { snap -> post { snapshot = snap } },
                        onParticle = { ev ->
                            post {
                                if (particles.size > 14) particles.removeAt(0)
                                particles.add(ev)
                            }
                        }
                    )
                    rendererRef = r
                    setOnTouchListener { _, ev -> r.handleTouchEvent(ev) }
                    r.start()
                }
            }
        )

        // 2. Floating Reaction Particle Overlay (hearts / sparkles / breeze wisps)
        particles.forEach { ev ->
            FloatingParticle(
                event = ev,
                widthPx = widthPx,
                heightPx = heightPx,
                onFinished = { particles.remove(ev) }
            )
        }

        // 3. Minimal Translucent Top Bar (Mood Pill + Audio + Debug/Mood Drawer Button)
        val snap = snapshot
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .statusBarsPadding()
                .padding(horizontal = 16.dp, vertical = 12.dp),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
        ) {
            // Mood Glass Pill
            if (snap != null) {
                MoodGlassPill(snap)
            } else {
                Spacer(Modifier.width(1.dp))
            }

            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                GlassCircleButton(
                    icon = if (isMuted) Icons.Rounded.VolumeOff else Icons.Rounded.VolumeUp,
                    contentDesc = "音效开关",
                    onClick = {
                        isMuted = !isMuted
                        audioHaptics.muted = isMuted
                    }
                )
                GlassCircleButton(
                    icon = Icons.Rounded.Tune,
                    contentDesc = "情绪与毛发调试",
                    onClick = { showDrawer = !showDrawer }
                )
            }
        }

        // 4. Bottom Translucent Interactive Toy Dock (leaves 90%+ pure 3D plush pet!)
        Row(
            modifier = Modifier
                .align(Alignment.BottomCenter)
                .navigationBarsPadding()
                .padding(horizontal = 14.dp, vertical = 18.dp)
                .clip(RoundedCornerShape(30.dp))
                .background(Color(0x55FFFFFF))
                .border(1.dp, Color(0x88FFFFFF), RoundedCornerShape(30.dp))
                .padding(horizontal = 12.dp, vertical = 10.dp),
            horizontalArrangement = Arrangement.spacedBy(10.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            // Drag-or-tap Feed Snack button
            DockActionButton(
                icon = Icons.Rounded.Cookie,
                label = "投喂",
                tint = Color(0xFFD97B48),
                modifier = Modifier.pointerInput(Unit) {
                    detectDragGestures(
                        onDragStart = { rendererRef?.startDragSnack(0.22f, 0.85f) },
                        onDrag = { change, _ ->
                            val pos = change.position
                            // Map drag delta loosely up toward screen center
                            val nx = (0.22f + pos.x / widthPx).coerceIn(0.05f, 0.95f)
                            val ny = (0.85f + pos.y / heightPx).coerceIn(0.10f, 0.95f)
                            rendererRef?.updateDragSnack(nx, ny)
                        },
                        onDragEnd = { rendererRef?.finishDragSnack() },
                        onDragCancel = { rendererRef?.finishDragSnack() }
                    )
                },
                onClick = { rendererRef?.feedSnackQuick() }
            )
            DockActionButton(
                icon = Icons.Rounded.BubbleChart,
                label = "吹泡泡",
                tint = Color(0xFF4CA8B8),
                onClick = { rendererRef?.spawnBubbles() }
            )
            DockActionButton(
                icon = Icons.Rounded.Air,
                label = "吹微风",
                tint = Color(0xFF5FA59C),
                onClick = { rendererRef?.triggerBreezeGust() }
            )
            DockActionButton(
                icon = Icons.Rounded.WavingHand,
                label = "打招呼",
                tint = Color(0xFFE07A85),
                onClick = { rendererRef?.triggerWave() }
            )
            DockActionButton(
                icon = Icons.Rounded.Replay,
                label = "重播登场",
                tint = Color(0xFF7D748E),
                onClick = { rendererRef?.replayIntro() }
            )
        }

        // 5. Collapsible Mood & Fur Preview Drawer (instant preview of Sad/Happy/Breeze!)
        AnimatedVisibility(
            visible = showDrawer,
            modifier = Modifier
                .align(Alignment.TopEnd)
                .statusBarsPadding()
                .padding(top = 66.dp, end = 16.dp),
            enter = fadeIn() + slideInVertically { -24 },
            exit = fadeOut() + slideOutVertically { -24 }
        ) {
            Column(
                modifier = Modifier
                    .width(268.dp)
                    .clip(RoundedCornerShape(24.dp))
                    .background(Color(0xE8FFFBF5))
                    .border(1.dp, Color(0x99FFFFFF), RoundedCornerShape(24.dp))
                    .padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp)
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text("情绪与毛绒预览", fontSize = 15.sp, fontWeight = FontWeight.Bold, color = Color(0xFF3E3530))
                    Icon(
                        imageVector = Icons.Rounded.Close,
                        contentDescription = "关闭",
                        tint = Color(0xFF7B6F68),
                        modifier = Modifier
                            .size(20.dp)
                            .clickable { showDrawer = false }
                    )
                }

                // Mood Preview Chips
                Text("一键预览拟人情绪", fontSize = 12.sp, color = Color(0xFF7E716A))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(6.dp)
                ) {
                    MoodChip("雀跃", snap?.mood == MoodTier.ECSTATIC, Modifier.weight(1f)) {
                        rendererRef?.previewMood(MoodTier.ECSTATIC)
                    }
                    MoodChip("开心", snap?.mood == MoodTier.HAPPY, Modifier.weight(1f)) {
                        rendererRef?.previewMood(MoodTier.HAPPY)
                    }
                    MoodChip("好奇", snap?.mood == MoodTier.CALM, Modifier.weight(1f)) {
                        rendererRef?.previewMood(MoodTier.CALM)
                    }
                }
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(6.dp)
                ) {
                    MoodChip("孤单失落", snap?.mood == MoodTier.LONELY, Modifier.weight(1f)) {
                        rendererRef?.previewMood(MoodTier.LONELY)
                    }
                    MoodChip("伤心流泪", snap?.mood == MoodTier.SAD, Modifier.weight(1f)) {
                        rendererRef?.previewMood(MoodTier.SAD)
                    }
                }

                // Gentle Natural Breeze Switch
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text("自然微风拂毛", fontSize = 13.sp, color = Color(0xFF4A3F39))
                    Switch(
                        checked = breezeOn,
                        onCheckedChange = {
                            breezeOn = it
                            emotionEngine.baseBreezeEnabled = it
                        }
                    )
                }

                // Fur Fluffiness Slider
                Column {
                    Text("毛绒蓬松度 (${(furDensity * 100).roundToInt()}%)", fontSize = 12.sp, color = Color(0xFF7E716A))
                    Slider(
                        value = furDensity,
                        onValueChange = {
                            furDensity = it
                            rendererRef?.furThickness = it
                        },
                        valueRange = 0.85f..1.20f,
                        colors = SliderDefaults.colors(
                            thumbColor = Color(0xFF5FA8A6),
                            activeTrackColor = Color(0xFF83C7C5)
                        )
                    )
                }
            }
        }
    }
}

@Composable
private fun MoodGlassPill(snap: EmotionSnapshot) {
    val accent = when (snap.mood) {
        MoodTier.ECSTATIC -> Color(0xFFEB6B7A)
        MoodTier.HAPPY -> Color(0xFFE58C60)
        MoodTier.CALM -> Color(0xFF5BA8A6)
        MoodTier.LONELY -> Color(0xFF7B8DB5)
        MoodTier.SAD -> Color(0xFF5E73A3)
    }
    Row(
        modifier = Modifier
            .clip(RoundedCornerShape(24.dp))
            .background(Color(0x66FFFFFF))
            .border(1.dp, Color(0x99FFFFFF), RoundedCornerShape(24.dp))
            .padding(horizontal = 14.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp)
    ) {
        Box(
            modifier = Modifier
                .size(10.dp)
                .clip(CircleShape)
                .background(accent)
        )
        Column {
            Text(
                text = "${snap.mood.labelZh} · ${snap.affection.roundToInt()}%",
                fontSize = 13.sp,
                fontWeight = FontWeight.SemiBold,
                color = Color(0xFF3E342F)
            )
            Text(
                text = snap.mood.subtitleZh,
                fontSize = 10.sp,
                color = Color(0xFF6B5E57)
            )
        }
    }
}

@Composable
private fun GlassCircleButton(icon: ImageVector, contentDesc: String, onClick: () -> Unit) {
    Box(
        modifier = Modifier
            .size(42.dp)
            .clip(CircleShape)
            .background(Color(0x66FFFFFF))
            .border(1.dp, Color(0x99FFFFFF), CircleShape)
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center
    ) {
        Icon(icon, contentDescription = contentDesc, tint = Color(0xFF473D38), modifier = Modifier.size(20.dp))
    }
}

@Composable
private fun DockActionButton(
    icon: ImageVector,
    label: String,
    tint: Color,
    modifier: Modifier = Modifier,
    onClick: () -> Unit
) {
    Column(
        modifier = modifier
            .clip(RoundedCornerShape(20.dp))
            .clickable(onClick = onClick)
            .padding(horizontal = 8.dp, vertical = 4.dp),
        horizontalAlignment = Alignment.CenterHorizontally
    ) {
        Box(
            modifier = Modifier
                .size(40.dp)
                .clip(CircleShape)
                .background(Brush.verticalGradient(listOf(Color(0xDDFDFBF8), Color(0xBBF4ECE2)))),
            contentAlignment = Alignment.Center
        ) {
            Icon(icon, contentDescription = label, tint = tint, modifier = Modifier.size(21.dp))
        }
        Spacer(Modifier.height(3.dp))
        Text(label, fontSize = 10.sp, fontWeight = FontWeight.Medium, color = Color(0xFF473C36))
    }
}

@Composable
private fun MoodChip(label: String, selected: Boolean, modifier: Modifier = Modifier, onClick: () -> Unit) {
    Box(
        modifier = modifier
            .clip(RoundedCornerShape(14.dp))
            .background(if (selected) Color(0xFF6BB7B5) else Color(0xFFF0E7DC))
            .clickable(onClick = onClick)
            .padding(vertical = 7.dp),
        contentAlignment = Alignment.Center
    ) {
        Text(
            text = label,
            fontSize = 11.sp,
            fontWeight = FontWeight.Medium,
            color = if (selected) Color.White else Color(0xFF4A3F39)
        )
    }
}

@Composable
private fun FloatingParticle(
    event: ParticleEvent,
    widthPx: Float,
    heightPx: Float,
    onFinished: () -> Unit
) {
    val progress = remember(event.id) { Animatable(0f) }
    LaunchedEffect(event.id) {
        progress.animateTo(1f, animationSpec = tween(950, easing = LinearOutSlowInEasing))
        onFinished()
    }
    val p = progress.value
    val xOff = (event.normX * widthPx + if (event.kind == "breeze") p * 160f else 0f).roundToInt() - 18
    val yOff = (event.normY * heightPx - p * 140f).roundToInt() - 18
    val icon = when (event.kind) {
        "heart" -> Icons.Rounded.Favorite
        "breeze" -> Icons.Rounded.Air
        "crumb" -> Icons.Rounded.Cookie
        else -> Icons.Rounded.AutoAwesome
    }
    val color = when (event.kind) {
        "heart" -> Color(0xFFFF7A8A)
        "breeze" -> Color(0xFF8CD3CF)
        "crumb" -> Color(0xFFE69F58)
        else -> Color(0xFFFFD36E)
    }
    Icon(
        imageVector = icon,
        contentDescription = null,
        tint = color,
        modifier = Modifier
            .offset { IntOffset(xOff, yOff) }
            .size(28.dp)
            .alpha((1f - p).coerceIn(0f, 1f))
    )
}
