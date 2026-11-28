package com.bandwatcher.app

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Build
import android.util.Log
import java.util.Calendar

/** One exact alarm for the next daily check. It is set again each time it fires. */
object Scheduler {
    fun nextTime(hour: Int, minute: Int, now: Long = System.currentTimeMillis()): Long {
        val next = Calendar.getInstance().apply {
            timeInMillis = now
            set(Calendar.HOUR_OF_DAY, hour)
            set(Calendar.MINUTE, minute)
            set(Calendar.SECOND, 0)
            set(Calendar.MILLISECOND, 0)
        }
        if (next.timeInMillis <= now) next.add(Calendar.DAY_OF_MONTH, 1)
        return next.timeInMillis
    }

    fun allowed(context: Context): Boolean =
        Build.VERSION.SDK_INT < 31 ||
            context.getSystemService(AlarmManager::class.java).canScheduleExactAlarms()

    /**
     * Returns the time that was scheduled, or null if the daily run is off or not allowed.
     * Only times after [from] are used.
     */
    fun apply(context: Context, settings: Settings, from: Long = System.currentTimeMillis()): Long? {
        val manager = context.getSystemService(AlarmManager::class.java)
        val run = PendingIntent.getBroadcast(
            context, 0, Intent(context, AlarmReceiver::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        manager.cancel(run)
        if (!settings.daily || !allowed(context)) return null
        val at = nextTime(settings.hour, settings.minute, from)
        val open = PendingIntent.getActivity(
            context, 0, Intent(context, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE,
        )
        manager.setAlarmClock(AlarmManager.AlarmClockInfo(at, open), run)
        Log.i("BandWatcher", "next daily check at $at")
        return at
    }
}

class AlarmReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        Log.i("BandWatcher", "daily alarm fired")
        // Skip the current minute, so an alarm delivered a moment early is not set again.
        Scheduler.apply(context, SettingsStore(context).load(), System.currentTimeMillis() + 60_000)
        RunService.start(context, "daily")
    }
}

/** Alarms are lost when the device restarts or the app is updated, so set it again. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_BOOT_COMPLETED ||
            intent.action == Intent.ACTION_MY_PACKAGE_REPLACED
        ) {
            Scheduler.apply(context, SettingsStore(context).load())
        }
    }
}
