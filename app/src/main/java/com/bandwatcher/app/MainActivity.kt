package com.bandwatcher.app

import android.Manifest
import android.annotation.SuppressLint
import android.app.NotificationManager
import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.os.SystemClock
import android.provider.Settings as SystemSettings
import android.text.format.DateFormat
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.util.Date

private enum class Page { Dashboard, Reboot, Settings }

/** The latest look for the saved cameras. [online] stays null until one has finished. */
private data class CameraCheck(
    val checking: Boolean = false,
    val online: Set<String>? = null,
    /** The cameras that look covered. One added since then has no result yet. */
    val asked: Set<String> = emptySet(),
    /** Silent, but still holding their address, as sleeping battery cameras do. */
    val asleep: Set<String> = emptySet(),
    val at: String = "",
    val failed: Boolean = false,
)

class MainActivity : ComponentActivity() {
    private val resumes = mutableIntStateOf(0)
    private val askNotifications =
        registerForActivityResult(ActivityResultContracts.RequestPermission()) { resumes.intValue++ }

    override fun onResume() {
        super.onResume()
        resumes.intValue++ // re-read permissions and saved data when the app comes back
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // Light status and navigation bar icons on the dark background.
        val bars = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT)
        enableEdgeToEdge(statusBarStyle = bars, navigationBarStyle = bars)
        if (Build.VERSION.SDK_INT >= 33 && savedInstanceState == null) {
            askNotifications.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
        setContent { BandWatcherTheme { Root() } }
    }

