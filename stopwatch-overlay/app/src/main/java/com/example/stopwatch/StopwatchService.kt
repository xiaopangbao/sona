package com.example.stopwatch

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.graphics.PixelFormat
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.SystemClock
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.TextView
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat

class StopwatchService : Service() {

    companion object {
        const val CHANNEL_ID = "stopwatch_channel"
        const val NOTIF_ID = 1
        private const val UPDATE_INTERVAL = 50L

        const val ACTION_START = "com.example.stopwatch.START"
        const val ACTION_PAUSE = "com.example.stopwatch.PAUSE"
        const val ACTION_RESET = "com.example.stopwatch.RESET"
        const val ACTION_STOP = "com.example.stopwatch.STOP"

        private const val DRAG_THRESHOLD = 10
        private const val DOUBLE_TAP_TIMEOUT = 300L
        private const val LONG_PRESS_TIMEOUT = 500L
    }

    private lateinit var wm: WindowManager
    private lateinit var overlay: TextView
    private var overlayParams: WindowManager.LayoutParams? = null

    private val handler = Handler(Looper.getMainLooper())
    private var running = false
    private var accumMs = 0L
    private var startElapsed = 0L

    private var lastTapTime = 0L
    private var downX = 0f
    private var downY = 0f
    private var moved = false
    private var longPressed = false

    private val longPressRunnable = Runnable {
        longPressed = true
        close()
    }

