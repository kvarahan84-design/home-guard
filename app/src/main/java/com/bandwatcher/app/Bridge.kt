package com.bandwatcher.app

import android.content.Context
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONObject

/** Receives progress from the Python run. */
fun interface RunListener {
    fun onEvent(json: String)
}

data class FindResult(val plugs: List<FoundPlug>, val error: String?)

/** Calls into the Python code. Every function blocks, so call them off the main thread. */
object Bridge {
    @Synchronized
    private fun api(context: Context): PyObject {
        if (!Python.isStarted()) Python.start(AndroidPlatform(context.applicationContext))
        return Python.getInstance().getModule("bandwatch.api")
    }

    fun checkBand(context: Context, mode: String = "real"): JSONObject =
        JSONObject(api(context).callAttr("check_band", mode).toString())

    fun findPlugs(context: Context, email: String, password: String, simulate: Boolean): FindResult {
        return runCatching {
            val reply = JSONObject(
                api(context).callAttr("find_plugs", email, password, simulate).toString(),
            )
            if (!reply.getBoolean("ok")) {
                val seen = reply.optInt("seen")
                val prefix = if (seen > 0) "$seen plugs answered. " else ""
                return FindResult(emptyList(), prefix + reply.getString("error"))
            }
            val list = reply.getJSONArray("plugs")
            FindResult(
                (0 until list.length()).map { list.getJSONObject(it) }
                    .filter { it.optBoolean("supported", true) }
                    .map {
                        FoundPlug(
                            id = it.getString("id"), name = it.getString("name"),
                            model = it.getString("model"), host = it.getString("host"),
                            on = it.optBoolean("on", true),
                        )
                    },
                null,
            )
        }.getOrElse { FindResult(emptyList(), "Search failed: ${it.message}") }
    }

    /** Every camera that answers, or null with the reason the search failed. */
    fun findCameras(context: Context, simulate: Boolean): Pair<List<FoundCamera>?, String?> =
        runCatching {
            val reply = JSONObject(api(context).callAttr("find_cameras", simulate).toString())
            if (!reply.getBoolean("ok")) {
                null to reply.getString("error")
            } else {
                val list = reply.getJSONArray("cameras")
                (0 until list.length()).map { list.getJSONObject(it) }
                    .map { FoundCamera(it.getString("id"), it.getString("host")) } to null
            }
        }.getOrElse { null to "Search failed: ${it.message}" }

    /** Looks for the saved cameras, trying again up to [tries] times while any is missing. */
    fun checkCameras(context: Context, settingsJson: String, tries: Int, gapSeconds: Int): JSONObject =
        JSONObject(
            api(context).callAttr("check_cameras", settingsJson, tries, gapSeconds).toString(),
        )

    fun run(
        context: Context, settingsJson: String, email: String, password: String,
        listener: RunListener,
    ): JSONObject = JSONObject(
        api(context).callAttr("run", settingsJson, email, password, listener).toString(),
    )
}
