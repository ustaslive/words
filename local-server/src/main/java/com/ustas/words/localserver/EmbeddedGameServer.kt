package com.ustas.words.localserver

import android.content.Context
import android.os.Handler
import android.os.Looper
import android.util.Log
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.util.concurrent.atomic.AtomicBoolean

private const val DEFAULT_LOCAL_SERVER_PORT = 9999
private const val SERVER_THREAD_NAME = "words-local-server"
private const val SERVER_LOG_TAG = "WordsLocalServer"

enum class EmbeddedServerStatus { Off, Starting, Running, Stopping, Failed }

data class EmbeddedServerState(
    val status: EmbeddedServerStatus = EmbeddedServerStatus.Off,
    val port: Int? = null,
    val clientCount: Int = 0,
    val error: String? = null
)

interface ServerCallbacks {
    fun isStopRequested(): Boolean
    fun onStarted(port: Int)
    fun onClientsChanged(count: Int)
}

class EmbeddedGameServer(
    context: Context,
    private val onStateChanged: (EmbeddedServerState) -> Unit
) {
    private val appContext = context.applicationContext
    private val handler = Handler(Looper.getMainLooper())
    private val stopRequested = AtomicBoolean(false)
    @Volatile private var module: PyObject? = null
    private var worker: Thread? = null
    private var state = EmbeddedServerState()

    fun start(version: String) {
        if (worker != null) return
        stopRequested.set(false)
        update(EmbeddedServerState(status = EmbeddedServerStatus.Starting))
        val callbacks = object : ServerCallbacks {
            override fun isStopRequested(): Boolean = stopRequested.get()

            override fun onStarted(port: Int) {
                handler.post {
                    if (!stopRequested.get()) {
                        update(state.copy(status = EmbeddedServerStatus.Running, port = port))
                    }
                }
            }

            override fun onClientsChanged(count: Int) {
                handler.post { update(state.copy(clientCount = count)) }
            }
        }
        worker = Thread({
            var failure: String? = null
            try {
                if (!Python.isStarted()) {
                    Python.start(AndroidPlatform(appContext))
                }
                val loadedModule = Python.getInstance().getModule("embedded_server")
                module = loadedModule
                if (!stopRequested.get()) {
                    loadedModule.callAttr("run_server", version, DEFAULT_LOCAL_SERVER_PORT, callbacks)
                }
            } catch (error: Exception) {
                Log.e(SERVER_LOG_TAG, "Local server failed", error)
                failure = error.message ?: error.javaClass.simpleName
            } finally {
                module = null
                val message = failure
                handler.post {
                    worker = null
                    update(
                        if (message == null) EmbeddedServerState()
                        else EmbeddedServerState(status = EmbeddedServerStatus.Failed, error = message)
                    )
                }
            }
        }, SERVER_THREAD_NAME).also { it.start() }
    }

    fun stop() {
        if (worker == null || stopRequested.getAndSet(true)) return
        update(state.copy(status = EmbeddedServerStatus.Stopping))
        try {
            module?.callAttr("stop_server")
        } catch (error: Exception) {
            Log.e(SERVER_LOG_TAG, "Could not request local server shutdown", error)
        }
    }

    private fun update(next: EmbeddedServerState) {
        state = next
        onStateChanged(next)
    }
}
