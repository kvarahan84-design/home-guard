package com.bandwatcher.app

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlin.math.roundToInt

enum class Quality(val label: String, val color: Color) {
    Excellent("Excellent", Palette.Excellent),
    Good("Good", Palette.Good),
    Fair("Fair", Palette.Fair),
    Poor("Poor", Palette.Poor),
}

/**
 * One measurement. [floor] and [ceiling] set the ends of its meter; [excellent], [good]
 * and [fair] are the lowest values earning each rating.
 *
 * [excellent] follows the "ideally higher than" value the T-Mobile app gives for each
 * reading. The [good] and [fair] limits are estimates: the T-Mobile app does not show
 * where its ratings change. None of these are limits set by the gateway.
 */
enum class Metric(
    val title: String,
    val unit: String,
    val meaning: String,
    val floor: Double,
    val ceiling: Double,
    private val excellent: Double,
    private val good: Double,
    private val fair: Double,
) {
    RSRP("RSRP", "dBm", "Signal strength", -125.0, -65.0, -80.0, -90.0, -100.0),
    SINR("SINR", "dB", "Signal vs noise", -5.0, 35.0, 20.0, 13.0, 0.0),
    RSRQ("RSRQ", "dB", "Signal quality", -22.0, -5.0, -10.0, -15.0, -20.0),
    RSSI("RSSI", "dBm", "Total received", -110.0, -45.0, -75.0, -85.0, -95.0);

    fun quality(value: Double): Quality = when {
        value >= excellent -> Quality.Excellent
        value >= good -> Quality.Good
        value >= fair -> Quality.Fair
        else -> Quality.Poor
    }

    /** How full the meter is, between 0 and 1. */
    fun fill(value: Double): Float =
        ((value - floor) / (ceiling - floor)).coerceIn(0.0, 1.0).toFloat()
}

fun numberText(value: Double): String =
    if (value % 1.0 == 0.0) value.roundToInt().toString() else value.toString()

/** The familiar rising connection bars, 0 to 5. */
@Composable
fun SignalBars(bars: Int?, color: Color, modifier: Modifier = Modifier) {
    val lit = (bars ?: 0).coerceIn(0, 5)
    val description = if (bars == null) "Signal bars unknown" else "$lit of 5 signal bars"
    Canvas(modifier.size(width = 52.dp, height = 34.dp).semantics { contentDescription = description }) {
        val gap = size.width * 0.07f
        val width = (size.width - gap * 4) / 5
        repeat(5) { index ->
            val height = size.height * (0.28f + 0.18f * index)
            drawRoundRect(
                color = if (index < lit) color else color.copy(alpha = 0.18f),
                topLeft = Offset(index * (width + gap), size.height - height),
                size = Size(width, height),
                cornerRadius = CornerRadius(width / 3, width / 3),
            )
        }
    }
}

@Composable
fun MetricTile(metric: Metric, value: Double?, modifier: Modifier = Modifier) {
    val quality = value?.let(metric::quality)
    Column(
        modifier
            .background(Palette.Card, RoundedCornerShape(14.dp))
            .padding(horizontal = 12.dp, vertical = 8.dp),
        verticalArrangement = Arrangement.spacedBy(3.dp),
    ) {
        Text("${metric.title} · ${metric.meaning}", fontSize = 10.sp, color = Palette.Muted, maxLines = 1)
        Row(horizontalArrangement = Arrangement.spacedBy(3.dp)) {
            Text(
                value?.let(::numberText) ?: "-", fontSize = 18.sp,
                fontWeight = FontWeight.Bold, color = Palette.Ink,
                modifier = Modifier.alignByBaseline(),
            )
            Text(metric.unit, fontSize = 10.sp, color = Palette.Muted, modifier = Modifier.alignByBaseline())
            Text(
                quality?.label ?: "Not reported", fontSize = 11.sp, maxLines = 1,
                fontWeight = FontWeight.SemiBold, color = quality?.color ?: Palette.Muted,
                textAlign = TextAlign.End, modifier = Modifier.weight(1f).alignByBaseline(),
            )
        }
        Meter(
            fill = value?.let(metric::fill) ?: 0f,
            color = quality?.color ?: Palette.Muted,
            height = 4,
        )
    }
}

@Composable
fun Meter(fill: Float, color: Color, height: Int = 7) {
    Box(
        Modifier
            .fillMaxWidth()
            .height(height.dp)
            .background(Palette.CardHigh, RoundedCornerShape(4.dp)),
    ) {
        if (fill > 0f) {
            Box(
                Modifier
                    .fillMaxHeight()
                    .fillMaxWidth(fill)
                    .background(color, RoundedCornerShape(4.dp)),
            )
        }
    }
}

fun uptimeText(seconds: Long): String {
    val days = seconds / 86400
    val hours = seconds % 86400 / 3600
    val minutes = seconds % 3600 / 60
    return when {
        days > 0 -> "$days d $hours h"
        hours > 0 -> "$hours h $minutes min"
        else -> "$minutes min"
    }
}
