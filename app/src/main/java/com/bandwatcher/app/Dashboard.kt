package com.bandwatcher.app

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** The latest reading of the real gateway. Anything it did not report stays null. */
data class BandReading(
    val checking: Boolean = true,
    val bands: List<String> = emptyList(),
    val good: Boolean = false,
    val bars: Int? = null,
    val rsrp: Double? = null,
    val rsrq: Double? = null,
    val rssi: Double? = null,
    val sinr: Double? = null,
    /** How long the gateway has been on, such as "14 h 37 min". */
    val uptime: String? = null,
    val error: String? = null,
    val at: String = "",
)

data class PlugRow(
    val key: String,
    val device: String,
    /** The typed label for what is plugged in; empty if there is none. */
    val note: String,
    val delay: Int,
    val status: String,
    val color: Color,
    /** A plug is chosen, so it has a Reboot button. */
    val hasPlug: Boolean,
    /** The button works: this plug is idle and no full run is under way. */
    val canReboot: Boolean,
)

data class HistoryRow(val title: String, val message: String, val color: Color)

data class CameraRow(val name: String, val detail: String, val status: String, val color: Color)

data class CameraSection(
    val rows: List<CameraRow>,
    /** How many answered, and when they were last looked for. */
    val summary: String,
    val checking: Boolean,
)

data class DashboardState(
    val reading: BandReading,
    val nextCheck: String,
    val dailyPill: String,
    val plugSummary: String,
    val plugs: List<PlugRow>,
    val history: List<HistoryRow>,
    val testNote: String?,
    val running: Boolean,
    val canRebootAll: Boolean,
    /** Null while no camera has been added. */
    val cameras: CameraSection?,
)