    @Composable
    private fun Root() {
        val store = remember { SettingsStore(this) }
        val account = remember { AccountStore(this) }
        val resumed = resumes.intValue
        val run by RunState.live.collectAsState()
        var page by rememberSaveable { mutableStateOf(Page.Dashboard) }
        var settings by remember { mutableStateOf(store.load()) }
        var credentials by remember { mutableStateOf(account.load()) }
        var found by remember { mutableStateOf(store.loadFound()) }
        var searching by remember { mutableStateOf(false) }
        var searchMessage by remember { mutableStateOf<String?>(null) }
        var signingIn by remember { mutableStateOf(false) }
        var signInError by remember { mutableStateOf<String?>(null) }
        var reading by remember { mutableStateOf(BandReading()) }
        var refreshes by remember { mutableIntStateOf(0) }
        var confirmCheck by rememberSaveable { mutableStateOf(false) }
        // Keys of the plugs waiting for a "yes" before they are rebooted.
        var confirmPlugs by rememberSaveable { mutableStateOf(emptyList<String>()) }
        var now by remember { mutableLongStateOf(SystemClock.elapsedRealtime()) }
        var foundCameras by remember { mutableStateOf(store.loadFoundCameras()) }
        var findingCameras by remember { mutableStateOf(false) }
        var cameraMessage by remember { mutableStateOf<String?>(null) }
        var cameraCheck by remember { mutableStateOf(CameraCheck()) }
        var cameraRefreshes by remember { mutableIntStateOf(0) }
        LaunchedEffect(run?.running) {
            while (true) { // keeps the countdowns on the dashboard moving
                now = SystemClock.elapsedRealtime()
                if (run?.running != true) break
                delay(500)
            }
        }
        val recorded by History.changes.collectAsState()
        val history = remember(resumed, recorded, page) { History(this).load() }
        val scope = rememberCoroutineScope()
        val home = { page = Page.Dashboard }

        // Reload when a run ends (it may have learned new plug addresses) and set the alarm.
        LaunchedEffect(resumed, recorded) {
            settings = store.load()
            Scheduler.apply(this@MainActivity, settings)
        }
        LaunchedEffect(refreshes, resumed, run?.running) {
            reading = reading.copy(checking = true)
            reading = withContext(Dispatchers.IO) { readBand() }
        }

        fun save(next: Settings) {
            store.save(next)
            settings = next
            Scheduler.apply(this, next)
        }

        // Look for the saved cameras: on opening, after a run, on Refresh and when the
        // list changes.
        LaunchedEffect(cameraRefreshes, resumed, recorded, settings.cameras.map { it.cameraId }) {
            if (settings.cameras.isEmpty()) return@LaunchedEffect
            cameraCheck = cameraCheck.copy(checking = true)
            val asked = settings
            val result = withContext(Dispatchers.IO) { lookForCameras(asked) }
            cameraCheck = result.first
            // Remember new addresses, without touching anything edited meanwhile.
            val current = store.load()
            val moved = current.withCameraHosts(result.second)
            if (moved != current) {
                store.save(moved)
                settings = moved
            }
        }

        fun searchCameras(simulate: Boolean) {
            findingCameras = true
            cameraMessage = null
            scope.launch {
                val (answers, error) = withContext(Dispatchers.IO) {
                    Bridge.findCameras(this@MainActivity, simulate)
                }
                findingCameras = false
                if (answers == null) {
                    cameraMessage = error
                } else {
                    foundCameras = answers
                    store.saveFoundCameras(answers)
                    cameraMessage = when (answers.size) {
                        0 -> "No camera answered. Check that this device is on your home Wi-Fi."
                        1 -> "1 camera answered"
                        else -> "${answers.size} cameras answered"
                    }
                }
            }
        }

        // A search signs in to each plug, so it also checks a new password.
        fun search(using: Credentials?, fromSignIn: Boolean, simulate: Boolean) {
            if (RunState.running) { // a second connection could disturb the run
                val wait = "Wait until the run in progress finishes."
                if (fromSignIn) signInError = wait else searchMessage = wait
                return
            }
            searching = true
            searchMessage = null
            signInError = null
            scope.launch {
                val result = withContext(Dispatchers.IO) {
                    Bridge.findPlugs(
                        this@MainActivity, using?.email ?: "", using?.password ?: "", simulate,
                    )
                }
                searching = false
                if (result.error == null) {
                    found = result.plugs
                    store.saveFound(found)
                    // A plug renamed in the Kasa app is renamed here too.
                    val renamed = settings.withNames(found)
                    if (renamed != settings) save(renamed)
                    searchMessage = "Found ${found.size} plugs"
                    if (fromSignIn && using != null) {
                        account.save(using)
                        credentials = using
                        signingIn = false
                    }
                } else if (fromSignIn) {
                    signInError = result.error
                } else {
                    searchMessage = result.error
                }
            }
        }

        if (signingIn) {
            SignInDialog(
                busy = searching,
                error = signInError,
                onDismiss = { signingIn = false },
                onSignIn = { search(it, fromSignIn = true, simulate = false) },
            )
        }

        if (confirmCheck) {
            val targets = settings.devices.filter { it.enabled }
                .joinToString("\n") {
                    if (it.plugId.isEmpty()) "• ${it.title}: ${it.plugLabel}"
                    else "• ${it.title} (${it.model})" +
                        if (it.note.isBlank()) "" else " · ${it.note}"
                }
            val what = when {
                targets.isEmpty() -> "No device is included, so nothing will be switched."
                settings.simulate -> "Simulated plugs only. No hardware is switched."
                else -> "These plugs will switch off and back on:\n$targets"
            }
            AlertDialog(
                onDismissRequest = { confirmCheck = false },
                title = { Text("Check the band now?") },
                text = { Text("This happens only if n41 is missing.\n\n$what") },
                confirmButton = {
                    TextButton(onClick = {
                        confirmCheck = false
                        RunService.start(this, "manual")
                        page = Page.Reboot
                    }) { Text("Check") }
                },
                dismissButton = { TextButton(onClick = { confirmCheck = false }) { Text("Cancel") } },
            )
        }

        val picked = settings.devices.filter { it.key in confirmPlugs }
        if (picked.isNotEmpty()) {
            val close = { confirmPlugs = emptyList() }
            AlertDialog(
                onDismissRequest = close,
                title = {
                    Text(if (picked.size == 1) "Reboot ${picked[0].title}?" else "Reboot all plugs?")
                },
                text = { Text(rebootWarning(picked, settings)) },
                confirmButton = {
                    TextButton(onClick = {
                        RunService.start(this, "manual", only = picked.map { it.key })
                        close()
                    }) { Text("Reboot") }
                },
                dismissButton = { TextButton(onClick = close) { Text("Cancel") } },
            )
        }

        BackHandler(enabled = page != Page.Dashboard, onBack = home)
        when (page) {
            Page.Dashboard -> Dashboard(
                state = dashboard(settings, reading, run, history, now, cameraCheck),
                onSettings = { page = Page.Settings },
                onRefresh = { refreshes++ },
                onCheck = { confirmCheck = true },
                onProgress = { page = Page.Reboot },
                onReboot = { confirmPlugs = listOf(it) },
                onRebootAll = { confirmPlugs = includedPlugs(settings).map { it.key } },
                onRefreshCameras = { cameraRefreshes++ },
            )
            Page.Reboot -> RebootScreen(run, onBack = home)
            Page.Settings -> SettingsScreen(
                initial = settings,
                found = found,
                email = credentials?.email,
                searching = searching,
                searchMessage = searchMessage,
                allowances = remember(resumed) { allowances() },
                onBack = home,
                onSave = {
                    save(it)
                    say("Saved")
                    home()
                },
                onSignIn = {
                    signInError = null
                    signingIn = true
                },
                onSignOut = {
                    account.clear()
                    credentials = null
                    found = emptyList()
                    store.saveFound(found)
                    searchMessage = null
                },
                onFind = { search(credentials, fromSignIn = false, simulate = it) },
                onBatterySettings = ::askForBattery,
                onAlarmSettings = ::openAlarmSettings,
                onNotificationSettings = ::openNotificationSettings,
                foundCameras = foundCameras,
                findingCameras = findingCameras,
                cameraMessage = cameraMessage,
                onFindCameras = ::searchCameras,
            )
        }
    }

