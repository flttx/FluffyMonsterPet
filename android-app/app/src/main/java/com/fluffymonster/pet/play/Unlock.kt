package com.fluffymonster.pet.play

/** What each friendship level brings, beyond the scenes of the first four. */
enum class Unlock(val level: Int, val zh: String, val how: String) {
    DANCE(5, "转圈舞", "连点两下它的头顶"),
    PLANE(6, "纸飞机", "拖出来扔，它会追着接"),
    BUNTING(7, "彩旗星星", "挂在墙上和窗前"),
    PORTRAIT(8, "你们的合照", "相册里选一张，挂到墙上");

    fun openAt(level: Int) = level >= this.level
}
