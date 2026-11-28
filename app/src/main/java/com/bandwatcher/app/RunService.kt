package com.bandwatcher.app

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.wifi.WifiManager
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import android.util.Log
import org.json.JSONArray
import org.json.JSONObject
import kotlin.concurrent.thread

/**
 * Runs checks and reboots while the screen is off or the app is closed.
 *
 * Either one full run, or any number of plug reboots on different plugs. [jobs] and
 * [dailyWaiting] are only touched on the main thread.
 */
class RunService : Service() {
    override fun onBind(intent: Intent?): IBinder? = null

    private val main = Handler(Looper.getMainLooper())
    private var jobs = 0
    private var dailyWaiting = false

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        createChannels(this)
        val only = intent?.getStringArrayExtra(ONLY)?.toList()
        val text = if (only != null || jobs > 0 && !RunState.fullRunning) "Rebooting plugs"
        else "Checking the gateway"
        val progress = notification(this, PROGRESS_CHANNEL, text, ongoing = true)
        if (Build.VERSION.SDK_INT >= 29) {
            startForeground(PROGRESS_ID, progress, ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE)
        } else {
            startForeground(PROGRESS_ID, progress)
        }
        if (intent != null) {
            val trigger = intent.getStringExtra(TRIGGER) ?: "manual"
            if (only != null) {
                if (RunState.canStartPlugs(only)) {
                    val settings = SettingsStore(this).load()
                    RunState.startPlugs(settings, only)
                    launch(settings, trigger, only)
                }
            } else if (!RunState.running) {
                beginFull(trigger)
            } else if (trigger == "daily" && !RunState.fullRunning) {
                dailyWaiting = true // it starts when the plug reboots have finished
            }
        }
        if (jobs == 0) stopSelf()
        return START_NOT_STICKY
    }

    private fun beginFull(trigger: String) {
        val settings = SettingsStore(this).load()
        RunState.start(settings)
        launch(settings, trigger, null)
    }

    private fun launch(settings: Settings, trigger: String, only: List<String>?) {
        jobs++
        thread(name = "reboot-run") {
            try {
                execute(settings, trigger, only)
            } finally {
                main.post(::jobEnded)
            }
        }
    }

    private fun jobEnded() {
        jobs--
        if (jobs > 0) return
        History(this).markFinished()
        if (dailyWaiting) {
            dailyWaiting = false
            beginFull("daily")
        } else {
            stopForeground(STOP_FOREGROUND_REMOVE)
            stopSelf()
        }
    }

    @Suppress("DEPRECATION")
    private fun execute(settings: Settings, trigger: String, only: List<String>?) {
        val wake = getSystemService(PowerManager::class.java)
            .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "bandwatcher:run")
        val wifi = applicationContext.getSystemService(WifiManager::class.java)
            .createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "bandwatcher:run")
        wake.acquire(MAX_RUN_MILLIS)
        wifi.acquire()
        // A plug reboot never reads the band, so only pretend plugs make it a test.
        val testing = if (only == null) settings.testing else settings.simulate
        History(this).markStarted(testing)
        val report: (JSONObject) -> Unit = { event ->
            if (only == null) RunState.apply(event) else RunState.applyPlugs(only, event)
        }
        val result = try {
            // A scheduled run must never switch real plugs because of a pretend band.
            if (trigger == "daily" && !settings.simulate && settings.testBand != "real") {
                finished("skipped", "Test mode is on, so the daily run was skipped.", report)
            } else {
                val account = AccountStore(this).load()
                var lastNote = ""
                val request = JSONObject(settings.toJson())
                    .putOpt("only", only?.let { JSONArray(it) })
                    .toString()
                Bridge.run(
                    this, request, account?.email ?: "", account?.password ?: "",
                ) { text ->
                    val event = JSONObject(text)
                    report(event)
                    val note = if (only == null) progressText(event) else null
                    if (note != null && note != lastNote) {
                        lastNote = note
                        notify(PROGRESS_ID, notification(this, PROGRESS_CHANNEL, note, ongoing = true))
                    }
                }
            }
        } catch (error: Throwable) {
            Log.e("BandWatcher", "run failed", error)
            finished("error", "The run stopped: ${error.message}", report)
        }

        synchronized(saving) { // several plug reboots can end at about the same time
            rememberAddresses(result, only)
            History(this).add(
                HistoryEntry(
                    System.currentTimeMillis(), result.getString("outcome"),
                    result.getString("message"), RunState.bandsOf(result),
                    when {
                        only == null -> trigger
                        only.size == 1 -> "one plug"
                        else -> "reboot all"
                    },
                    testing,
                ),
            )
        }
        Log.i("BandWatcher", "run finished: ${result.getString("outcome")}")
        notify(RESULT_ID, notification(this, RESULT_CHANNEL, result.getString("message"), ongoing = false))
        val rebooted = result.optInt("attempts") > 0
        if (settings.cameras.isNotEmpty() && result.getString("outcome") != "skipped" &&
            (rebooted || trigger == "daily")
        ) {
            watchCameras(settings, rebooted, testing)
        }
        if (wifi.isHeld) wifi.release()
        if (wake.isHeld) wake.release()
    }

    /**
     * After the plugs are done, so their buttons are free again: see that the cameras are
     * back. They can take a few minutes after a reboot, so they get longer then.
     */
    private fun watchCameras(settings: Settings, rebooted: Boolean, testing: Boolean) {
        notify(PROGRESS_ID, notification(this, PROGRESS_CHANNEL, "Checking the cameras", ongoing = true))
        val report = runCatching {
            val tries = if (rebooted) CAMERA_TRIES_AFTER_REBOOT else CAMERA_TRIES
            Bridge.checkCameras(this, settings.toJson(), tries, CAMERA_GAP_SECONDS)
        }.getOrElse {
            Log.e("BandWatcher", "camera check failed", it)
            return
        }
        // A reboot can give cameras new addresses. Remember them now: once a camera
        // sleeps, its saved address is all there is to go by.
        synchronized(saving) { rememberCameraAddresses(report) }
        val missing = report.getJSONArray("missing").length() > 0
        // A quiet day with every camera present is not worth a line in the history.
        if (!rebooted && !missing) return
        val message = report.getString("message")
        synchronized(saving) {
            History(this).add(
                HistoryEntry(
                    System.currentTimeMillis(),
                    if (missing) "cameras_missing" else "cameras_ok",
                    message, emptyList(), "cameras", testing,
                ),
            )
        }
        if (missing) {
            notify(CAMERA_ID, notification(this, RESULT_CHANNEL, message, ongoing = false))
        }
    }

    private fun rememberCameraAddresses(report: JSONObject) {
        val online = report.getJSONArray("online")
        val answered = (0 until online.length()).map { online.getString(it) }.toSet()
        val hosts = Settings.camerasFromJson(report.getJSONArray("cameras"))
            .filter { it.cameraId in answered }
            .associate { it.cameraId to it.host }
        val store = SettingsStore(this)
        val current = store.load()
        val updated = current.withCameraHosts(hosts)
        if (updated != current) store.save(updated)
    }

    private fun finished(outcome: String, message: String, report: (JSONObject) -> Unit): JSONObject {
        val result = JSONObject().put("stage", "done").put("outcome", outcome).put("message", message)
        report(result)
        return result
    }

    /** Plugs can get new IP addresses; keep the ones that worked, without touching other edits. */
    private fun rememberAddresses(result: JSONObject, only: List<String>?) {
        val list = result.optJSONArray("devices") ?: return
        val hosts = (0 until list.length()).map { list.getJSONObject(it) }
            // A plug reboot only learns about its own plugs; the rest may be out of date.
            .filter { only == null || it.getString("key") in only }
            .associate { it.getString("key") to it.optString("host") }
        val store = SettingsStore(this)
        val current = store.load()
        val updated = current.copy(
            devices = current.devices.map { device ->
                // Only a changed address is news; a plug this job left alone keeps its own.
                val host = hosts[device.key]
                if (host.isNullOrEmpty()) device else device.copy(host = host)
            },
        )
        if (updated != current) store.save(updated)
    }

    private fun progressText(event: JSONObject): String? = when (event.getString("stage")) {
        "preparing" -> "Checking the plugs"
        "plug" -> if (event.has("delay")) "Switching plugs off" else null
        "waiting" -> "Waiting for devices to come back"
        "verifying" -> "Checking the result"
        else -> null
    }

    private fun notify(id: Int, notification: Notification) {
        getSystemService(NotificationManager::class.java).notify(id, notification)
    }

    companion object {
        private const val TRIGGER = "trigger"
        private const val ONLY = "only"
        private const val PROGRESS_CHANNEL = "progress"
        private const val RESULT_CHANNEL = "result"
        private const val PROGRESS_ID = 1
        private const val RESULT_ID = 2
        private const val CAMERA_ID = 3
        private const val CAMERA_TRIES = 3
        private const val CAMERA_TRIES_AFTER_REBOOT = 12
        private const val CAMERA_GAP_SECONDS = 10
        private const val MAX_RUN_MILLIS = 3 * 60 * 60 * 1000L
        private val saving = Any()

        /** [only] lists the devices to reboot together, whatever the band is. */
        fun start(context: Context, trigger: String, only: List<String>? = null) {
            context.startForegroundService(
                Intent(context, RunService::class.java)
                    .putExtra(TRIGGER, trigger)
                    .putExtra(ONLY, only?.toTypedArray()),
            )
        }

        private fun createChannels(context: Context) {
            val manager = context.getSystemService(NotificationManager::class.java)
            manager.createNotificationChannel(
                NotificationChannel(PROGRESS_CHANNEL, "Run progress", NotificationManager.IMPORTANCE_LOW),
            )
            manager.createNotificationChannel(
                NotificationChannel(RESULT_CHANNEL, "Run results", NotificationManager.IMPORTANCE_DEFAULT),
            )
        }

        private fun notification(context: Context, channel: String, text: String, ongoing: Boolean): Notification {
            val open = PendingIntent.getActivity(
                context, 0, Intent(context, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE,
            )
            return Notification.Builder(context, channel)
                .setSmallIcon(android.R.drawable.stat_notify_sync)
                .setContentTitle("Home Guard")
                .setContentText(text)
                .setStyle(Notification.BigTextStyle().bigText(text))
                .setContentIntent(open)
                .setOngoing(ongoing)
                .setAutoCancel(!ongoing)
                .build()
        }
    }
}