    private fun readBand(): BandReading = runCatching {
        val reply = Bridge.checkBand(this)
        val at = DateFormat.getTimeFormat(this).format(Date())
        if (!reply.getBoolean("ok")) {
            BandReading(checking = false, error = "The gateway did not answer.", at = at)
        } else {
            fun number(key: String): Double? =
                if (reply.isNull(key)) null else reply.optDouble(key).takeUnless { it.isNaN() }

            BandReading(
                checking = false,
                bands = RunState.bandsOf(reply),
                good = reply.getBoolean("good"),
                bars = number("bars")?.toInt(),
                rsrp = number("rsrp"),
                rsrq = number("rsrq"),
                rssi = number("rssi"),
                sinr = number("sinr"),
                uptime = number("uptime")?.let { uptimeText(it.toLong()) },
                at = at,
            )
        }
    }.getOrElse { BandReading(checking = false, error = "Could not check: ${it.message}") }

    /** One look at the saved cameras, and the addresses of those that answered. */
    private fun lookForCameras(settings: Settings): Pair<CameraCheck, Map<String, String>> =
        runCatching {
            // A camera can miss several messages in a row, so a missing one gets a second go.
            val report = Bridge.checkCameras(this, settings.toJson(), tries = 2, gapSeconds = 3)
            fun idsIn(name: String): Set<String> {
                val list = report.getJSONArray(name)
                return (0 until list.length()).map { list.getString(it) }.toSet()
            }
            val ids = idsIn("online")
            val hosts = Settings.camerasFromJson(report.getJSONArray("cameras"))
                .filter { it.cameraId in ids }
                .associate { it.cameraId to it.host }
            val at = DateFormat.getTimeFormat(this).format(Date())
            CameraCheck(
                checking = false, online = ids, asleep = idsIn("asleep"), at = at,
                asked = settings.cameras.map { it.cameraId }.toSet(),
            ) to hosts
        }.getOrElse {
            CameraCheck(checking = false, failed = true) to emptyMap()
        }

