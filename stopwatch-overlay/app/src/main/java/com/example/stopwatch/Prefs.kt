package com.example.stopwatch

import android.content.Context
import android.content.SharedPreferences

object Prefs {
    private const val FILE = "stopwatch_prefs"
    private const val KEY_RUNNING = "running"
    private const val KEY_ACCUM_MS = "accum_ms"
    private const val KEY_START_ELAPSED = "start_elapsed_ms"
    private const val KEY_X = "float_x"
    private const val KEY_Y = "float_y"
    private const val KEY_POS_SET = "pos_set"

    private fun sp(ctx: Context): SharedPreferences =
        ctx.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    fun isRunning(ctx: Context): Boolean = sp(ctx).getBoolean(KEY_RUNNING, false)
    fun setRunning(ctx: Context, running: Boolean) {
        sp(ctx).edit().putBoolean(KEY_RUNNING, running).apply()
    }

    fun getAccumMs(ctx: Context): Long = sp(ctx).getLong(KEY_ACCUM_MS, 0L)
    fun setAccumMs(ctx: Context, ms: Long) {
        sp(ctx).edit().putLong(KEY_ACCUM_MS, ms).apply()
    }

    fun getStartElapsed(ctx: Context): Long = sp(ctx).getLong(KEY_START_ELAPSED, 0L)
    fun setStartElapsed(ctx: Context, ms: Long) {
        sp(ctx).edit().putLong(KEY_START_ELAPSED, ms).apply()
    }

    fun getFloatX(ctx: Context): Int = sp(ctx).getInt(KEY_X, -1)
    fun getFloatY(ctx: Context): Int = sp(ctx).getInt(KEY_Y, -1)
    fun isPosSet(ctx: Context): Boolean = sp(ctx).getBoolean(KEY_POS_SET, false)
    fun setFloatPos(ctx: Context, x: Int, y: Int) {
        sp(ctx).edit()
            .putInt(KEY_X, x)
            .putInt(KEY_Y, y)
            .putBoolean(KEY_POS_SET, true)
            .apply()
    }

    fun clear(ctx: Context) {
        sp(ctx).edit().clear().apply()
    }
}
