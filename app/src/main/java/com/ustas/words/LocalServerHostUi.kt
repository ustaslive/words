package com.ustas.words

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.material3.Checkbox
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat

private val LOCAL_SERVER_STATUS_SPACING = 4.dp
private const val NOTIFICATION_PREFS = "local_server_notifications"
private const val KEY_NOTIFICATION_REQUESTED = "permission_requested"

@Composable
internal fun rememberLocalServerHost(): LocalServerHost {
    val context = LocalContext.current.applicationContext
    val observedState = LocalServerService.states.collectAsState()
    return remember(context, observedState) {
        object : LocalServerHost {
            override val state: LocalServerHostState get() = observedState.value
            override fun setEnabled(enabled: Boolean) {
                LocalServerService.setEnabled(context, enabled)
            }
        }
    }
}

@Composable
internal fun LocalServerHostSettings(host: LocalServerHost, onEnabledChange: (Boolean) -> Unit) {
    val state = host.state
    val context = LocalContext.current
    val preferences = remember(context) {
        context.getSharedPreferences(NOTIFICATION_PREFS, Context.MODE_PRIVATE)
    }
    var startAfterPermission by remember { mutableStateOf(false) }
    val permissionLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {
        if (startAfterPermission) {
            startAfterPermission = false
            onEnabledChange(true)
        }
    }
    Column(verticalArrangement = Arrangement.spacedBy(LOCAL_SERVER_STATUS_SPACING)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Checkbox(
                checked = state.enabled,
                onCheckedChange = { enabled ->
                    val requestPermission = enabled &&
                        Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
                        ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED &&
                        !preferences.getBoolean(KEY_NOTIFICATION_REQUESTED, false)
                    if (requestPermission) {
                        startAfterPermission = true
                        preferences.edit().putBoolean(KEY_NOTIFICATION_REQUESTED, true).apply()
                        permissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
                    } else {
                        onEnabledChange(enabled)
                    }
                },
                enabled = !state.stopping
            )
            Text(stringResource(R.string.local_server_host))
        }
        if (state.enabled || state.stopping) {
            val status = when {
                state.error != null -> stringResource(R.string.local_server_failed, state.error)
                state.stopping -> stringResource(R.string.local_server_stopping)
                state.starting -> stringResource(R.string.local_server_starting)
                state.port != null -> stringResource(R.string.local_server_running)
                else -> stringResource(R.string.local_server_stopped)
            }
            Text(status, color = if (state.error != null) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurface)
            if (state.port != null && !state.stopping) {
                Text(stringResource(R.string.local_server_connect_instruction))
                if (state.addresses.isEmpty()) {
                    Text(stringResource(R.string.local_server_no_wifi))
                } else {
                    for (address in state.addresses) {
                        Text(stringResource(R.string.local_server_address, address, state.port))
                    }
                }
                Text(stringResource(R.string.local_server_clients, state.clientCount))
            }
            Text(stringResource(R.string.local_server_lifetime))
            if (!NotificationManagerCompat.from(context).areNotificationsEnabled()) {
                Text(stringResource(R.string.local_server_notifications_disabled))
            }
        }
    }
}
