package com.example.stopwatch

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.widget.Button
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat

class MainActivity : AppCompatActivity() {

    private lateinit var btnStart: Button
    private lateinit var btnGrantOverlay: Button
    private lateinit var btnGrantNotif: Button
    private lateinit var tvState: TextView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        btnStart = findViewById(R.id.btnStart)
        btnGrantOverlay = findViewById(R.id.btnGrantOverlay)
        btnGrantNotif = findViewById(R.id.btnGrantNotif)
        tvState = findViewById(R.id.tvState)

        btnStart.setOnClickListener { startServiceAndOverlay() }

        btnGrantOverlay.setOnClickListener {
            val intent = Intent(
                Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                Uri.parse("package:$packageName")
            )
            startActivity(intent)
        }

        btnGrantNotif.setOnClickListener {
            requestNotificationPermission()
        }
    }

    override fun onResume() {
        super.onResume()
        refreshPermissionUi()
    }

    private fun refreshPermissionUi() {
        val hasOverlay = Settings.canDrawOverlays(this)
        btnGrantOverlay.visibility = if (hasOverlay) android.view.View.GONE else android.view.View.VISIBLE
        btnStart.isEnabled = hasOverlay

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            val hasNotif = hasNotificationPermission()
            btnGrantNotif.visibility = if (hasNotif) android.view.View.GONE else android.view.View.VISIBLE
        }
    }

    private fun hasNotificationPermission(): Boolean {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            ContextCompat.checkSelfPermission(
                this, Manifest.permission.POST_NOTIFICATIONS
            ) == PackageManager.PERMISSION_GRANTED
        } else {
            true
        }
    }

    private fun requestNotificationPermission() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            ActivityCompat.requestPermissions(
                this, arrayOf(Manifest.permission.POST_NOTIFICATIONS), 100
            )
        }
    }

    override fun onRequestPermissionsResult(
        requestCode: Int,
        permissions: Array<out String>,
        grantResults: IntArray
    ) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        refreshPermissionUi()
    }

    private fun startServiceAndOverlay() {
        if (!Settings.canDrawOverlays(this)) {
            refreshPermissionUi()
            return
        }
        val intent = Intent(this, StopwatchService::class.java)
        ContextCompat.startForegroundService(this, intent)
        moveTaskToBack(true)
    }

    override fun onNewIntent(intent: Intent?) {
        super.onNewIntent(intent)
        refreshPermissionUi()
    }
}
