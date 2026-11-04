# Words

Words is an Android word game.

![App screenshot](doc/design/img/primer.jpg)

## Unpack

## Install

## Run

## For developers

### Build

From the repository directory on the host, open the existing development container:

```bash
make control
```

The shell opens in `/words` as `vscode`. VS Code is not required. If the container
is stopped, the command starts it and stops it again when you exit the shell.
An already-running container is left running. Only one control shell may be open
at a time. The command never builds, recreates, or removes the container.

Run `make help` inside the shell for all commands. Build, test, release, and ADB
commands run only inside the container. Plain `make` shows help in either environment.

Inside the development shell:

```bash
make build
```

### Run

Enable wireless debugging on the phone. From the development shell:

```bash
make pair
make connect
make check
make install
```

Use the temporary pairing port and code from **Pair device with pairing code** for
`pair`. Use the connection port on the main **Wireless debugging** screen for
`connect`. Pairing remembers the IP address, but never the pairing port or code.
After validating the IP and port, both commands save the IP before calling ADB,
even if ADB fails. Only a successful connection saves its connection port.
Press Enter to reuse saved defaults. Invalid input or cancellation before ADB
leaves the defaults unchanged; other settings in the file are preserved.

Defaults are stored in the local, Git-ignored `.env` file as `ADB_HOST` and
`ADB_PORT`. The old `.adb-device-ip` file supplies the initial IP if `ADB_HOST`
is unset. Explicit Make arguments or environment values override saved defaults.

`make list` shows all devices. `check`, `install`, and `uninstall` select only the
connected device matching the saved IP. If several connections match, specify
`ADB_SERIAL` explicitly. USB devices and emulators also require explicit selection,
for example `make install ADB_SERIAL=emulator-5554`. A missing or ambiguous selection
fails instead of choosing another device.

`make install` uses the existing debug APK and builds only if it is missing.
`make all` always builds and then installs. Exit the shell with `exit` or Ctrl+D.
See [device tooling checks](doc/procedures/device-control.md) for automated verification.

### Release requirements (devcontainer only)

Release builds are produced inside the devcontainer. The container expects signing data to be prepared on the host and mounted into the container.
These requirements are needed only for release builds; debug builds do not require them.

- Android keystore available on the host at `~/.android/secrets/words` (mounted into the container).
- Environment variables for keystore passwords on the host:
  - `ANDROID_APP_WORDS_PASS`
  - `ANDROID_STORE_PASS`

## License

Released into the public domain under The Unlicense. See `LICENSE`.
