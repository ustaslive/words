# Local multiplayer hosting

The application embeds the existing Python game server for local multiplayer.
It uses one Kotlin worker thread in the application process, CPython 3.10, and
FastAPI/Uvicorn. One Android foreground service owns the runtime in the same
application process. It does not start Docker, a Linux distribution, additional
worker processes, or a polling watchdog. Python is started only when the local
host control is enabled. Stopping the server closes its listeners and clients;
the Python interpreter remains available in the process.

The `local-server` Android library, host settings, and notification service are
shared by Debug and release builds. Consumer shrinking rules preserve the Java
callback interface and implementations invoked from Python. No additional
application, activity, launcher, or game screen is added.

## Behavior

- Open **Settings > Net Play** and enable **Host a local server**.
- The server prefers port 9999 and chooses an available port if it is busy.
- The game connects to `127.0.0.1` using the actual listening port. It waits for
  startup and never falls back to the configured remote server while hosting.
- The existing server fields show the local endpoint and become read-only.
  Their saved remote values remain intact, including when Settings is saved.
- The host control takes effect immediately; Save/Cancel apply to the editable
  settings and do not undo server start/stop actions.
- Status, the Wi-Fi IPv4 address, actual port, and connected-player count appear
  beside the host control. The host phone counts as a connected player.
- The other phone uses the existing manual server address fields to connect.
- Only the host control in Settings starts or stops the server. The game-screen
  Net Play toggle disconnects or reconnects this player without stopping the
  server or changing the selected local endpoint.
- Closing Settings, rotating, backgrounding the app, or locking the screen keeps
  the server running. Removing Words from recent apps or force-stopping the app
  stops the server. No service or host preference is restored on a fresh launch;
  every new application session requires explicitly enabling the host in Settings.
- Restarting the server creates a fresh room. Server ownership does not migrate
  to another phone. The existing game-host role remains a separate concept.

Both phones need a local network allowing direct communication. The user will
create a hotspot through standard Android settings when needed. Automatic
hotspot creation/discovery and separate saved guest connection profiles were
explicitly declined. Guests use the existing manual IP and port fields.
Addresses are refreshed on server state changes; restart the host after changing
Wi-Fi networks. IPv6-only networks are outside this first check.

## Host notification and application lifetime

A quiet ongoing Android notification and a recognizable Words status icon show
that this phone's local server is running. The notification shows the endpoint
and player count and opens Words when tapped. There is no notification Stop
action: the explicit server control remains in Settings. Stopping the server
removes the notification; a guest connection to another server does not show it.

The notification uses the application's orange accent where Android supports it.
Android controls status-bar icon rendering. The indication is static, silent,
and updated on server state changes rather than by polling.

On Android 13 and higher, request notification permission in context when the
user first enables local hosting, if it is not already granted. Only the fact
that notification permission was requested is remembered; host mode is not
saved. Denial still allows the service to run, with an explanation in Settings
that Android notification settings control indicator visibility.

The non-exported `connectedDevice` foreground service has `stopWithTask=true`
and returns `START_NOT_STICKY`. It has no boot receiver, restart scheduler,
persisted start intent, or automatic start from the game-screen Net Play toggle.
It declares Android's foreground-service permissions and `CHANGE_NETWORK_STATE`
as the network-device service prerequisite; it does not change network settings.

## Shared Python sources and dependencies

Chaquopy packages `server/app` directly through its source configuration. The
Android bridge in `local-server/src/main/python/embedded_server.py` supplies the
application version, observes player counts, and manages startup/shutdown.
The standalone Docker entry point still obtains its version from `version.txt`
unless `WORDS_SERVER_VERSION` is explicitly provided.

Android uses the same FastAPI 0.111.0 implementation via `fastapi-slim`, without
its optional CLI, native accelerators, or other unused extras. Pydantic 1.10.22
and WebSockets 12.0 have pure-Python wheels. All packaged requirements are pinned
in `local-server/requirements.txt`. The module packages only `arm64-v8a`; emulator
`x86_64` components are omitted. All eleven Python packages are required by the
selected stack, so no dependencies were removed. The Python adapter uses
asyncio, h11, and one Uvicorn instance with an event-driven stop instead of its
periodic worker loop.

## Off-device verification

Run inside the development container:

```bash
./gradlew :app:assembleDebug :app:testDebugUnitTest
PYTHONPATH=local-server/build/python/pip/debug/common:local-server/src/main/python:server python3 -m unittest discover -s local-server/tests -v
python3 -m unittest discover -s server/tests -v
```

The server tests use the exact Python packages prepared for the Android build.
They cover two real WebSocket clients, broadcasts, version conflicts, client
compatibility, active-client shutdown, occupied-port fallback, cancelled startup,
duplicate startup, player disconnect/reconnect without a server restart, and
room reset after a server restart.

Compilation and these tests do not install or launch anything on a phone.
Wait for explicit user authorization before installing the Debug APK or starting
the on-device checks. Tool upgrades or devcontainer recreation also require the
user's approval before they are performed.

## Release readiness

The user verified host start/stop, notification visibility, and repeated player
disconnect/reconnect on the Debug phone. Device logs independently confirm that
reconnecting players use the same local server and that its foreground service
and silent notification remain active.

Release preparation checks the optimized signed bundle, its package/version,
the Python callback keep rules, and Android lint. Changes are committed and
integrated into `develop` and `master` before publishing through Internal testing.
Foreground service declarations are handled in Play Console as required by the
selected distribution track.

Release 1.0.14 explicitly excludes all access to or deployment of Plex. Publish
the Internal testing draft with `make play-publish-internal`; do not invoke
`make release-server` or `make release-publish`, which access Plex. Finish the
local release tag, GitHub push, and branch verification separately. The normal
server can be updated in a later, separately authorized maintenance operation.

The user explicitly declined further client testing, separate guest connection
profiles, automatic hotspot creation/discovery, and additional RAM measurements.
Do not treat those as pending release requirements. Size reduction is limited
to omitting unnecessary packaged components; do not rewrite game or server logic
as an optimization.

## APK size reduction

The Debug APK now includes only ARM64 native components. This ABI selection
applies to the whole APK, including phones using only the client. Both the
connected phone and the user's Galaxy S22 use ARM64; the same APK supports both.
The x86_64 emulator components were removed without changing game/server logic
or removing required Python dependencies.

After rebuilding the APK package from scratch, its measured size changed from
53,186,346 bytes to 37,656,550 bytes: 15,529,796 bytes smaller (29.2%). Fresh
packaging also removes unused gaps left by incremental APK updates. This is a
download/storage reduction, not a measured RAM improvement. No client tests or
additional phone memory measurements were performed for this packaging change.
