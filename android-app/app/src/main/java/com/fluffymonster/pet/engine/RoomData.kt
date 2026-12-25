package com.fluffymonster.pet.engine

import android.content.res.AssetManager
import android.graphics.BitmapFactory
import com.google.android.filament.MaterialInstance
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** Geometry and baked light written by scripts/build_room.py. */
class RoomData(assets: AssetManager) {
    class Part(val name: String, val pivot: FloatArray, val vertices: ByteBuffer, val vertexCount: Int, val indices: ByteBuffer, val indexCount: Int)
    class Light(val size: Int, val pixels: ByteBuffer)

    val parts: List<Part>
    val day = light(assets, "room/room_day.jpg")
    val night = light(assets, "room/room_night.jpg")

    init {
        val bytes = assets.open("room/room.bin").use { it.readBytes() }
        val d = ByteBuffer.allocateDirect(bytes.size).order(ByteOrder.nativeOrder()).apply { put(bytes); flip() }
        fun take(n: Int): ByteBuffer = d.slice().order(ByteOrder.nativeOrder()).apply { limit(n) }.also { d.position(d.position() + n) }
        parts = List(d.int) {
            val name = ByteArray(16).also(d::get).decodeToString().trimEnd('\u0000')
            val pivot = FloatArray(3) { d.float }
            val vertexCount = d.int
            val indexCount = d.int
            val vertices = take(vertexCount * STRIDE)
            val indices = take(indexCount * 2)
            if (indexCount % 2 == 1) d.position(d.position() + 2)
            Part(name, pivot, vertices, vertexCount, indices, indexCount)
        }
    }

    private fun light(assets: AssetManager, path: String): Light {
        val bitmap = assets.open(path).use(BitmapFactory::decodeStream)
        val pixels = ByteBuffer.allocateDirect(bitmap.byteCount).order(ByteOrder.nativeOrder())
        bitmap.copyPixelsToBuffer(pixels)
        pixels.flip()
        return Light(bitmap.width, pixels).also { bitmap.recycle() }
    }

    companion object {
        const val STRIDE = 20
    }
}

/** A piece of the room that can leave its place. */
class Prop internal constructor(internal val entity: Int, val home: FloatArray) {
    val at = home.copyOf()
    var visible = true
    var height = 1f
    var roll = 0f
}
