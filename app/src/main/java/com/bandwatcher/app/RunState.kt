package com.bandwatcher.app

import android.content.Context
import android.os.SystemClock
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import org.json.JSONArray
import org.json.JSONObject

/** What the app knows about one device during a run. */
data class DeviceProgress(
    val key: String,
    val name: String,
    val delay: Int,
    val status: String = "waiting",
    /** elapsedRealtime when the plug should turn itself on, once its command is sent. */
    val dueAt: Long? = null,
) {
    /** Whether this run did, or tried to do, anything worth reporting about the plug. */
    val switched: Boolean get() = status != "waiting" && status != "ready"
}

data class LiveRun(
    val running: Boolean = true,
    val stage: String = "starting",
    val testing: Boolean = false,
    /** True for reboots the user started from the Plugs list; the band plays no part. */
    val plugsOnly: Boolean = false,
    /** Plugs still being rebooted, and what finished reboots reported (plugs only). */
    val busy: Set<String> = emptySet(),
    val reports: List<Pair<String, String>> = emptyList(),
    val bands: List<String> = emptyList(),
    val bandGood: Boolean? = null,
    val attempt: Int = 0,
    val attempts: Int = 0,
    val recheckLeft: Int? = null,
    val devices: List<DeviceProgress> = emptyList(),
    val outcome: String? = null,
    val message: String? = null,
)

object RunState {
    private val state = MutableStateFlow<LiveRun?>(null)
    val live: StateFlow<LiveRun?> = state

    val running: Boolean get() = state.value?.running == true

    /** A full run (check or reboot everything) is under way. */
    val fullRunning: Boolean get() = state.value?.let { it.running && !it.plugsOnly } == true

    fun start(settings: Settings) {
        state.value = LiveRun(
            testing = settings.testing,
            devices = settings.devices.filter { it.enabled }
                .map { DeviceProgress(it.key, it.title, it.delay) },
        )
    }

    /** Plug reboots can run side by side, but never alongside a full run or on a busy plug. */
    fun canStartPlugs(keys: Collection<String>): Boolean {
        val run = state.value
        return run == null || !run.running || run.plugsOnly && keys.none { it in run.busy }
    }

    fun startPlugs(settings: Settings, keys: List<String>) {
        val added = settings.devices.filter { it.key in keys }
            .map { DeviceProgress(it.key, it.title, it.delay) }
        state.update { run ->
            if (run != null && run.running && run.plugsOnly) {
                run.copy(
                    devices = run.devices.filterNot { it.key in keys } + added,
                    busy = run.busy + keys,
                )
            } else {
                LiveRun(
                    testing = settings.simulate, plugsOnly = true,
                    devices = added, busy = keys.toSet(),
                )
            }
        }
    }

    /** Progress from one of possibly several plug reboots; each speaks only for its plugs. */
    fun applyPlugs(keys: List<String>, event: JSONObject) {
        when (event.getString("stage")) {
            "plug" -> apply(event)
            "done" -> state.update { run ->
                if (run == null) return@update null
                val busy = run.busy - keys.toSet()
                val reports = run.reports +
                    (event.getString("outcome") to event.getString("message"))
                val trouble = reports.firstOrNull { it.first != "plug_rebooted" }
                run.copy(
                    busy = busy,
                    reports = reports,
                    running = busy.isNotEmpty(),
                    outcome = if (busy.isEmpty()) trouble?.first ?: "plug_rebooted" else null,
                    message = reports.joinToString("\n") { it.second },
                )
            }
        }
    }

    fun apply(event: JSONObject) {
        state.update { run ->
            if (run == null) return@update null
            when (val stage = event.getString("stage")) {
                "band" -> run.copy(bands = bandsOf(event), bandGood = event.getBoolean("good"))
                "preparing" -> run.copy(
                    stage = stage,
                    attempt = event.getInt("attempt"),
                    attempts = event.getInt("of"),
                    recheckLeft = null,
                    devices = run.devices.map { it.copy(status = "waiting", dueAt = null) },
                )
                "plug" -> run.copy(
                    stage = if (event.has("delay")) "sending" else run.stage,
                    devices = run.devices.map { device ->
                        if (device.key != event.getString("key")) {
                            device
                        } else {
                            device.copy(
                                status = event.getString("status"),
                                dueAt = if (event.has("delay")) {
                                    SystemClock.elapsedRealtime() + event.getInt("delay") * 1000L
                                } else {
                                    device.dueAt
                                },
                            )
                        }
                    },
                )
                "waiting" -> run.copy(stage = stage, recheckLeft = event.getInt("seconds_left"))
                "done" -> run.copy(
                    running = false,
                    stage = stage,
                    recheckLeft = null,
                    outcome = event.getString("outcome"),
                    message = event.getString("message"),
                )
                else -> run.copy(stage = stage)
            }
        }
    }

    fun bandsOf(json: JSONObject): List<String> {
        val list = json.optJSONArray("bands") ?: return emptyList()
        return (0 until list.length()).map { list.getString(it) }
    }
}

data class HistoryEntry(
    val time: Long,
    val outcome: String,
    val message: String,
    val bands: List<String>,
    val trigger: String,
    val testing: Boolean,
)

/** The last 20 runs, newest first. */
class History(context: Context) {
    private val preferences = context.getSharedPreferences("history", Context.MODE_PRIVATE)

    companion object {
        private val count = MutableStateFlow(0)

        /** Goes up each time a run is recorded, after everything it saved is in place. */
        val changes: StateFlow<Int> = count
    }

    fun load(): List<HistoryEntry> = runCatching {
        val list = JSONArray(preferences.getString("runs", "[]"))
        (0 until list.length()).map { list.getJSONObject(it) }.map {
            HistoryEntry(
                it.getLong("time"), it.getString("outcome"), it.getString("message"),
                RunState.bandsOf(it), it.getString("trigger"), it.getBoolean("testing"),
            )
        }
    }.getOrDefault(emptyList())

    /** Remember that a run is under way, in case the app is stopped before it ends. */
    fun markStarted(testing: Boolean) {
        val note = JSONObject().put("time", System.currentTimeMillis()).put("testing", testing)
        preferences.edit().putString("pending", note.toString()).commit()
    }

    fun markFinished() {
        preferences.edit().remove("pending").apply()
    }

    /** Called when the app process starts: any run still marked as under way was cut off. */
    fun recordInterrupted() {
        val note = preferences.getString("pending", null) ?: return
        markFinished()
        val json = runCatching { JSONObject(note) }.getOrNull() ?: return
        add(
            HistoryEntry(
                json.optLong("time"), "interrupted",
                "A run was cut off before it finished. Plugs switch back on by their own " +
                    "timers; check that your devices are on.",
                emptyList(), "interrupted", json.optBoolean("testing"),
            ),
        )
    }

    fun add(entry: HistoryEntry) {
        val all = (listOf(entry) + load()).take(20)
        val list = JSONArray(all.map {
            JSONObject()
                .put("time", it.time)
                .put("outcome", it.outcome)
                .put("message", it.message)
                .put("bands", JSONArray(it.bands))
                .put("trigger", it.trigger)
                .put("testing", it.testing)
        })
        preferences.edit().putString("runs", list.toString()).apply()
        count.update { it + 1 }
    }
}
