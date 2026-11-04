package com.ustas.words

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.content.pm.PackageManager
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import com.ustas.words.localserver.EmbeddedGameServer
import com.ustas.words.localserver.EmbeddedServerState
import com.ustas.words.localserver.EmbeddedServerStatus
import java.net.Inet4Address
import java.net.NetworkInterface
import java.util.Collections
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow

private const val ACTION_START_LOCAL_SERVER = "com.ustas.words.START_LOCAL_SERVER"
private const val LOCAL_SERVER_CHANNEL_ID = "local_server"
private const val LOCAL_SERVER_NOTIFICATION_ID = 1001
private const val NOTIFICATION_REQUEST_CODE = 0
private const val NO_FOREGROUND_SERVICE_TYPE = 0
private val WIFI_INTERFACE_PREFIXES = listOf("wlan", "ap", "swlan")

class LocalServerService : Service() {
    private lateinit var server: EmbeddedGameServer
    private var runtimeStarted = false
    private var destroyed = false

    override fun onCreate() {
        super.onCreate()
        server = EmbeddedGameServer(this, ::onServerState)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                LOCAL_SERVER_CHANNEL_ID,
                getString(R.string.local_server_notification_channel),
                NotificationManager.IMPORTANCE_LOW
            ).apply {
                setSound(null, null)
                enableVibration(false)
                setShowBadge(false)
            }
            getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action != ACTION_START_LOCAL_SERVER || !mutableState.value.enabled) {
            stopSelf()
            return START_NOT_STICKY
        }
        if (runtimeStarted) return START_NOT_STICKY
        try {
            ServiceCompat.startForeground(
                this,
                LOCAL_SERVER_NOTIFICATION_ID,
                notification(mutableState.value),
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                    ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE
                } else NO_FOREGROUND_SERVICE_TYPE
            )
            runtimeStarted = true
            server.start(BuildConfig.VERSION_NAME)
        } catch (error: Exception) {
            mutableState.value = LocalServerHostState(
                enabled = true,
                error = error.message ?: error.javaClass.simpleName
            )
            stopSelf()
        }
        return START_NOT_STICKY
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onDestroy() {
        destroyed = true
        val current = mutableState.value
        if (current.error == null) {
            mutableState.value = if (runtimeStarted) {
                current.copy(enabled = false, starting = false, stopping = true)
            } else LocalServerHostState()
        }
        server.stop()
        ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE)
        super.onDestroy()
    }

    private fun onServerState(next: EmbeddedServerState) {
        if (destroyed && next.status != EmbeddedServerStatus.Off && next.status != EmbeddedServerStatus.Failed) return
        if (next.status == EmbeddedServerStatus.Off) {
            runtimeStarted = false
            mutableState.value = LocalServerHostState()
            ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE)
            stopSelf()
            return
        }
        if (next.status == EmbeddedServerStatus.Failed) {
            runtimeStarted = false
            mutableState.value = LocalServerHostState(enabled = true, error = next.error)
            ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE)
            stopSelf()
            return
        }
        val current = mutableState.value
        mutableState.value = current.copy(
            starting = next.status == EmbeddedServerStatus.Starting,
            stopping = next.status == EmbeddedServerStatus.Stopping,
            port = next.port,
            clientCount = next.clientCount,
            error = next.error,
            addresses = if (next.status == EmbeddedServerStatus.Running) wifiAddresses() else emptyList()
        )
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU ||
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED
        ) {
            getSystemService(NotificationManager::class.java).notify(
                LOCAL_SERVER_NOTIFICATION_ID,
                notification(mutableState.value)
            )
        }
    }

    private fun notification(state: LocalServerHostState): Notification {
        val intent = Intent(this, MainActivity::class.java).apply {
            addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
        }
        val pendingIntent = PendingIntent.getActivity(
            this,
            NOTIFICATION_REQUEST_CODE,
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val text = if (state.port == null) {
            getString(R.string.local_server_starting)
        } else {
            val address = state.addresses.firstOrNull() ?: LOCAL_SERVER_LOOPBACK
            getString(R.string.local_server_address, address, state.port) + "\n" +
                getString(R.string.local_server_clients, state.clientCount)
        }
        return NotificationCompat.Builder(this, LOCAL_SERVER_CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_local_server_notification)
            .setColor(getColor(R.color.local_server_notification_accent))
            .setContentTitle(getString(R.string.local_server_notification_title))
            .setContentText(text.replace('\n', ' '))
            .setStyle(NotificationCompat.BigTextStyle().bigText(text))
            .setContentIntent(pendingIntent)
            .setCategory(NotificationCompat.CATEGORY_SERVICE)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .setForegroundServiceBehavior(NotificationCompat.FOREGROUND_SERVICE_IMMEDIATE)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setSilent(true)
            .setShowWhen(false)
            .build()
    }

    @Suppress("DEPRECATION")
    private fun wifiAddresses(): List<String> {
        val manager = getSystemService(ConnectivityManager::class.java)
        val networkAddresses = manager.allNetworks.flatMap { network ->
            val capabilities = manager.getNetworkCapabilities(network)
            if (capabilities?.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) == true) {
                manager.getLinkProperties(network)?.linkAddresses.orEmpty().map { it.address }
            } else emptyList()
        }
        val interfaces = try {
            Collections.list(NetworkInterface.getNetworkInterfaces()).filter { network ->
                network.isUp && WIFI_INTERFACE_PREFIXES.any { network.name.startsWith(it) }
            }.flatMap { Collections.list(it.inetAddresses) }
        } catch (_: java.net.SocketException) {
            emptyList()
        }
        return (networkAddresses + interfaces)
            .filterIsInstance<Inet4Address>()
            .filterNot { it.isLoopbackAddress || it.isLinkLocalAddress }
            .mapNotNull { it.hostAddress }
            .distinct()
            .sorted()
    }

    companion object {
        private val mutableState = MutableStateFlow(LocalServerHostState())
        internal val states = mutableState.asStateFlow()

        internal fun setEnabled(context: Context, enabled: Boolean) {
            val current = mutableState.value
            if (current.stopping || current.enabled == enabled) return
            val intent = Intent(context, LocalServerService::class.java)
            if (enabled) {
                mutableState.value = LocalServerHostState(enabled = true, starting = true)
                try {
                    ContextCompat.startForegroundService(context, intent.setAction(ACTION_START_LOCAL_SERVER))
                } catch (error: Exception) {
                    mutableState.value = LocalServerHostState(
                        enabled = true,
                        error = error.message ?: error.javaClass.simpleName
                    )
                }
            } else {
                mutableState.value = current.copy(enabled = false, starting = false, stopping = true)
                if (!context.stopService(intent)) mutableState.value = LocalServerHostState()
            }
        }
    }
}
