# Development control shell

Use `make control` from the repository root on the host. Docker, Bash, Make, and
`flock` must be available, and the `words` development container must already exist.
No container rebuild or VS Code session is required. The shell runs as `vscode`
in `/words`, using the same ADB process and identity as other commands run as that
user in the container.

The control session starts a stopped container and stops it on exit. An existing
running container stays running. A per-user lock allows one control session;
it lives in `XDG_RUNTIME_DIR`, or `.devcontainer/state/` when that variable is unset.
The control command does not recreate the container or change Android keys.

Host help advertises only `control`; build, test, release, and device targets
require the development shell. Inside the container, use `make help`, `make pair`,
`make connect`, `make list`, `make check`, `make build`, and `make install`.
`make control` inside the container reports that the shell is already open.

## Verify the tooling

Inside the development container, run:

```bash
python3 -m unittest discover -s tools/tests -p 'test_device_control.py' -v
```

The checks use isolated files, fake Docker/ADB/Gradle commands, and pseudo-terminals.
They do not connect to phones, install APKs, change real saved endpoints, or stop
the actual development container. They cover container ownership, concurrent
sessions, failure handling, ADB defaults, and selected-device installation.

For a manual smoke check, run `make control` on the host, then `pwd`, `whoami`,
and `make help` inside. Expect `/words`, `vscode`, and the device/build commands.
After exiting, verify the previously running container remains available.

For phone testing, enable wireless debugging, run `make pair`, then `make connect`
using the connection port from the phone's main wireless debugging screen.
Run `make check` to verify the selected device. Running `make connect` again lets
you reuse the saved IP and port by pressing Enter at each prompt.