    private fun cameraSection(cameras: List<Camera>, check: CameraCheck): CameraSection? {
        if (cameras.isEmpty()) return null
        // Cameras not found yet go last; otherwise the order they were added in is kept.
        val rows = cameras.sortedBy { it.cameraId.isEmpty() }.map { camera ->
            val (status, color) = when {
                camera.cameraId.isEmpty() -> "Not found yet" to Palette.Warn
                check.online == null || camera.cameraId !in check.asked ->
                    (if (check.failed) "Not checked" else "Checking...") to Palette.Muted
                camera.cameraId in check.online -> "Online" to Palette.Excellent
                camera.cameraId in check.asleep -> "Asleep" to Palette.Good
                else -> "Not on network" to Palette.Bad
            }
            CameraRow(camera.name, if (camera.cameraId.isEmpty()) "" else camera.host, status, color)
        }
        val summary = when {
            check.failed -> "The check did not work. Try Refresh."
            check.online == null ||
                cameras.any { it.cameraId.isNotEmpty() && it.cameraId !in check.asked } ->
                "Looking for your cameras"
            else -> {
                val online = cameras.count { it.cameraId in check.online }
                val asleep = cameras.count { it.cameraId in check.asleep }
                // Kept short, so it stays on one line beside the Refresh button.
                val counts = when {
                    asleep == 0 -> "$online of ${cameras.size} online"
                    online == 0 -> "$asleep asleep"
                    else -> "$online online · $asleep asleep"
                }
                "$counts · ${check.at}"
            }
        }
        return CameraSection(rows, summary, check.checking)
    }

    /** What "Reboot all" covers: every included device that has a plug. */
    private fun includedPlugs(settings: Settings) =
        settings.devices.filter { it.enabled && it.plugId.isNotEmpty() }

    private fun rebootWarning(picked: List<Device>, settings: Settings): String {
        val list = picked.joinToString("\n") { "• ${it.title}: back on after ${it.delay} s" }
        val what = when {
            settings.simulate -> "Simulated plugs only. No hardware is switched."
            picked.size == 1 ->
                "It switches off now and turns back on by itself. " +
                    "Whatever is plugged into it loses power."
            else ->
                "They switch off together and each turns back on by itself. " +
                    "Whatever is plugged into them loses power."
        }
        val others = if (picked.size < settings.devices.size) {
            "\n\nOther devices are left alone."
        } else {
            ""
        }
        return "$what\n\n$list$others"
    }

