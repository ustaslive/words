"""Exercise the Android server bridge over real WebSockets in the devcontainer."""

import asyncio
import copy
import json
import os
from pathlib import Path
import socket
import threading
import unittest
from unittest.mock import patch

import embedded_server
import websockets


PROJECT_ROOT_PARENT_INDEX = 2
PROJECT_ROOT = Path(__file__).resolve().parents[PROJECT_ROOT_PARENT_INDEX]
TEST_VERSION = PROJECT_ROOT.joinpath("version.txt").read_text().strip()
TEST_TIMEOUT_SECONDS = 5
AUTOMATIC_PORT = 0
INITIAL_STATE_VERSION = 1
UPDATED_STATE_VERSION = 2
EXPECTED_PLAYER_COUNT = 2
TEST_GAME = {
    "gameId": "embedded-game",
    "seedLetters": "CAT",
    "gridRows": ["cat"],
    "words": [],
    "solvedBy": {},
}


class Callbacks:
    def __init__(self):
        self.started = threading.Event()
        self.finished = threading.Event()
        self.port = None
        self.error = None
        self.counts = []
        self.stop_requested = False

    def isStopRequested(self):
        return self.stop_requested

    def onStarted(self, port):
        self.port = port
        self.started.set()

    def onClientsChanged(self, count):
        self.counts.append(count)


class EmbeddedRuntimeTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        self.worker = None
        self.callbacks = None

    async def asyncTearDown(self):
        await self.stop()

    def launch(self, port=AUTOMATIC_PORT, stop_requested=False):
        callbacks = Callbacks()
        callbacks.stop_requested = stop_requested

        def run():
            try:
                embedded_server.run_server(TEST_VERSION + "-debug", port, callbacks)
            except Exception as error:
                callbacks.error = error
                callbacks.started.set()
            finally:
                callbacks.finished.set()

        self.callbacks = callbacks
        self.worker = threading.Thread(target=run)
        self.worker.start()
        return callbacks

    async def start(self, port=AUTOMATIC_PORT):
        callbacks = self.launch(port)
        self.assertTrue(await asyncio.to_thread(callbacks.started.wait, TEST_TIMEOUT_SECONDS))
        self.assertIsNone(callbacks.error)
        self.assertIsNotNone(callbacks.port)
        return f"ws://127.0.0.1:{callbacks.port}/ws"

    async def stop(self):
        embedded_server.stop_server()
        if self.worker is not None:
            await asyncio.to_thread(self.worker.join, TEST_TIMEOUT_SECONDS)
            self.assertFalse(self.worker.is_alive(), "The server worker did not stop")
            self.assertIsNone(self.callbacks.error)
            self.worker = None

    async def receive(self, connection, message_type):
        while True:
            message = json.loads(await asyncio.wait_for(connection.recv(), TEST_TIMEOUT_SECONDS))
            if message["type"] == message_type:
                return message

    async def join(self, connection, player_id, version=TEST_VERSION):
        await connection.send(json.dumps({
            "type": "join", "playerId": player_id, "playerColor": "white",
            "clientVersion": version,
        }))

    async def test_two_clients_share_updates_and_stale_changes_are_rejected(self):
        url = await self.start()
        async with websockets.connect(url) as first, websockets.connect(url) as second:
            await self.join(first, "one")
            self.assertEqual("host", (await self.receive(first, "snapshot"))["role"])
            await self.join(second, "two")
            snapshot = await self.receive(second, "snapshot")
            self.assertEqual("guest", snapshot["role"])
            self.assertEqual(EXPECTED_PLAYER_COUNT, snapshot["activeCount"])

            await first.send(json.dumps({"type": "newGame", "snapshot": TEST_GAME}))
            for connection in (first, second):
                game = (await self.receive(connection, "stateUpdate"))["snapshot"]
                self.assertEqual(INITIAL_STATE_VERSION, game["stateVersion"])

            updated = copy.deepcopy(TEST_GAME)
            updated["solvedBy"] = {"CAT": "one"}
            await first.send(json.dumps({
                "type": "submitWord", "baseVersion": INITIAL_STATE_VERSION, "snapshot": updated,
            }))
            for connection in (first, second):
                game = (await self.receive(connection, "stateUpdate"))["snapshot"]
                self.assertEqual(UPDATED_STATE_VERSION, game["stateVersion"])
                self.assertEqual({"CAT": "one"}, game["solvedBy"])

            await second.send(json.dumps({
                "type": "submitWord", "baseVersion": INITIAL_STATE_VERSION, "snapshot": TEST_GAME,
            }))
            conflict = await self.receive(second, "error")
            self.assertEqual("conflict", conflict["message"])
            self.assertEqual(UPDATED_STATE_VERSION, conflict["snapshot"]["stateVersion"])
            self.assertIn(EXPECTED_PLAYER_COUNT, self.callbacks.counts)

    async def test_stop_closes_active_clients_and_restart_has_a_fresh_room(self):
        url = await self.start()
        async with websockets.connect(url) as first:
            await self.join(first, "one")
            await self.receive(first, "snapshot")
            await first.send(json.dumps({"type": "newGame", "snapshot": TEST_GAME}))
            await self.receive(first, "stateUpdate")
            await self.stop()
            self.assertTrue(first.closed)

        url = await self.start()
        async with websockets.connect(url) as second:
            await self.join(second, "two")
            joined = await self.receive(second, "snapshot")
            self.assertEqual("host", joined["role"])
            self.assertIsNone(joined["snapshot"])

    async def test_last_player_disconnect_does_not_stop_server_and_can_reconnect(self):
        url = await self.start()
        async with websockets.connect(url) as first:
            await self.join(first, "one")
            await self.receive(first, "snapshot")
            await first.send(json.dumps({"type": "newGame", "snapshot": TEST_GAME}))
            await self.receive(first, "stateUpdate")

        async with websockets.connect(url) as returning:
            await self.join(returning, "one")
            joined = await self.receive(returning, "snapshot")
            self.assertEqual("host", joined["role"])
            self.assertFalse(self.callbacks.finished.is_set())
            await returning.send(json.dumps({"type": "newGame", "snapshot": TEST_GAME}))
            game = (await self.receive(returning, "stateUpdate"))["snapshot"]
            self.assertEqual(TEST_GAME["gameId"], game["gameId"])

    async def test_busy_preferred_port_selects_a_free_port(self):
        with socket.socket() as occupied:
            occupied.bind(("0.0.0.0", AUTOMATIC_PORT))
            occupied.listen()
            preferred = occupied.getsockname()[1]
            await self.start(preferred)
            self.assertNotEqual(preferred, self.callbacks.port)

    async def test_mismatched_client_version_is_rejected(self):
        url = await self.start()
        async with websockets.connect(url) as connection:
            await self.join(connection, "one", version="wrong-version")
            error = await self.receive(connection, "error")
            self.assertEqual("version_mismatch", error["message"])
            self.assertEqual(TEST_VERSION, error["requiredClientVersion"])

    async def test_cancelled_start_opens_no_listener(self):
        callbacks = self.launch(stop_requested=True)
        self.assertTrue(await asyncio.to_thread(callbacks.finished.wait, TEST_TIMEOUT_SECONDS))
        self.assertIsNone(callbacks.port)

    async def test_second_start_is_rejected_while_first_server_is_running(self):
        await self.start()
        with self.assertRaisesRegex(RuntimeError, "already running"):
            embedded_server.run_server(TEST_VERSION, AUTOMATIC_PORT, Callbacks())

    async def test_version_override_does_not_require_a_working_directory_file(self):
        await self.start()
        from app import main

        with patch.dict(os.environ, {main.ENV_SERVER_VERSION: TEST_VERSION + "-debug"}):
            self.assertEqual(TEST_VERSION, main.read_server_version())
        with patch.dict(os.environ, {main.ENV_SERVER_VERSION: " "}):
            with self.assertRaises(SystemExit):
                main.read_server_version()


if __name__ == "__main__":
    unittest.main()
