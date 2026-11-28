package com.bandwatcher.app

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Calendar

class SettingsJsonTest {
    private val device = Device(
        key = "k", name = "Label \"one\"", delay = 45, enabled = false,
        plugId = "id", plugName = "Spare plug", model = "EP10", host = "host-9",
    )

    @Test
    fun everythingSurvivesSaving() {
        val settings = Settings(
            daily = true, hour = 23, minute = 5, retries = "3", recheckMinutes = "7",
            devices = listOf(device, device.copy(key = "k2", enabled = true)),
            testBand = "stuck", simulate = true,
        )
        assertEquals(settings, Settings.fromJson(settings.toJson()))
    }

    @Test
    fun orderOfDevicesIsKept() {
        val ordered = Settings(devices = listOf("c", "a", "b").map { device.copy(key = it) })
        val keys = Settings.fromJson(ordered.toJson()).devices.map { it.key }
        assertEquals(listOf("c", "a", "b"), keys)
    }

    @Test
    fun anEmptyListStaysEmpty() {
        assertTrue(Settings.fromJson(Settings(devices = emptyList()).toJson()).devices.isEmpty())
    }

    @Test
    fun pythonAlwaysGetsNumbers() {
        val json = JSONObject(Settings(retries = "", recheckMinutes = "").toJson())
        assertEquals(1, json.getInt("retries"))
        assertEquals(5, json.getInt("recheck_minutes"))
    }

    @Test
    fun theKasaPlugNameIsTheTitle() {
        assertEquals("Spare plug", device.title)
        assertEquals("EP10 · on after 45 s · Label \"one\"", device.details)
        assertEquals("EP10 · on after 45 s", device.copy(name = "").details)
        // Whatever was typed is shown, even if it only repeats the plug's name.
        assertEquals("spare plug", device.copy(name = "spare plug").note)
        assertEquals("EP10 · on after 45 s · spare plug", device.copy(name = "spare plug").details)
    }

    @Test
    fun withoutAPlugTheTypedLabelIsTheTitle() {
        val waiting = Device(name = "Second device", delay = 160)
        assertEquals("Second device", waiting.title)
        assertEquals("No plug chosen · on after 160 s", waiting.details)
    }

    @Test
    fun aRenamedPlugIsRenamedButKeepsItsAddress() {
        val found = listOf(FoundPlug("id", "New name", "KP125M", "host-200"))
        val others = device.copy(key = "k2", plugId = "other")
        val updated = Settings(devices = listOf(device, others)).withNames(found).devices
        assertEquals("New name", updated[0].plugName)
        assertEquals("KP125M", updated[0].model)
        assertEquals(device.host, updated[0].host)
        assertEquals(others, updated[1])
    }

    @Test
    fun onlyAnsweringCamerasGetNewAddresses() {
        val before = Settings(
            cameras = listOf(
                Camera(key = "a", name = "A", cameraId = "ID-A", host = "host-1"),
                Camera(key = "b", name = "B", cameraId = "ID-B", host = "host-2"),
                Camera(key = "c", name = "C"),
            ),
        )
        val after = before.withCameraHosts(mapOf("ID-A" to "host-9")).cameras
        assertEquals(listOf("host-9", "host-2", ""), after.map { it.host })
    }

    @Test
    fun camerasSurviveSaving() {
        val cameras = listOf(
            Camera(key = "a", name = "Camera \"one\"", cameraId = "ABC-000001-XY", host = "host-2"),
            Camera(key = "b", name = "Camera two"),
        )
        assertEquals(cameras, Settings.fromJson(Settings(cameras = cameras).toJson()).cameras)
    }

    @Test
    fun settingsSavedBeforeCamerasStillLoad() {
        val old = JSONObject(Settings(retries = "3").toJson()).apply { remove("cameras") }
        val loaded = Settings.fromJson(old.toString())
        assertEquals("3", loaded.retries)
        assertTrue(loaded.cameras.isEmpty())
    }

    @Test
    fun onlyValuesInRangeCanBeSaved() {
        for (good in listOf("0", "1", "5")) assertTrue(good, Settings(retries = good).valid)
        for (bad in listOf("", "6", "99")) assertFalse(bad, Settings(retries = bad).valid)
        for (good in listOf("1", "30")) assertTrue(good, Settings(recheckMinutes = good).valid)
        for (bad in listOf("", "0", "31")) assertFalse(bad, Settings(recheckMinutes = bad).valid)
    }

    @Test
    fun zeroRetriesMeansSwitchedOff() {
        assertFalse(Settings(retries = "0").retriesOn)
        assertFalse(Settings.fromJson(Settings(retries = "0").toJson()).retriesOn)
        assertTrue(Settings().retriesOn)
    }

    @Test
    fun nothingRunsByItselfAfterInstall() {
        val fresh = Settings()
        assertFalse(fresh.daily)
        assertFalse(fresh.testing)
        assertTrue(fresh.devices.isEmpty())
        assertTrue(fresh.cameras.isEmpty())
    }
}

class SignalRatingTest {
    /** Ratings seen in the T-Mobile app on 28 Nov 2026 for this gateway. */
    @Test
    fun agreesWithTheTMobileApp() {
        assertEquals(Quality.Good, Metric.RSSI.quality(-77.0))
        assertEquals(Quality.Excellent, Metric.RSRQ.quality(-10.0))
        assertEquals(Quality.Good, Metric.RSRP.quality(-88.0))
        assertEquals(Quality.Excellent, Metric.SINR.quality(23.0))
    }

    @Test
    fun excellentStartsAtTheIdealValue() {
        for ((metric, ideal) in listOf(
            Metric.RSSI to -75.0, Metric.RSRP to -80.0, Metric.RSRQ to -10.0, Metric.SINR to 20.0,
        )) {
            assertEquals(metric.name, Quality.Excellent, metric.quality(ideal))
            assertEquals(metric.name, Quality.Good, metric.quality(ideal - 1))
        }
    }
}

class NextRunTest {
    private fun at(day: Int, hour: Int, minute: Int, second: Int = 0): Long =
        Calendar.getInstance().apply {
            clear()
            set(2026, Calendar.NOVEMBER, day, hour, minute, second)
        }.timeInMillis

    @Test
    fun laterTodayStaysToday() {
        assertEquals(at(27, 6, 30), Scheduler.nextTime(6, 30, at(27, 5, 0)))
    }

    @Test
    fun alreadyPassedMovesToTomorrow() {
        assertEquals(at(28, 6, 30), Scheduler.nextTime(6, 30, at(27, 7, 0)))
    }

    @Test
    fun exactlyNowMovesToTomorrow() {
        assertEquals(at(28, 6, 30), Scheduler.nextTime(6, 30, at(27, 6, 30)))
    }

    @Test
    fun rollsOverTheMonth() {
        val next = Scheduler.nextTime(0, 0, at(30, 23, 59))
        assertEquals(Calendar.DECEMBER, Calendar.getInstance().apply { timeInMillis = next }.get(Calendar.MONTH))
    }
}
