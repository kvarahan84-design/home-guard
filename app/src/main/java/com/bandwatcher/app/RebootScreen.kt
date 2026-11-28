package com.bandwatcher.app

import android.os.SystemClock
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay

private val statusText = mapOf(
    "waiting" to "Waiting",
    "ready" to "Ready",
    "confirmed" to "Off, timer running",
    "unconfirmed" to "Sent, now unreachable",
    "failed" to "Did not accept",
    "unreachable" to "Not reachable",
    "on" to "Back on",
    "turned_on" to "Was off, switched on",
    "not_rebooted" to "Never switched off",
)

fun plugStatus(status: String): String = statusText[status] ?: status

fun statusColor(status: String): Color = when (status) {
    "on", "ready" -> Palette.Excellent
    "confirmed", "unconfirmed" -> Palette.Good
    "turned_on", "not_rebooted" -> Palette.Warn
    "failed", "unreachable" -> Palette.Bad
    else -> Palette.Muted
}

private fun headline(run: LiveRun): String = when {
    run.outcome != null -> when (run.outcome) {
        "no_reboot_needed" -> "No reboot needed"
        "fixed" -> "Fixed: n41 is back"
        "still_wrong_band" -> "Still not n41"
        "gateway_unreachable", "gateway_unreachable_after" -> "Gateway not answering"
        "setup_needed" -> "Setup needed"
        "plugs_not_ready" -> "A plug was not ready"
        "reboot_failed" -> "A plug refused"
        "plug_rebooted" -> "Back on"
        "plug_trouble" -> "Check this plug"
        "skipped" -> "Skipped"
        else -> "Something went wrong"
    }
    run.plugsOnly -> "Rebooting plugs"
    run.stage == "preparing" -> "Checking the plugs"
    run.stage == "sending" -> "Switching plugs off"
    run.stage == "waiting" -> "Waiting for devices"
    run.stage == "verifying" -> "Checking the result"
    else -> "Checking the gateway"
}

@Composable
fun RebootScreen(run: LiveRun?, onBack: () -> Unit) {
    var now by remember { mutableLongStateOf(SystemClock.elapsedRealtime()) }
    LaunchedEffect(run?.running) {
        while (run?.running == true) {
            now = SystemClock.elapsedRealtime()
            delay(500)
        }
    }

    Screen(if (run?.running == true) "Run in progress" else "Last run", onBack) {
        if (run == null) {
            Text("No run since the app was opened.", fontSize = 14.sp, color = Palette.Muted)
            return@Screen
        }
        if (run.testing) {
            Text("Test mode", fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = Palette.Warn)
        }

        val bad = run.outcome in listOf(
            "still_wrong_band", "gateway_unreachable", "gateway_unreachable_after",
            "setup_needed", "plugs_not_ready", "reboot_failed", "plug_trouble", "error",
        )
        val warn = bad || (run.outcome == null && run.bandGood == false)
        val color = if (warn) Palette.WarnSoft else Palette.TealSoft
        val ink = if (warn) Palette.Warn else Palette.TealDeep
        Panel(color = color, corner = 20) {
            Text(headline(run), fontSize = 22.sp, fontWeight = FontWeight.Bold, color = ink)
            if (run.bands.isNotEmpty()) {
                Text("Band: ${run.bands.joinToString(" + ")}", fontSize = 16.sp, color = ink)
            }
            if (run.attempt > 0) {
                Text("Attempt ${run.attempt} of ${run.attempts}", fontSize = 13.sp, color = ink)
            }
            run.message?.let { Text(it, fontSize = 14.sp, color = ink, modifier = Modifier.padding(top = 8.dp)) }
        }

        run.recheckLeft?.let {
            Panel {
                Row {
                    Text("Band checked again in", fontSize = 14.sp, color = Palette.Ink, modifier = Modifier.weight(1f))
                    Text(clock(it), fontSize = 18.sp, fontWeight = FontWeight.Bold, color = Palette.Ink)
                }
            }
        }

        Panel {
            Text(
                "Devices", fontSize = 15.sp, fontWeight = FontWeight.SemiBold,
                color = Palette.Ink, modifier = Modifier.padding(bottom = 8.dp),
            )
            run.devices.forEach { device ->
                HorizontalDivider(color = Palette.Divider)
                val due = device.dueAt
                val counting = run.running && due != null &&
                    device.status in listOf("confirmed", "unconfirmed")
                val left = if (counting) ((due!! - now + 999) / 1000).toInt() else 0
                Row(
                    Modifier.fillMaxWidth().heightIn(min = 60.dp).padding(vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Dot(statusColor(device.status))
                    Column(Modifier.weight(1f)) {
                        Text(device.name, fontSize = 15.sp, color = Palette.Ink)
                        val idle = !run.running && !device.switched
                        Text(
                            if (idle) "Not switched" else plugStatus(device.status),
                            fontSize = 12.sp, color = statusColor(device.status),
                        )
                    }
                    if (counting) {
                        Text(
                            if (left > 0) clock(left) else "due now",
                            fontSize = 20.sp, fontWeight = FontWeight.Bold, color = Palette.Ink,
                        )
                    }
                }
                if (counting) {
                    val done = 1f - left.toFloat() / device.delay.coerceAtLeast(1)
                    Meter(done.coerceIn(0f, 1f), Palette.Teal)
                    Box(Modifier.height(8.dp))
                }
            }
        }

        if (run.running) {
            Panel(color = Palette.CardHigh) {
                Text(
                    "Each plug runs its own timer, so it turns on even while the network is down. " +
                        "Countdowns are estimates until the app reconnects.",
                    fontSize = 13.sp, color = Palette.Ink,
                )
            }
        }
    }
}

fun clock(seconds: Int): String = "%d:%02d".format(seconds / 60, seconds % 60)

/**
 * Shared frame for the secondary screens: a back button, a title and an optional action
 * that stay in place above the scrolling content.
 */
@Composable
fun Screen(
    title: String,
    onBack: () -> Unit,
    action: @Composable () -> Unit = {},
    content: @Composable ColumnScope.() -> Unit,
) {
    Column(
        Modifier
            .fillMaxSize()
            .background(Palette.Background)
            .safeDrawingPadding(),
    ) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            TextButton(onClick = onBack) { Text("Back", fontWeight = FontWeight.SemiBold) }
            Text(
                title, fontSize = 20.sp, fontWeight = FontWeight.Bold, color = Palette.Ink,
                modifier = Modifier.padding(start = 8.dp).weight(1f),
            )
            action()
        }
        Column(
            Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(start = 20.dp, end = 20.dp, bottom = 12.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
            content = content,
        )
    }
}
