package com.ustas.words

internal const val LOCAL_SERVER_LOOPBACK = "127.0.0.1"

internal data class LocalServerHostState(
    val enabled: Boolean = false,
    val starting: Boolean = false,
    val stopping: Boolean = false,
    val port: Int? = null,
    val addresses: List<String> = emptyList(),
    val clientCount: Int = 0,
    val error: String? = null
)

internal interface LocalServerHost {
    val state: LocalServerHostState
    fun setEnabled(enabled: Boolean)
}

internal fun resolveNetServerUrl(
    remoteUrl: String,
    localServer: LocalServerHostState
): String? {
    if (!localServer.enabled) return remoteUrl
    val port = localServer.port ?: return null
    if (localServer.starting || localServer.stopping || localServer.error != null) return null
    return "ws://$LOCAL_SERVER_LOOPBACK:$port/ws"
}
