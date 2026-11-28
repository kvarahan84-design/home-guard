package com.bandwatcher.app

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID

const val MIN_DELAY = 30
const val MAX_DELAY = 900
const val MAX_RETRIES = 5
const val MIN_RECHECK = 1
const val MAX_RECHECK = 30

/** One thing to reboot. All commands are sent together; list order is for display. */
data class Device(
    val key: String = UUID.randomUUID().toString(),
    val name: String,
    val delay: Int,
    val enabled: Boolean = true,
    val plugId: String = "",
    val plugName: String = "",
    val model: String = "",
    val host: String = "",
) {
    val plugLabel: String
        get() = if (plugId.isEmpty()) "No plug chosen" else "$plugName ($model)"

    /** What the app calls it: the Kasa plug's own name, or the typed label until one is chosen. */
    val title: String get() = if (plugId.isEmpty()) name else plugName.ifEmpty { name }

    /** The typed label for what is plugged in. Without a plug the label is the title itself. */
    val note: String get() = if (plugId.isEmpty()) "" else name

    /** The line under the title. */
    val details: String
        get() = listOf(if (plugId.isEmpty()) "No plug chosen" else model, "on after $delay s", note)
            .filter { it.isNotBlank() }
            .joinToString(" · ")
}

/** A plug found on the network. */
data class FoundPlug(
    val id: String,
    val name: String,
    val model: String,
    val host: String,
    /** Whether the outlet was powered at the last search. */
    val on: Boolean = true,
)

/** A camera the app watches for. It is only looked for, never switched or changed. */
data class Camera(
    val key: String = UUID.randomUUID().toString(),
    val name: String,
    /** What the camera answers a search with; empty until it has been found. */
    val cameraId: String = "",
    /** Its address when last seen. */
    val host: String = "",
)

/** A camera that answered a search. On screen it is known by its address. */
data class FoundCamera(val id: String, val host: String)

