package com.example.stopwatch

import java.util.Locale

object TimeFormat {
    fun format(ms: Long): String {
        var total = ms.coerceAtLeast(0L)
        val h = total / 3_600_000L
        total %= 3_600_000L
        val m = total / 60_000L
        total %= 60_000L
        val s = total / 1000L
        val cs = (total % 1000L) / 10L

        return if (h > 0) {
            String.format(Locale.US, "%d:%02d:%02d.%02d", h, m, s, cs)
        } else {
            String.format(Locale.US, "%02d:%02d.%02d", m, s, cs)
        }
    }
}