@Composable
fun Dashboard(
    state: DashboardState,
    onSettings: () -> Unit,
    onRefresh: () -> Unit,
    onCheck: () -> Unit,
    onProgress: () -> Unit,
    onReboot: (key: String) -> Unit,
    onRebootAll: () -> Unit,
    onRefreshCameras: () -> Unit,
) {
    Column(
        Modifier
            .fillMaxSize()
            .background(Palette.Background)
            .safeDrawingPadding(),
    ) {
        Row(
            Modifier.fillMaxWidth().padding(start = 16.dp, end = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                "Home Guard", fontSize = 18.sp, fontWeight = FontWeight.Bold,
                color = Palette.Ink, modifier = Modifier.weight(1f),
            )
            TextButton(onClick = onSettings) { Text("Settings", fontWeight = FontWeight.SemiBold) }
        }

        // The main button stays in reach while the details scroll above it.
        Column(
            Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 12.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            if (state.testNote != null) {
                Panel(color = Palette.WarnSoft, corner = 12, vertical = 6) {
                    Text(state.testNote, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = Palette.Warn)
                }
            }

            BandCard(state.reading, onRefresh)

            if (state.reading.error == null) {
                listOf(Metric.RSRP to state.reading.rsrp, Metric.SINR to state.reading.sinr)
                    .let { MetricRow(it) }
                listOf(Metric.RSRQ to state.reading.rsrq, Metric.RSSI to state.reading.rssi)
                    .let { MetricRow(it) }
            }

            Panel(corner = 14, vertical = 8) {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text("Next automatic check", fontSize = 11.sp, color = Palette.Muted)
                        Text(state.nextCheck, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = Palette.Ink)
                    }
                    Pill(state.dailyPill)
                }
            }

            // The same space above and below each plug row, including the last one.
            Panel(corner = 14, vertical = 2) {
                Row(
                    Modifier.fillMaxWidth().padding(top = 8.dp, bottom = 6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(Modifier.weight(1f)) {
                        Text("Plugs", fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = Palette.Ink)
                        if (state.plugSummary.isNotEmpty()) {
                            Text(state.plugSummary, fontSize = 11.sp, color = Palette.Warn)
                        }
                    }
                    Button(
                        onClick = onRebootAll,
                        enabled = state.canRebootAll,
                        contentPadding = PaddingValues(horizontal = 14.dp),
                        modifier = Modifier.height(34.dp),
                    ) { Text("Reboot all", fontSize = 12.sp, fontWeight = FontWeight.Bold) }
                }
                if (state.plugs.isEmpty()) {
                    Text(
                        "Add your plugs in Settings.", fontSize = 13.sp, color = Palette.Muted,
                        modifier = Modifier.padding(bottom = 10.dp),
                    )
                }
                state.plugs.forEach { plug ->
                    HorizontalDivider(color = Palette.Divider)
                    Row(
                        Modifier.fillMaxWidth().heightIn(min = 60.dp).padding(vertical = 10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        Dot(plug.color)
                        // The status sits under the name, so long names and statuses both fit.
                        Column(Modifier.weight(1f)) {
                            Text(plug.device, fontSize = 15.sp, fontWeight = FontWeight.Bold, color = Palette.Ink)
                            Text(
                                buildAnnotatedString {
                                    if (plug.note.isNotBlank()) {
                                        withStyle(SpanStyle(fontStyle = FontStyle.Italic)) {
                                            append(plug.note)
                                        }
                                        append(" ")
                                    }
                                    append("(${plug.delay}s reboot interval)")
                                },
                                fontSize = 12.sp, color = Palette.Muted,
                            )
                            if (plug.status.isNotEmpty()) {
                                Text(
                                    plug.status, fontSize = 13.sp,
                                    fontWeight = FontWeight.SemiBold, color = plug.color,
                                )
                            }
                        }
                        if (plug.hasPlug) {
                            OutlinedButton(
                                onClick = { onReboot(plug.key) },
                                enabled = plug.canReboot,
                                contentPadding = PaddingValues(horizontal = 12.dp),
                                modifier = Modifier
                                    .height(32.dp)
                                    .semantics { contentDescription = "Reboot ${plug.device}" },
                            ) { Text("Reboot", fontSize = 12.sp) }
                        }
                    }
                }
            }

            state.cameras?.let { CameraPanel(it, onRefreshCameras) }

            if (state.history.isNotEmpty()) {
                Panel(corner = 14, vertical = 10) {
                    Text("Recent runs", fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = Palette.Ink)
                    state.history.forEach { run ->
                        Row(
                            Modifier.padding(top = 8.dp),
                            horizontalArrangement = Arrangement.spacedBy(10.dp),
                        ) {
                            Dot(run.color, Modifier.padding(top = 4.dp))
                            Column {
                                Text(run.title, fontSize = 11.sp, color = Palette.Muted)
                                Text(run.message, fontSize = 12.sp, color = Palette.Ink)
                            }
                        }
                    }
                }
            }
            Box(Modifier.size(4.dp))
        }

        Column(Modifier.padding(horizontal = 12.dp, vertical = 6.dp)) {
            Button(
                onClick = if (state.running) onProgress else onCheck,
                modifier = Modifier.fillMaxWidth().heightIn(min = 44.dp),
                shape = RoundedCornerShape(14.dp),
            ) {
                Text(
                    if (state.running) "Show run in progress" else "Check band now",
                    fontSize = 15.sp, fontWeight = FontWeight.Bold,
                )
            }
            // On a short, sideways screen the room is better spent on the content.
            if (LocalConfiguration.current.screenHeightDp >= 500) {
                Text(
                    "Reboots only if n41 is missing", fontSize = 11.sp, color = Palette.Muted,
                    textAlign = TextAlign.Center,
                    modifier = Modifier.fillMaxWidth().padding(top = 2.dp),
                )
            }
        }
    }
}