    private val ticker = object : Runnable {
        override fun run() {
            updateDisplay()
            handler.postDelayed(this, UPDATE_INTERVAL)
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        wm = getSystemService(Context.WINDOW_SERVICE) as WindowManager
        createChannel()
        running = Prefs.isRunning(this)
        accumMs = Prefs.getAccumMs(this)
        startElapsed = Prefs.getStartElapsed(this)
        startTicker()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val action = intent?.action
        when (action) {
            ACTION_START -> toggle()
            ACTION_PAUSE -> toggle()
            ACTION_RESET -> reset()
            ACTION_STOP -> {
                stopSelf()
                return START_NOT_STICKY
            }
            else -> { /* foreground start from activity */ }
        }
        startForeground(NOTIF_ID, buildNotification())
        showOverlay()
        return START_STICKY
    }

    private fun startTicker() {
        handler.removeCallbacks(ticker)
        handler.post(ticker)
    }

    private fun currentElapsed(): Long {
        return if (running) {
            accumMs + (SystemClock.elapsedRealtime() - startElapsed)
        } else {
            accumMs
        }
    }

    private fun toggle() {
        if (running) {
            accumMs = currentElapsed()
            running = false
            Prefs.setRunning(this, false)
            Prefs.setAccumMs(this, accumMs)
        } else {
            running = true
            startElapsed = SystemClock.elapsedRealtime()
            Prefs.setRunning(this, true)
            Prefs.setStartElapsed(this, startElapsed)
        }
        updateDisplay()
        notifyChange()
    }

    private fun reset() {
        running = false
        accumMs = 0L
        Prefs.setRunning(this, false)
        Prefs.setAccumMs(this, 0L)
        updateDisplay()
        notifyChange()
    }

    private fun updateDisplay() {
        if (::overlay.isInitialized) {
            overlay.text = TimeFormat.format(currentElapsed())
            overlay.setTextColor(
                if (running) {
                    getColorRes(R.color.running_color)
                } else {
                    getColorRes(R.color.paused_color)
                }
            )
        }
    }

    private fun notifyChange() {
        val nm = NotificationManagerCompat.from(this)
        if (notificationPermitted()) {
            nm.notify(NOTIF_ID, buildNotification())
        }
    }

    private fun buildNotification(): Notification {
        val openIntent = Intent(this, MainActivity::class.java)
        val contentPi = PendingIntent.getActivity(
            this, 0, openIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )

        val toggleAction = if (running) ACTION_PAUSE else ACTION_START
        val toggleLabel = if (running) getString(R.string.notif_pause) else getString(R.string.notif_start)
        val togglePi = PendingIntent.getService(
            this, 1,
            Intent(this, StopwatchService::class.java).setAction(toggleAction),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val resetPi = PendingIntent.getService(
            this, 2,
            Intent(this, StopwatchService::class.java).setAction(ACTION_RESET),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val stopPi = PendingIntent.getService(
            this, 3,
            Intent(this, StopwatchService::class.java).setAction(ACTION_STOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )

        val builder = NotificationCompat.Builder(this, CHANNEL_ID)
            .setContentTitle(getString(R.string.notif_title))
            .setContentText(TimeFormat.format(currentElapsed()))
            .setSmallIcon(android.R.drawable.ic_media_play)
            .setOngoing(true)
            .setContentIntent(contentPi)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .addAction(0, toggleLabel, togglePi)
            .addAction(0, getString(R.string.notif_reset), resetPi)
            .addAction(0, getString(R.string.notif_stop), stopPi)

        return builder.build()
    }

    private fun showOverlay() {
        if (overlayParams != null) return

        overlay = TextView(this)
        overlay.background = getDrawableCompat(R.drawable.overlay_bg)
        overlay.gravity = Gravity.CENTER
        overlay.textSize = 32f
        overlay.setPadding(12, 12, 12, 12)
        overlay.typeface = android.graphics.Typeface.MONOSPACE
        overlay.text = TimeFormat.format(currentElapsed())
        overlay.setTextColor(
            if (running) getColorRes(R.color.running_color) else getColorRes(R.color.paused_color)
        )

        val type = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
        } else {
            @Suppress("DEPRECATION")
            WindowManager.LayoutParams.TYPE_PHONE
        }

        val params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            type,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                    WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL,
            PixelFormat.TRANSLUCENT
        )
        params.gravity = Gravity.TOP or Gravity.START

        if (Prefs.isPosSet(this)) {
            params.x = Prefs.getFloatX(this)
            params.y = Prefs.getFloatY(this)
        } else {
            val dm = resources.displayMetrics
            params.x = (dm.widthPixels / 2 - 100).coerceAtLeast(0)
            params.y = (dm.heightPixels / 6).coerceAtLeast(0)
        }

        overlay.setOnTouchListener { _, event -> handleTouch(event, params) }

        overlayParams = params
        wm.addView(overlay, params)
    }

    private fun removeOverlay() {
        if (overlayParams != null && ::overlay.isInitialized) {
            try {
                wm.removeView(overlay)
            } catch (_: Exception) {
            }
        }
        overlayParams = null
    }

    private fun handleTouch(event: MotionEvent, params: WindowManager.LayoutParams): Boolean {
        when (event.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                downX = event.rawX
                downY = event.rawY
                moved = false
                longPressed = false
                handler.postDelayed(longPressRunnable, LONG_PRESS_TIMEOUT)
                return true
            }
            MotionEvent.ACTION_MOVE -> {
                val dx = event.rawX - downX
                val dy = event.rawY - downY
                if (!moved && (Math.abs(dx) > DRAG_THRESHOLD || Math.abs(dy) > DRAG_THRESHOLD)) {
                    moved = true
                    handler.removeCallbacks(longPressRunnable)
                }
                if (moved && !longPressed) {
                    params.x = (params.x + dx.toInt()).coerceAtLeast(0)
                    params.y = (params.y + dy.toInt()).coerceAtLeast(0)
                    wm.updateViewLayout(overlay, params)
                    downX = event.rawX
                    downY = event.rawY
                }
                return true
            }
            MotionEvent.ACTION_UP -> {
                if (longPressed) {
                    return true
                }
                if (!moved) {
                    handler.removeCallbacks(longPressRunnable)
                    val now = System.currentTimeMillis()
                    if (now - lastTapTime < DOUBLE_TAP_TIMEOUT) {
                        reset()
                        lastTapTime = 0L
                    } else {
                        lastTapTime = now
                        toggle()
                    }
                } else {
                    Prefs.setFloatPos(this, params.x, params.y)
                }
                return true
            }
            else -> return false
        }
    }

    private fun close() {
        stopSelf()
    }

    override fun onDestroy() {
        handler.removeCallbacks(ticker)
        removeOverlay()
        super.onDestroy()
    }

    private fun createChannel() {
        val channel = NotificationChannel(
            CHANNEL_ID,
            getString(R.string.channel_name),
            NotificationManager.IMPORTANCE_LOW
        )
        channel.description = getString(R.string.channel_desc)
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(channel)
    }

    private fun notificationPermitted(): Boolean {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            notificationPermissionGranted()
        } else {
            true
        }
    }

    private fun notificationPermissionGranted(): Boolean {
        return try {
            val appOps = getSystemService("appops")
            appOps != null
        } catch (_: Exception) {
            true
        }
    }

    private fun getColorRes(color: Int): Int {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            getColor(color)
        } else {
            @Suppress("DEPRECATION")
            resources.getColor(color)
        }
    }

    private fun getDrawableCompat(res: Int): android.graphics.drawable.Drawable? {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
            getDrawable(res)
        } else {
            @Suppress("DEPRECATION")
            resources.getDrawable(res)
        }
    }
}