data class Settings(
    /** Off until the user turns it on, so nothing runs by itself during setup. */
    val daily: Boolean = false,
    val hour: Int = 6,
    val minute: Int = 30,
    val retries: String = "1",
    val recheckMinutes: String = "5",
    /** Empty until the user adds plugs. */
    val devices: List<Device> = emptyList(),
    val cameras: List<Camera> = emptyList(),
    /** Testing: "real", or "fix", "stuck", "silent" to pretend about the gateway. */
    val testBand: String = "real",
    /** Testing: use pretend plugs instead of real ones. */
    val simulate: Boolean = false,
) {
    val testing: Boolean get() = simulate || testBand != "real"

    /** Zero retries means a run reboots once at most. */
    val retriesOn: Boolean get() = retries != "0"
    val retriesValid: Boolean get() = retries.toIntOrNull() in 0..MAX_RETRIES
    val recheckValid: Boolean get() = recheckMinutes.toIntOrNull() in MIN_RECHECK..MAX_RECHECK
    val valid: Boolean get() = retriesValid && recheckValid

    /** Takes the new address of each camera that answered; the others keep theirs. */
    fun withCameraHosts(hosts: Map<String, String>): Settings = copy(
        cameras = cameras.map { camera ->
            hosts[camera.cameraId]?.let { camera.copy(host = it) } ?: camera
        },
    )

    /** Takes each chosen plug's current name and model from a search. */
    fun withNames(found: List<FoundPlug>): Settings {
        val byId = found.associateBy { it.id }
        return copy(
            devices = devices.map { device ->
                val plug = byId[device.plugId] ?: return@map device
                device.copy(plugName = plug.name, model = plug.model)
            },
        )
    }

    fun toJson(): String = JSONObject()
        .put("test_band", testBand)
        .put("simulate", simulate)
        // Python reads this spelling; the app keeps its own below.
        .put("recheck_minutes", recheckMinutes.toIntOrNull() ?: 5)
        .put("daily", daily)
        .put("hour", hour)
        .put("minute", minute)
        .put("retries", retries.toIntOrNull() ?: 1)
        .put("recheckMinutes", recheckMinutes)
        .put("devices", JSONArray(devices.map {
            JSONObject()
                .put("key", it.key)
                .put("name", it.name)
                .put("delay", it.delay)
                .put("enabled", it.enabled)
                .put("plugId", it.plugId)
                .put("plugName", it.plugName)
                .put("model", it.model)
                .put("host", it.host)
        }))
        .put("cameras", JSONArray(cameras.map {
            JSONObject()
                .put("key", it.key)
                .put("name", it.name)
                .put("cameraId", it.cameraId)
                .put("host", it.host)
        }))
        .toString()

    companion object {
        fun fromJson(text: String): Settings {
            val json = JSONObject(text)
            val list = json.getJSONArray("devices")
            return Settings(
                daily = json.getBoolean("daily"),
                hour = json.getInt("hour"),
                minute = json.getInt("minute"),
                retries = json.get("retries").toString(), // saved as a number
                recheckMinutes = json.getString("recheckMinutes"),
                testBand = json.optString("test_band", "real"),
                simulate = json.optBoolean("simulate"),
                devices = (0 until list.length()).map { deviceFromJson(list.getJSONObject(it)) },
                cameras = camerasFromJson(json.optJSONArray("cameras")),
            )
        }

        /** Settings saved before cameras existed have no list. */
        fun camerasFromJson(list: JSONArray?): List<Camera> =
            (0 until (list?.length() ?: 0)).map { list!!.getJSONObject(it) }.map {
                Camera(
                    key = it.getString("key"), name = it.getString("name"),
                    cameraId = it.optString("cameraId"), host = it.optString("host"),
                )
            }

        fun deviceFromJson(item: JSONObject) = Device(
            key = item.getString("key"),
            name = item.getString("name"),
            delay = item.getInt("delay"),
            enabled = item.getBoolean("enabled"),
            plugId = item.getString("plugId"),
            plugName = item.getString("plugName"),
            model = item.getString("model"),
            host = item.optString("host"),
        )
    }
}

/** Saves settings on this device. No passwords are stored here. */
class SettingsStore(context: Context) {
    private val preferences = context.getSharedPreferences("settings", Context.MODE_PRIVATE)

    fun load(): Settings {
        val text = preferences.getString("json", null) ?: return Settings()
        return runCatching { Settings.fromJson(text) }.getOrDefault(Settings())
    }

    fun save(settings: Settings) {
        preferences.edit().putString("json", settings.toJson()).apply()
    }

    /** The plugs seen at the last search, so they can be chosen without searching again. */
    fun loadFound(): List<FoundPlug> = runCatching {
        val list = JSONArray(preferences.getString("found", "[]"))
        (0 until list.length()).map { list.getJSONObject(it) }.map {
            FoundPlug(
                it.getString("id"), it.getString("name"), it.getString("model"),
                it.getString("host"), it.optBoolean("on", true),
            )
        }
    }.getOrDefault(emptyList())

    /** The cameras that answered the last search, so one can be added without searching. */
    fun loadFoundCameras(): List<FoundCamera> = runCatching {
        val list = JSONArray(preferences.getString("foundCameras", "[]"))
        (0 until list.length()).map { list.getJSONObject(it) }
            .map { FoundCamera(it.getString("id"), it.getString("host")) }
    }.getOrDefault(emptyList())

    fun saveFoundCameras(cameras: List<FoundCamera>) {
        val list = JSONArray(cameras.map { JSONObject().put("id", it.id).put("host", it.host) })
        preferences.edit().putString("foundCameras", list.toString()).apply()
    }

    fun saveFound(plugs: List<FoundPlug>) {
        val list = JSONArray(plugs.map {
            JSONObject().put("id", it.id).put("name", it.name).put("model", it.model)
                .put("host", it.host).put("on", it.on)
        })
        preferences.edit().putString("found", list.toString()).apply()
    }
}
