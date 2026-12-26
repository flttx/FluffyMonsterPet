package com.fluffymonster.pet.play

import android.graphics.Bitmap
import java.io.File

data class AlbumPhoto(val file: File, val time: Long, val tag: String) {
    val caption get() = when {
        tag == "hug" -> "抱抱"
        tag == "nap" -> "睡着啦"
        tag == "dance" -> "转圈圈"
        tag == "plane" -> "接住飞机"
        tag.startsWith("level") -> tag.drop(5).toIntOrNull()?.let { PetMind.TITLES.getOrNull(it - 1) }?.let { "成为「$it」" } ?: "长大一点"
        else -> "随手拍"
    }
}

/** Photos live in the app's own folder; the name carries when and why. */
class Album(private val dir: File) {
    init { dir.mkdirs() }

    fun photos(): List<AlbumPhoto> = dir.listFiles().orEmpty().mapNotNull(::read).sortedByDescending { it.time }

    fun save(bitmap: Bitmap, tag: String, now: Long) {
        val part = File(dir, "$now.part")
        part.outputStream().use { bitmap.compress(Bitmap.CompressFormat.JPEG, 90, it) }
        part.renameTo(File(dir, "$now-$tag.jpg"))
        surplus(photos()).forEach { it.file.delete() }
    }

    companion object {
        const val SNAP = "snap"
        const val LIMIT = 60

        fun read(f: File): AlbumPhoto? {
            if (f.extension != "jpg") return null
            val (time, tag) = f.nameWithoutExtension.split('-', limit = 2).takeIf { it.size == 2 } ?: return null
            return AlbumPhoto(f, time.toLongOrNull() ?: return null, tag)
        }

        /** What has to go to stay within the limit: oldest snapshots first, milestones last. */
        fun surplus(photos: List<AlbumPhoto>): List<AlbumPhoto> =
            photos.sortedWith(compareBy({ it.tag != SNAP }, { it.time })).take((photos.size - LIMIT).coerceAtLeast(0))
    }
}
