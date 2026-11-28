package com.bandwatcher.app

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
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
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** The camera list in Settings: find, add, rename and remove. */
@Composable
fun CameraList(
    cameras: List<Camera>,
    found: List<FoundCamera>,
    searching: Boolean,
    searchMessage: String?,
    onFind: () -> Unit,
    onChange: (List<Camera>) -> Unit,
) {
    var editing by remember { mutableStateOf<Camera?>(null) }
    var removing by remember { mutableStateOf<Camera?>(null) }
    val unused = found.filter { answer -> cameras.none { it.cameraId == answer.id } }

    removing?.let { camera ->
        AlertDialog(
            onDismissRequest = { removing = null },
            title = { Text("Remove ${camera.name}?") },
            text = { Text("The app will no longer check it. The camera itself is not changed.") },
            confirmButton = {
                TextButton(onClick = {
                    onChange(cameras.filterNot { it.key == camera.key })
                    removing = null
                }) { Text("Yes, remove", color = Palette.Bad) }
            },
            dismissButton = { TextButton(onClick = { removing = null }) { Text("Cancel") } },
        )
    }

    Panel {
        Text("Cameras", fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = Palette.Ink)
        Text(
            "The app checks that they are on your network. It never switches or changes them.",
            fontSize = 12.sp, color = Palette.Muted, modifier = Modifier.padding(vertical = 6.dp),
        )
        // Cameras not found yet go last, as on the dashboard.
        cameras.sortedBy { it.cameraId.isEmpty() }.forEach { camera ->
            HorizontalDivider(color = Palette.Divider)
            Row(
                Modifier.fillMaxWidth().heightIn(min = 60.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(
                    Modifier.weight(1f).clickable { editing = camera }.padding(vertical = 8.dp),
                ) {
                    Text(camera.name, fontSize = 16.sp, fontWeight = FontWeight.Bold, color = Palette.Ink)
                    Text(
                        if (camera.cameraId.isEmpty()) "Not found yet" else camera.host,
                        fontSize = 12.sp, color = Palette.Muted,
                    )
                }
                TextButton(
                    onClick = { removing = camera },
                    modifier = Modifier.semantics { contentDescription = "Remove ${camera.name}" },
                ) { Text("Remove", fontSize = 13.sp, color = Palette.Bad) }
            }
        }
        // Cameras that answered and are not in the list yet.
        unused.forEach { answer ->
            HorizontalDivider(color = Palette.Divider)
            Row(
                Modifier.fillMaxWidth().heightIn(min = 52.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(Modifier.weight(1f)) {
                    Text("New camera", fontSize = 14.sp, color = Palette.Teal)
                    Text(answer.host, fontSize = 12.sp, color = Palette.Muted)
                }
                TextButton(
                    onClick = { editing = Camera(name = "", cameraId = answer.id, host = answer.host) },
                    modifier = Modifier.semantics { contentDescription = "Add ${answer.host}" },
                ) { Text("Add", fontWeight = FontWeight.SemiBold) }
            }
        }
        OutlinedButton(
            onClick = onFind, enabled = !searching,
            modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
        ) { Text(if (searching) "Searching..." else "Find cameras") }
        searchMessage?.let { Text(it, fontSize = 12.sp, color = Palette.Muted) }
        TextButton(
            onClick = { editing = Camera(name = "") },
            modifier = Modifier.fillMaxWidth(),
        ) { Text("Add a camera that is offline") }
    }

    editing?.let { camera ->
        val exists = cameras.any { it.key == camera.key }
        // Its own camera stays on offer even when it did not answer the last search.
        val own = camera.takeIf { it.cameraId.isNotEmpty() }
            ?.let { FoundCamera(it.cameraId, it.host) }
        val choices = (listOfNotNull(own) + found)
            .distinctBy { it.id }
            .filter { answer -> cameras.none { it.key != camera.key && it.cameraId == answer.id } }
        CameraEditor(
            camera = camera,
            isNew = !exists,
            choices = choices,
            onDismiss = { editing = null },
            onSave = { saved ->
                onChange(
                    if (exists) cameras.map { if (it.key == saved.key) saved else it }
                    else cameras + saved,
                )
                editing = null
            },
        )
    }
}

@Composable
private fun CameraEditor(
    camera: Camera,
    isNew: Boolean,
    choices: List<FoundCamera>,
    onDismiss: () -> Unit,
    onSave: (Camera) -> Unit,
) {
    var name by remember(camera.key) { mutableStateOf(camera.name) }
    var chosen by remember(camera.key) { mutableStateOf(camera.cameraId) }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(if (isNew) "Add camera" else "Edit camera") },
        text = {
            Column(
                Modifier.verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                OutlinedTextField(
                    value = name, onValueChange = { name = it.take(40) },
                    label = { Text("Camera name") }, singleLine = true,
                )
                Text("Which camera", fontWeight = FontWeight.SemiBold)
                (choices.map { it.id to it.host } + ("" to "Not found yet")).forEach { (id, label) ->
                    Row(
                        Modifier.fillMaxWidth().clickable { chosen = id },
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        RadioButton(selected = chosen == id, onClick = { chosen = id })
                        Text(label)
                    }
                }
            }
        },
        confirmButton = {
            TextButton(
                enabled = name.isNotBlank(),
                onClick = {
                    val answer = choices.find { it.id == chosen }
                    onSave(
                        camera.copy(
                            name = name.trim(), cameraId = chosen, host = answer?.host.orEmpty(),
                        ),
                    )
                },
            ) { Text("Done") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}