@Composable
private fun CameraPanel(section: CameraSection, onRefresh: () -> Unit) {
    Panel(corner = 14, vertical = 2) {
        Row(
            Modifier.fillMaxWidth().padding(top = 8.dp, bottom = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(Modifier.weight(1f)) {
                Text("Cameras", fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = Palette.Ink)
                Text(section.summary, fontSize = 11.sp, color = Palette.Muted)
            }
            OutlinedButton(
                onClick = onRefresh,
                enabled = !section.checking,
                contentPadding = PaddingValues(horizontal = 14.dp),
                modifier = Modifier
                    .height(34.dp)
                    .semantics { contentDescription = "Refresh cameras" },
            ) { Text(if (section.checking) "Checking..." else "Refresh", fontSize = 12.sp) }
        }
        section.rows.forEach { camera ->
            HorizontalDivider(color = Palette.Divider)
            Row(
                Modifier.fillMaxWidth().heightIn(min = 52.dp).padding(vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Dot(camera.color)
                Column(Modifier.weight(1f)) {
                    Text(camera.name, fontSize = 15.sp, fontWeight = FontWeight.Bold, color = Palette.Ink)
                    if (camera.detail.isNotEmpty()) {
                        Text(camera.detail, fontSize = 11.sp, color = Palette.Muted)
                    }
                }
                Text(
                    camera.status, fontSize = 12.sp,
                    fontWeight = FontWeight.SemiBold, color = camera.color,
                )
            }
        }
    }
}

@Composable
private fun MetricRow(items: List<Pair<Metric, Double?>>) {
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        items.forEach { (metric, value) -> MetricTile(metric, value, Modifier.weight(1f)) }
    }
}

@Composable
private fun BandCard(reading: BandReading, onRefresh: () -> Unit) {
    val known = !reading.checking && reading.error == null
    val colors = when {
        !known -> listOf(Palette.CardHigh, Palette.Card)
        reading.good -> listOf(Palette.HeroGoodTop, Palette.HeroGoodBottom)
        else -> listOf(Palette.HeroWarnTop, Palette.HeroWarnBottom)
    }
    val accent = when {
        !known -> Palette.Muted
        reading.good -> Palette.TealDeep
        else -> Palette.Warn
    }
    Column(
        Modifier
            .fillMaxWidth()
            .background(Brush.verticalGradient(colors), RoundedCornerShape(16.dp))
            .padding(start = 14.dp, end = 4.dp, bottom = 8.dp),
    ) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text(
                "T-Mobile 5G band now", fontSize = 12.sp, fontWeight = FontWeight.Medium,
                color = Palette.Ink, modifier = Modifier.weight(1f),
            )
            TextButton(onClick = onRefresh, enabled = !reading.checking) {
                Text("Refresh", fontSize = 12.sp, color = accent, fontWeight = FontWeight.SemiBold)
            }
        }
        val headline = when {
            reading.checking && reading.bands.isEmpty() -> "..."
            reading.error != null -> "No answer"
            reading.bands.isEmpty() -> "No 5G"
            else -> reading.bands.joinToString(" + ")
        }
        Row(Modifier.fillMaxWidth().padding(end = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(
                headline, color = Color.White, fontWeight = FontWeight.Bold,
                fontSize = if (headline.length > 5) 24.sp else 36.sp,
                modifier = Modifier.weight(1f),
            )
            if (reading.error == null) {
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    SignalBars(reading.bars, accent)
                    Text(
                        reading.bars?.let { "$it of 5 bars" } ?: "Bars unknown",
                        fontSize = 11.sp, color = Palette.Ink,
                    )
                }
            }
        }
        if (known && !reading.good) {
            Pill("n41 is missing", ink = accent, background = Color.Black.copy(alpha = 0.28f))
        }
        Row(
            Modifier.fillMaxWidth().padding(top = 6.dp, end = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            if (known && reading.uptime != null) {
                Text(
                    "Gateway up for ${reading.uptime}", fontSize = 13.sp,
                    fontWeight = FontWeight.SemiBold, color = Palette.Ink,
                    modifier = Modifier.weight(1f),
                )
            }
            Text(
                reading.error ?: if (reading.checking) "Asking the gateway" else "Checked at ${reading.at}",
                fontSize = 11.sp, color = Palette.Ink.copy(alpha = 0.8f),
            )
        }
    }
}

@Composable
fun Dot(color: Color, modifier: Modifier = Modifier) {
    Box(modifier.size(10.dp).background(color, CircleShape))
}

@Composable
fun Panel(
    color: Color = Palette.Card,
    corner: Int = 20,
    vertical: Int = 16,
    content: @Composable ColumnScope.() -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .background(color, RoundedCornerShape(corner.dp))
            .padding(horizontal = if (vertical < 16) 14.dp else 18.dp, vertical = vertical.dp),
        content = content,
    )
}

@Composable
fun Pill(label: String, ink: Color = Palette.TealDeep, background: Color = Palette.TealSoft) {
    Text(
        label, fontSize = 11.sp, fontWeight = FontWeight.SemiBold, color = ink,
        modifier = Modifier
            .background(background, RoundedCornerShape(10.dp))
            .padding(horizontal = 9.dp, vertical = 3.dp),
    )
}