    private fun dashboard(
        settings: Settings, reading: BandReading, run: LiveRun?, history: List<HistoryEntry>,
        now: Long, cameraCheck: CameraCheck,
    ): DashboardState {
        val next = Scheduler.nextTime(settings.hour, settings.minute)
        val allowed = Scheduler.allowed(this)
        val progress = run?.devices?.associateBy { it.key }.orEmpty()
        val running = run?.running == true
        val fullRun = running && run?.plugsOnly == false
        val busy = if (running) run?.busy.orEmpty() else emptySet()
        /** The status word, with a countdown while the plug's own timer is ticking. */
        fun statusText(key: String): String? {
            val device = progress[key] ?: return null
            if (!running && !device.switched) return null // that run left it alone
            val due = device.dueAt
            val ticking = (fullRun || key in busy) && due != null &&
                device.status in listOf("confirmed", "unconfirmed")
            if (!ticking) return plugStatus(device.status)
            val left = ((due!! - now + 999) / 1000).toInt()
            // The timer has run out, and the app has not looked at the plug yet.
            return if (left > 0) "Back in ${clock(left)}" else "Waiting to check"
        }
        val chosen = settings.devices.count { it.enabled && it.plugId.isNotEmpty() }
        val included = settings.devices.count { it.enabled }
        return DashboardState(
            reading = reading,
            nextCheck = when {
                !settings.daily -> "Not set"
                !allowed -> "Not allowed"
                else -> DateFormat.format("EEE ", next).toString() +
                    timeText(this, settings.hour, settings.minute)
            },
            dailyPill = if (settings.daily && allowed) "Daily on" else "Daily off",
            // Only worth saying while something is missing.
            plugSummary = if (chosen < included) "$chosen of $included have a plug" else "",
            plugs = settings.devices.map {
                PlugRow(
                    key = it.key,
                    hasPlug = it.plugId.isNotEmpty(),
                    canReboot = !fullRun && it.key !in busy,
                    device = it.title,
                    // Until a plug is chosen the label is the title, so it is not repeated.
                    note = it.note,
                    delay = it.delay,
                    // Nothing is said about a plug that is simply ready. An excluded device
                    // still shows what a reboot of its own is doing.
                    status = when {
                        !it.enabled && statusText(it.key) == null -> "Not part of full reboots"
                        it.plugId.isEmpty() -> "Choose a plug in Settings"
                        else -> statusText(it.key).orEmpty()
                    },
                    color = when {
                        it.plugId.isEmpty() -> if (it.enabled) Palette.Warn else Palette.Muted
                        statusText(it.key) != null -> statusColor(progress.getValue(it.key).status)
                        else -> if (it.enabled) Palette.Teal else Palette.Muted
                    },
                )
            },
            history = history.take(5).map {
                val time = DateFormat.format("MMM d ", it.time).toString() +
                    DateFormat.getTimeFormat(this).format(Date(it.time))
                val label = if (it.testing) " · test" else ""
                HistoryRow(
                    title = "$time · ${it.trigger}$label",
                    message = it.message,
                    color = when (it.outcome) {
                        "no_reboot_needed", "fixed", "plug_rebooted", "cameras_ok" ->
                            Palette.Excellent
                        "skipped", "cameras_missing" -> Palette.Warn
                        else -> Palette.Bad
                    },
                )
            },
            testNote = when {
                !settings.testing -> null
                settings.simulate -> "Test mode: simulated plugs, band setting '${settings.testBand}'."
                else -> "Test mode: the band is pretended for runs. Chosen plugs really switch off."
            },
            running = running,
            canRebootAll = !running && includedPlugs(settings).isNotEmpty(),
            cameras = cameraSection(settings.cameras, cameraCheck),
        )
    }

    private fun allowances() = Allowances(
        alarms = Scheduler.allowed(this),
        batteryUnrestricted = getSystemService(PowerManager::class.java)
            .isIgnoringBatteryOptimizations(packageName),
        notifications = getSystemService(NotificationManager::class.java).areNotificationsEnabled(),
    )

    /**
     * Android's own Allow or Deny prompt, naming this app. The daily check has to run on
     * time on a device nobody is using, and this app is installed by hand, not from a store.
     */
    @SuppressLint("BatteryLife")
    private fun askForBattery() {
        val mine = Uri.parse("package:$packageName")
        try {
            startActivity(Intent(SystemSettings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, mine))
        } catch (missing: ActivityNotFoundException) {
            startActivity(Intent(SystemSettings.ACTION_APPLICATION_DETAILS_SETTINGS, mine))
        }
    }

    /** Only Android 12 can have exact alarms switched off; later versions grant this app them. */
    private fun openAlarmSettings() {
        if (Build.VERSION.SDK_INT >= 31) {
            val mine = Uri.parse("package:$packageName")
            startActivity(Intent(SystemSettings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM, mine))
        }
    }

    private fun openNotificationSettings() {
        startActivity(
            Intent(SystemSettings.ACTION_APP_NOTIFICATION_SETTINGS)
                .putExtra(SystemSettings.EXTRA_APP_PACKAGE, packageName),
        )
    }

    private fun say(message: String) {
        Toast.makeText(this, message, Toast.LENGTH_SHORT).show()
    }
}
