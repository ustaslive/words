"""Run the shared game server on the calling Android worker thread."""

import asyncio
from contextlib import contextmanager
import os
import socket
import threading

import uvicorn


SERVER_VERSION_ENV = "WORDS_SERVER_VERSION"
LISTEN_HOST = "0.0.0.0"
AUTOMATIC_PORT = 0
SHUTDOWN_TIMEOUT_SECONDS = 2
WS_PING_INTERVAL_SECONDS = 20
WS_PING_TIMEOUT_SECONDS = 20
_runtime = None
_runtime_lock = threading.Lock()


class EmbeddedServer(uvicorn.Server):
    def __init__(self, config, callbacks, stopped):
        super().__init__(config)
        self.callbacks = callbacks
        self.stopped = stopped

    @contextmanager
    def capture_signals(self):
        # The Android application owns process signals.
        yield

    async def startup(self, sockets=None):
        await super().startup(sockets=sockets)
        if self.started:
            self.callbacks.onStarted(sockets[0].getsockname()[1])

    async def main_loop(self):
        # This host has no request limit or worker watchdog to poll.
        await self.stopped.wait()


class Runtime:
    def __init__(self, version, port, callbacks):
        self.version = version
        self.port = port
        self.callbacks = callbacks
        self.loop = None
        self.stopped = None
        self.game_module = None
        self.stop_requested = threading.Event()

    def stop(self):
        self.stop_requested.set()
        if self.loop is not None and self.stopped is not None:
            try:
                self.loop.call_soon_threadsafe(self.stopped.set)
            except RuntimeError:
                if not self.loop.is_closed():
                    raise

    async def serve(self):
        self.loop = asyncio.get_running_loop()
        self.stopped = asyncio.Event()
        if self.stop_requested.is_set() or self.callbacks.isStopRequested():
            return

        os.environ[SERVER_VERSION_ENV] = self.version
        from app import main
        self.game_module = main

        callbacks = self.callbacks

        class ObservedRoom(main.RoomState):
            def add_client(self, session):
                count = super().add_client(session)
                callbacks.onClientsChanged(count)
                return count

            def remove_client(self, client_id):
                result = super().remove_client(client_id)
                callbacks.onClientsChanged(result[0])
                return result

        main.SERVER_VERSION = main.normalize_version(self.version)
        main.ROOM = ObservedRoom()
        main.ROOM_LOCK = asyncio.Lock()
        config = uvicorn.Config(
            main.app,
            host=LISTEN_HOST,
            port=self.port,
            loop="asyncio",
            http="h11",
            ws="websockets",
            workers=1,
            reload=False,
            access_log=False,
            date_header=False,
            ws_ping_interval=WS_PING_INTERVAL_SECONDS,
            ws_ping_timeout=WS_PING_TIMEOUT_SECONDS,
            timeout_graceful_shutdown=SHUTDOWN_TIMEOUT_SECONDS,
        )
        server = EmbeddedServer(config, callbacks, self.stopped)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            try:
                listener.bind((LISTEN_HOST, self.port))
            except OSError:
                if self.port == AUTOMATIC_PORT:
                    raise
                listener.bind((LISTEN_HOST, AUTOMATIC_PORT))
            listener.setblocking(False)
            if self.stop_requested.is_set() or self.callbacks.isStopRequested():
                return
            await server.serve(sockets=[listener])


def run_server(version, port, callbacks):
    global _runtime
    runtime = Runtime(version, port, callbacks)
    with _runtime_lock:
        if _runtime is not None:
            raise RuntimeError("The local server is already running")
        _runtime = runtime
    try:
        asyncio.run(runtime.serve())
    finally:
        if runtime.game_module is not None:
            runtime.game_module.ROOM = runtime.game_module.RoomState()
        with _runtime_lock:
            _runtime = None


def stop_server():
    with _runtime_lock:
        if _runtime is not None:
            _runtime.stop()
