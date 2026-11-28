package com.bandwatcher.app

import android.app.TimePickerDialog
import android.content.Context
import android.text.format.DateFormat
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.Saver
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.util.Calendar

private val settingsSaver = Saver<Settings, String>(
    save = { it.toJson() },
    restore = { Settings.fromJson(it) },
)

/** What the device allows, read by the activity. */
data class Allowances(val alarms: Boolean, val batteryUnrestricted: Boolean, val notifications: Boolean)

@Composable
fun SettingsScreen(
    initial: Settings,
    found: List<FoundPlug>,
    email: String?,
    searching: Boolean,
    searchMessage: String?,
    allowances: Allowances,
    onBack: () -> Unit,
    onSave: (Settings) -> Unit,
    onSignIn: () -> Unit,
    onSignOut: () -> Unit,
    onFind: (simulate: Boolean) -> Unit,
    onBatterySettings: () -> Unit,
    onAlarmSettings: () -> Unit,
    onNotificationSettings: () -> Unit,
    foundCameras: List<FoundCamera>,
    findingCameras: Boolean,
    cameraMessage: String?,
    onFindCameras: (simulate: Boolean) -> Unit,
) {
    var draft by rememberSaveable(stateSaver = settingsSaver) { mutableStateOf(initial) }
    var confirmDiscard by rememberSaveable { mutableStateOf(false) }
    val context = LocalContext.current
    val leave = { if (draft == initial) onBack() else confirmDiscard = true }
    BackHandler(onBack = leave)
    // A search while this page is open may bring new plug names.
    LaunchedEffect(found) { draft = draft.withNames(found) }

    if (confirmDiscard) {
        AlertDialog(
            onDismissRequest = { confirmDiscard = false },
            title = { Text("Discard changes?") },
            text = { Text("Your changes have not been saved.") },
            confirmButton = { TextButton(onClick = onBack) { Text("Discard") } },
            dismissButton = { TextButton(onClick = { confirmDiscard = false }) { Text("Keep editing") } },
        )
    }

    // Save stays in the top bar, in reach wherever the page is scrolled to.
    val save: @Composable () -> Unit = {
        Button(onClick = { onSave(draft) }, enabled = draft.valid) {
            Text("Save", fontWeight = FontWeight.Bold)
        }
    }

    Screen("Settings", leave, action = save) {
        if (!draft.valid) {
            Text("Fix the values marked in red to save.", fontSize = 13.sp, color = Palette.Bad)
        }
        Panel {
            SettingRow("Run automatically every day") {
                Switch(checked = draft.daily, onCheckedChange = { draft = draft.copy(daily = it) })
            }
            HorizontalDivider(color = Palette.Divider)
            SettingRow("Check time") {
                OutlinedButton(onClick = {
                    TimePickerDialog(
                        context,
                        { _, h, m -> draft = draft.copy(hour = h, minute = m) },
                        draft.hour, draft.minute, DateFormat.is24HourFormat(context),
                    ).show()
                }) { Text(timeText(context, draft.hour, draft.minute)) }
            }
            HorizontalDivider(color = Palette.Divider)
            SettingRow("Retry if still not n41") {
                Switch(
                    checked = draft.retriesOn,
                    onCheckedChange = { draft = draft.copy(retries = if (it) "1" else "0") },
                    modifier = Modifier.semantics { contentDescription = "Retry if still not n41" },
                )
            }
            if (draft.retriesOn) {
                NumberRow(
                    "Number of retries", "1 to $MAX_RETRIES", draft.retries, draft.retriesValid,
                ) { draft = draft.copy(retries = it) }
            }
            HorizontalDivider(color = Palette.Divider)
            NumberRow(
                "Wait after reboot (minutes)",
                "Then check the band ($MIN_RECHECK to $MAX_RECHECK)",
                draft.recheckMinutes, draft.recheckValid,
            ) { draft = draft.copy(recheckMinutes = it) }
        }

        Panel {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("TP-Link account", fontSize = 15.sp, color = Palette.Ink)
                    Text(email ?: "Not signed in", fontSize = 12.sp, color = Palette.Muted)
                }
                OutlinedButton(onClick = if (email == null) onSignIn else onSignOut) {
                    Text(if (email == null) "Sign in" else "Sign out")
                }
            }
            OutlinedButton(
                onClick = { onFind(draft.simulate) }, enabled = !searching,
                modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
            ) { Text(if (searching) "Searching..." else "Find plugs") }
            searchMessage?.let { Text(it, fontSize = 12.sp, color = Palette.Muted) }
            // Say what was found and where it went, or a search seems to do nothing.
            Text(
                if (found.isEmpty()) "No plugs found yet."
                else "${found.size} plugs found. Add them under Devices to reboot.",
                fontSize = 13.sp, color = Palette.Ink,
            )
        }

        DeviceList(draft.devices, found) { draft = draft.copy(devices = it) }

        CameraList(
            draft.cameras, foundCameras, findingCameras, cameraMessage,
            onFind = { onFindCameras(draft.simulate) },
        ) { draft = draft.copy(cameras = it) }

        // Only what still needs doing is shown, each with the button that does it.
        Panel {
            Heading("Needed for the daily run")
            if (allowances.alarms && allowances.batteryUnrestricted && allowances.notifications) {
                Text(
                    "All set: alarms, battery and notifications are allowed.",
                    fontSize = 13.sp, color = Palette.Excellent,
                    modifier = Modifier.padding(top = 6.dp),
                )
            }
            if (!allowances.alarms) {
                Missing("Alarms are off, so the daily run cannot start.", "Allow alarms", onAlarmSettings)
            }
            if (!allowances.batteryUnrestricted) {
                Missing(
                    "Android may delay or stop the run to save battery.",
                    "Allow unrestricted battery", onBatterySettings,
                )
            }
            if (!allowances.notifications) {
                Missing(
                    "You will not be told how a run went.",
                    "Turn on notifications", onNotificationSettings,
                )
            }
        }

        // Only the automated tests turn test mode on; this is the way out of it.
        if (draft.testing) {
            TextButton(
                onClick = { draft = draft.copy(testBand = "real", simulate = false) },
                modifier = Modifier.fillMaxWidth(),
            ) { Text("Turn off test mode") }
        }
    }
}

