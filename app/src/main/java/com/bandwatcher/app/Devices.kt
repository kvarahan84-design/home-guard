package com.bandwatcher.app

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** The configurable device list: add, edit and remove. */
@Composable
fun DeviceList(devices: List<Device>, found: List<FoundPlug>, onChange: (List<Device>) -> Unit) {
    var editing by remember { mutableStateOf<Device?>(null) }
    var removing by remember { mutableStateOf<Device?>(null) }

    removing?.let { device ->
        AlertDialog(
            onDismissRequest = { removing = null },
            title = { Text("Remove ${device.title}?") },
            text = { Text("The app will no longer reboot it. The plug itself is not changed.") },
            confirmButton = {
                TextButton(onClick = {
                    onChange(devices.filterNot { it.key == device.key })
                    removing = null
                }) { Text("Yes, remove", color = Danger) }
            },
            dismissButton = { TextButton(onClick = { removing = null }) { Text("Cancel") } },
        )
    }

    Panel {
        Text("Devices to reboot", fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = Palette.Ink)
        Text(
            "All plugs are switched off together, and each turns on after its own delay. " +
                if (devices.isEmpty()) "Add the plugs you want rebooted." else "Tap a device to edit it.",
            fontSize = 12.sp, color = Palette.Muted, modifier = Modifier.padding(vertical = 6.dp),
        )
        devices.forEach { device ->
            HorizontalDivider(color = Palette.Divider)
            Row(
                Modifier.fillMaxWidth().heightIn(min = 60.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(
                    Modifier.weight(1f).clickable { editing = device }.padding(vertical = 8.dp),
                ) {
                    val color = if (device.enabled) Palette.Ink else Palette.Muted
                    Text(device.title, fontSize = 16.sp, fontWeight = FontWeight.Bold, color = color)
                    Text(
                        if (device.enabled) device.details else "Not part of full reboots",
                        fontSize = 12.sp, color = Palette.Muted,
                    )
                }
                TextButton(
                    onClick = { removing = device },
                    modifier = Modifier.semantics { contentDescription = "Remove ${device.title}" },
                ) { Text("Remove", fontSize = 13.sp, color = Danger) }
            }
        }
        // Plugs that answered the last search and are not in the list yet.
        found.filter { plug -> devices.none { it.plugId == plug.id } }.forEach { plug ->
            HorizontalDivider(color = Palette.Divider)
            Row(
                Modifier.fillMaxWidth().heightIn(min = 52.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(Modifier.weight(1f)) {
                    Text(plug.name, fontSize = 15.sp, color = Palette.Ink)
                    Text("${plug.model} · not added", fontSize = 12.sp, color = Palette.Muted)
                }
                TextButton(
                    onClick = {
                        editing = Device(
                            name = "", delay = 60, plugId = plug.id, plugName = plug.name,
                            model = plug.model, host = plug.host,
                        )
                    },
                    modifier = Modifier.semantics { contentDescription = "Add ${plug.name}" },
                ) { Text("Add", fontWeight = FontWeight.SemiBold) }
            }
        }
        OutlinedButton(
            onClick = { editing = Device(name = "", delay = 60) },
            modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
        ) { Text("Add device") }
    }

    editing?.let { device ->
        val exists = devices.any { it.key == device.key }
        DeviceEditor(
            device = device,
            isNew = !exists,
            // A plug can belong to only one device.
            choices = found.filter { plug -> devices.none { it.key != device.key && it.plugId == plug.id } },
            onDismiss = { editing = null },
            onSave = { saved ->
                onChange(
                    if (exists) devices.map { if (it.key == saved.key) saved else it }
                    else devices + saved,
                )
                editing = null
            },
            onRemove = {
                editing = null
                removing = device // same confirmation as the button in the list
            },
        )
    }
}

private val Danger = Palette.Bad

@Composable
private fun DeviceEditor(
    device: Device,
    isNew: Boolean,
    choices: List<FoundPlug>,
    onDismiss: () -> Unit,
    onSave: (Device) -> Unit,
    onRemove: () -> Unit,
) {
    var name by remember(device.key) { mutableStateOf(device.name) }
    var delay by remember(device.key) { mutableStateOf(device.delay.toString()) }
    var enabled by remember(device.key) { mutableStateOf(device.enabled) }
    var plugId by remember(device.key) { mutableStateOf(device.plugId) }
    val seconds = delay.toIntOrNull()
    val delayOk = seconds != null && seconds in MIN_DELAY..MAX_DELAY

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(if (isNew) "Add device" else "Edit device") },
        text = {
            Column(
                Modifier.verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                // The plug comes first: it gives the device its name.
                Text("Kasa plug", fontWeight = FontWeight.SemiBold)
                if (choices.isEmpty()) {
                    Text(
                        if (device.plugId.isEmpty())
                            "No plugs to choose yet. Close this, then sign in or tap Find plugs."
                        else device.plugLabel,
                        fontSize = 13.sp, color = Palette.Muted,
                    )
                }
                choices.forEach { plug ->
                    Row(
                        Modifier.fillMaxWidth().clickable { plugId = plug.id },
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        RadioButton(selected = plugId == plug.id, onClick = { plugId = plug.id })
                        Text("${plug.name} (${plug.model})")
                    }
                }
                OutlinedTextField(
                    value = delay,
                    onValueChange = { text -> delay = text.filter(Char::isDigit).take(3) },
                    label = { Text("Turn back on after (seconds)") },
                    supportingText = { Text("$MIN_DELAY to $MAX_DELAY") },
                    isError = !delayOk, singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                )
                OutlinedTextField(
                    value = name, onValueChange = { name = it.take(40) },
                    label = { Text("What's plugged in (optional)") }, singleLine = true,
                )
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("Include in full reboots", Modifier.weight(1f))
                    Switch(checked = enabled, onCheckedChange = { enabled = it })
                }
                if (!isNew) {
                    TextButton(onClick = onRemove) { Text("Remove this device", color = Danger) }
                }
            }
        },
        confirmButton = {
            TextButton(
                // A chosen plug already has a name; without one a label is needed.
                enabled = (name.isNotBlank() || plugId.isNotEmpty()) && delayOk,
                onClick = {
                    val chosen = choices.find { it.id == plugId }
                    onSave(
                        device.copy(
                            name = name.trim(), delay = seconds!!, enabled = enabled,
                            plugId = chosen?.id ?: device.plugId,
                            plugName = chosen?.name ?: device.plugName,
                            model = chosen?.model ?: device.model,
                            host = chosen?.host ?: device.host,
                        ),
                    )
                },
            ) { Text("Done") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}
