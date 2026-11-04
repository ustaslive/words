package com.ustas.words

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertFalse
import org.junit.Test

private const val REMOTE_URL = "ws://example.test:9999/ws"
private const val TEST_LOCAL_PORT = 43123

class LocalServerHostTest {
    @Test
    fun aNewApplicationSessionStartsWithoutHosting() {
        val state = LocalServerHostState()
        assertFalse(state.enabled)
        assertFalse(state.starting)
        assertNull(state.port)
    }

    @Test
    fun normalConnectionKeepsItsConfiguredAddress() {
        assertEquals(REMOTE_URL, resolveNetServerUrl(REMOTE_URL, LocalServerHostState()))
    }

    @Test
    fun hostConnectsToLoopbackUsingTheActualListeningPort() {
        val state = LocalServerHostState(enabled = true, port = TEST_LOCAL_PORT)
        assertEquals("ws://127.0.0.1:$TEST_LOCAL_PORT/ws", resolveNetServerUrl(REMOTE_URL, state))
    }

    @Test
    fun unavailableLocalHostNeverFallsBackToTheRemoteServer() {
        val states = listOf(
            LocalServerHostState(enabled = true),
            LocalServerHostState(enabled = true, starting = true, port = TEST_LOCAL_PORT),
            LocalServerHostState(enabled = true, stopping = true, port = TEST_LOCAL_PORT),
            LocalServerHostState(enabled = true, error = "Failed", port = TEST_LOCAL_PORT)
        )
        for (state in states) {
            assertNull(resolveNetServerUrl(REMOTE_URL, state))
        }
    }
}