fun timeText(context: Context, hour: Int, minute: Int): String {
    val time = Calendar.getInstance().apply {
        set(Calendar.HOUR_OF_DAY, hour)
        set(Calendar.MINUTE, minute)
    }
    return DateFormat.getTimeFormat(context).format(time.time)
}

@Composable
private fun Heading(text: String) {
    Text(text, fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = Palette.Ink)
}

@Composable
private fun SettingRow(label: String, control: @Composable () -> Unit) {
    Row(
        Modifier.fillMaxWidth().heightIn(min = 56.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(label, fontSize = 15.sp, color = Palette.Ink, modifier = Modifier.weight(1f))
        control()
    }
}

@Composable
private fun NumberRow(
    label: String,
    range: String,
    value: String,
    valid: Boolean,
    onChange: (String) -> Unit,
) {
    Row(
        Modifier.fillMaxWidth().padding(vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(label, fontSize = 15.sp, color = Palette.Ink)
            Text(range, fontSize = 12.sp, color = if (valid) Palette.Muted else Palette.Bad)
        }
        // A small box: these hold one or two digits.
        BasicTextField(
            value = value,
            onValueChange = { text -> onChange(text.filter(Char::isDigit).take(2)) },
            singleLine = true,
            textStyle = TextStyle(fontSize = 15.sp, color = Palette.Ink, textAlign = TextAlign.Center),
            cursorBrush = SolidColor(Palette.Teal),
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
            modifier = Modifier.padding(start = 12.dp).width(48.dp),
            decorationBox = { field ->
                Box(
                    Modifier
                        .height(34.dp)
                        .border(1.dp, if (valid) Palette.Muted else Palette.Bad, RoundedCornerShape(8.dp)),
                    contentAlignment = Alignment.Center,
                ) { field() }
            },
        )
    }
}

@Composable
private fun Missing(problem: String, button: String, onClick: () -> Unit) {
    Text(problem, fontSize = 13.sp, color = Palette.Warn, modifier = Modifier.padding(top = 10.dp))
    OutlinedButton(onClick = onClick, modifier = Modifier.fillMaxWidth().padding(top = 4.dp)) {
        Text(button)
    }
}
