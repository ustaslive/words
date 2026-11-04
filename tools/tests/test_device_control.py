"""Verify development commands without accessing real containers or devices."""

import errno
import json
import os
from pathlib import Path
import pty
import select
import shutil
import signal
import subprocess
import tempfile
import textwrap
import time
import unittest


PROJECT_ROOT_PARENT_INDEX = 2
PROJECT_ROOT = Path(__file__).resolve().parents[PROJECT_ROOT_PARENT_INDEX]
TEST_TIMEOUT_SECONDS = 10
PROCESS_EXIT_TIMEOUT_SECONDS = 3
POLL_INTERVAL_SECONDS = 0.05
TERMINAL_READ_SIZE = 65536
CUSTOM_FAILURE_CODE = 7
PRIVATE_FILE_MODE = 0o600
EXECUTABLE_MODE = 0o755
PERMISSION_MASK = 0o777
PHONE_HOST = "192.0.2.10"
PHONE_PORT = "43059"
PHONE = f"{PHONE_HOST}:{PHONE_PORT}"
OTHER_PHONE = "198.51.100.20:36003"
PAIRING_PORT = "37757"
NEW_PORT = "47001"
APK = "app/build/outputs/apk/debug/app-debug.apk"
WORK_TARGETS = (
    "check", "build", "install", "all", "uninstall", "test", "release", "pair",
    "connect", "list", "play-login", "play-auth-status", "play-status",
    "play-upload-draft", "play-publish-internal", "release-prepare",
    "release-server", "release-publish", "release-status",
)


class DeviceFixture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="device-control-", dir=PROJECT_ROOT)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "tools").mkdir()
        for relative in ("Makefile", "tools/control.sh", "tools/adb_wireless.py"):
            shutil.copyfile(PROJECT_ROOT / relative, self.root / relative)
        self.settings = self.root / ".env"
        self.adb_calls = self.root / "adb-calls.jsonl"
        self.docker_calls = self.root / "docker-calls.jsonl"
        self.build_calls = self.root / "build-calls.jsonl"
        self.runtime = self.root / "runtime"
        self.runtime.mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.environment = {
            key: value for key, value in os.environ.items()
            if not key.startswith(("ADB_", "MAKE", "MFLAGS")) and key != "ADB"
        }
        self.environment.update(
            PATH=str(self.bin) + os.pathsep + self.environment["PATH"],
            XDG_RUNTIME_DIR=str(self.runtime),
            TEST_ADB_CALLS=str(self.adb_calls),
            TEST_DOCKER_CALLS=str(self.docker_calls),
            TEST_BUILD_CALLS=str(self.build_calls),
            TEST_DEVICES=f"{PHONE} {OTHER_PHONE}",
        )
        self.write_executable(self.bin / "adb", """
            import json, os, sys
            args = sys.argv[1:]
            with open(os.environ['TEST_ADB_CALLS'], 'a') as stream:
                stream.write(json.dumps(args) + '\\n')
            if args == ['devices']:
                print('List of devices attached')
                for serial in os.environ['TEST_DEVICES'].split():
                    print(serial + '\\tdevice')
                print('offline-phone\\toffline')
                print('unauthorized-phone\\tunauthorized')
            elif args[0] == 'connect':
                message = os.environ.get('TEST_ADB_MESSAGE', 'connected to {endpoint}')
                print(message.format(endpoint=args[1]))
            elif args[0] == 'pair':
                print('Successfully paired to ' + args[1])
            sys.exit(int(os.environ.get('TEST_ADB_EXIT', '0')))
        """)
        self.write_executable(self.root / "gradlew", f"""
            import json, os, pathlib, sys
            with open(os.environ['TEST_BUILD_CALLS'], 'a') as stream:
                stream.write(json.dumps(sys.argv[1:]) + '\\n')
            status = int(os.environ.get('TEST_BUILD_EXIT', '0'))
            if not status:
                apk = pathlib.Path({APK!r})
                apk.parent.mkdir(parents=True, exist_ok=True)
                apk.write_text('built APK')
            sys.exit(status)
        """)
        self.write_executable(self.bin / "docker", """
            import json, os, pathlib, sys, time
            POLL_INTERVAL_SECONDS = 0.01
            args = sys.argv[1:]
            with open(os.environ['TEST_DOCKER_CALLS'], 'a') as stream:
                stream.write(json.dumps(args) + '\\n')
            action = args[0]
            if action == 'inspect':
                print(os.environ.get('TEST_RUNNING', 'false'))
            if action == 'exec':
                marker = os.environ.get('TEST_EXEC_MARKER')
                release = os.environ.get('TEST_EXEC_RELEASE')
                if marker:
                    pathlib.Path(marker).touch()
                while release and not pathlib.Path(release).exists():
                    time.sleep(POLL_INTERVAL_SECONDS)
            sys.exit(int(os.environ.get('TEST_' + action.upper() + '_EXIT', '0')))
        """)

    def write_executable(self, path, source):
        path.write_text("#!/usr/bin/env python3\n" + textwrap.dedent(source))
        path.chmod(EXECUTABLE_MODE)

    def command(self, *targets, inside=True, overrides=()):
        return ["make", "--no-print-directory", f"IN_DEV_CONTAINER={int(inside)}",
                *overrides, *targets]

    def run_make(self, *targets, inputs="", inside=True, overrides=(), **environment):
        return subprocess.run(
            self.command(*targets, inside=inside, overrides=overrides), cwd=self.root,
            input=inputs, text=True, capture_output=True, timeout=TEST_TIMEOUT_SECONDS,
            env={**self.environment, **environment},
        )

    def calls(self, path):
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def saved_phone(self):
        self.settings.write_text(f"ADB_HOST={PHONE_HOST}\nADB_PORT={PHONE_PORT}\n")


class WirelessAdbTest(DeviceFixture):
    def test_pair_remembers_ip_but_preserves_connection_port_and_other_settings(self):
        self.settings.write_text(f"# Local settings\nADB_PORT={PHONE_PORT}\nOTHER=keep")
        result = self.run_make("pair", inputs=f"{PHONE_HOST}\n{PAIRING_PORT}\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"ADB_HOST={PHONE_HOST}", self.settings.read_text())
        self.assertIn(f"ADB_PORT={PHONE_PORT}", self.settings.read_text())
        self.assertIn("OTHER=keep\n", self.settings.read_text())
        self.assertNotIn(PAIRING_PORT, self.settings.read_text())
        self.assertNotIn("Pairing port [", result.stdout)
        self.assertEqual(self.calls(self.adb_calls), [["pair", f"{PHONE_HOST}:{PAIRING_PORT}"]])

    def test_pair_does_not_create_port_and_remembers_ip_even_on_failure(self):
        result = self.run_make("pair", inputs=f"{PHONE_HOST}\n{PAIRING_PORT}\n",
                               TEST_ADB_EXIT=str(CUSTOM_FAILURE_CODE))
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.settings.read_text(), f"ADB_HOST={PHONE_HOST}\n")

    def test_connect_saves_and_reuses_defaults(self):
        first = self.run_make("connect", inputs=f"{PHONE_HOST}\n{PHONE_PORT}\n")
        self.assertEqual(first.returncode, 0, first.stderr)
        second = self.run_make("connect", inputs="\n\n",
                               TEST_ADB_MESSAGE="already connected to {endpoint}")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn(f"IP address [{PHONE_HOST}]", second.stdout)
        self.assertIn(f"Connection port [{PHONE_PORT}]", second.stdout)
        self.assertEqual(self.calls(self.adb_calls), [["connect", PHONE], ["connect", PHONE]])
        self.assertEqual(self.settings.stat().st_mode & PERMISSION_MASK, PRIVATE_FILE_MODE)

    def test_failed_connect_saves_ip_but_keeps_old_port(self):
        for exit_code in (0, CUSTOM_FAILURE_CODE):
            with self.subTest(exit_code=exit_code):
                self.saved_phone()
                result = self.run_make(
                    "connect", inputs=f"198.51.100.20\n{NEW_PORT}\n",
                    TEST_ADB_MESSAGE="failed to connect to {endpoint}",
                    TEST_ADB_EXIT=str(exit_code),
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("ADB_HOST=198.51.100.20", self.settings.read_text())
                self.assertIn(f"ADB_PORT={PHONE_PORT}", self.settings.read_text())
                self.assertNotIn(NEW_PORT, self.settings.read_text())
                self.assertNotIn("Connection saved", result.stdout)

    def test_invalid_input_or_cancellation_preserves_settings(self):
        for inputs in ("not-an-ip\n", f"{PHONE_HOST}\n0\n", f"{PHONE_HOST}\n65536\n",
                       f"{PHONE_HOST}\n\n", ""):
            with self.subTest(inputs=inputs):
                self.settings.write_text("OTHER=keep\n")
                result = self.run_make("connect", inputs=inputs)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.settings.read_text(), "OTHER=keep\n")
                self.assertFalse(self.adb_calls.exists())

    def test_legacy_ip_is_used_until_new_defaults_are_saved(self):
        legacy = self.root / ".adb-device-ip"
        legacy.write_text(PHONE_HOST + "\n")
        result = self.run_make("connect", inputs=f"\n{PHONE_PORT}\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(self.adb_calls), [["connect", PHONE]])
        self.assertEqual(legacy.read_text(), PHONE_HOST + "\n")
        self.assertIn(f"ADB_HOST={PHONE_HOST}", self.settings.read_text())

    def test_pair_normalizes_old_make_assignments_for_docker_compose(self):
        self.settings.write_text(
            f"# Local defaults\nADB_HOST ?= {PHONE_HOST}\nADB_PORT ?= {PHONE_PORT}\nOTHER=keep\n"
        )
        result = self.run_make("pair", inputs=f"\n{PAIRING_PORT}\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"ADB_HOST={PHONE_HOST}\n", self.settings.read_text())
        self.assertIn(f"ADB_PORT={PHONE_PORT}\n", self.settings.read_text())
        self.assertIn("OTHER=keep\n", self.settings.read_text())
        self.assertNotIn("?=", self.settings.read_text())

    def test_explicit_make_and_environment_defaults_override_file(self):
        for overrides, environment in (
            ((f"ADB_HOST={PHONE_HOST}", f"ADB_PORT={PHONE_PORT}"), {}),
            ((), {"ADB_HOST": PHONE_HOST, "ADB_PORT": PHONE_PORT}),
        ):
            with self.subTest(overrides=overrides):
                self.settings.write_text("ADB_HOST=198.51.100.20\nADB_PORT=5555\n")
                result = self.run_make("connect", inputs="\n\n", overrides=overrides, **environment)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.calls(self.adb_calls)[-1], ["connect", PHONE])

    def test_ipv6_connection_is_bracketed(self):
        host = "2001:db8::1"
        result = self.run_make("connect", inputs=f"{host}\n{PHONE_PORT}\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(self.adb_calls), [["connect", f"[{host}]:{PHONE_PORT}"]])


class DeviceSelectionTest(DeviceFixture):
    def test_install_only_targets_saved_phone_without_rebuilding_existing_apk(self):
        self.saved_phone()
        apk = self.root / APK
        apk.parent.mkdir(parents=True)
        apk.write_text("existing APK")
        result = self.run_make("install")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(self.adb_calls), [
            ["devices"], ["-s", PHONE, "install", "-r", APK],
        ])
        self.assertFalse(self.build_calls.exists())
        self.assertEqual(apk.read_text(), "existing APK")

    def test_missing_apk_builds_then_installs(self):
        self.saved_phone()
        result = self.run_make("install")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(self.build_calls), [["assembleDebug"]])
        self.assertEqual(self.calls(self.adb_calls)[-1], ["-s", PHONE, "install", "-r", APK])

    def test_build_failure_never_installs(self):
        self.saved_phone()
        result = self.run_make("install", TEST_BUILD_EXIT=str(CUSTOM_FAILURE_CODE))
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls(self.adb_calls), [["devices"]])

    def test_missing_or_ambiguous_phone_never_selects_another_device(self):
        for devices in (OTHER_PHONE, f"{PHONE} {PHONE_HOST}:{NEW_PORT}"):
            for target in ("check", "install", "uninstall"):
                with self.subTest(devices=devices, target=target):
                    self.saved_phone()
                    self.adb_calls.unlink(missing_ok=True)
                    result = self.run_make(target, TEST_DEVICES=devices)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(self.calls(self.adb_calls), [["devices"]])
                    self.assertFalse(self.build_calls.exists())

    def test_no_saved_selection_never_chooses_even_a_single_device(self):
        result = self.run_make("install", TEST_DEVICES=PHONE)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls(self.adb_calls), [["devices"]])
        self.assertFalse(self.build_calls.exists())

    def test_explicit_serial_selects_usb_and_requires_it_to_be_connected(self):
        serial = "usb-phone"
        result = self.run_make("check", overrides=(f"ADB_SERIAL={serial}",), TEST_DEVICES=serial)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(serial, result.stdout)
        result = self.run_make("uninstall", overrides=(f"ADB_SERIAL={serial}",))
        self.assertNotEqual(result.returncode, 0)

    def test_uninstall_targets_only_saved_phone(self):
        self.saved_phone()
        result = self.run_make("uninstall")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(self.adb_calls), [
            ["devices"], ["-s", PHONE, "uninstall", "com.familiarapps.words.debug"],
        ])

    def test_list_shows_all_devices(self):
        result = self.run_make("list")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(PHONE, result.stdout)
        self.assertIn(OTHER_PHONE, result.stdout)

    def test_all_builds_once_then_installs(self):
        self.saved_phone()
        result = self.run_make("all")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(self.build_calls), [["assembleDebug"]])
        self.assertEqual(self.calls(self.adb_calls)[-1], ["-s", PHONE, "install", "-r", APK])


class ControlTest(DeviceFixture):
    def start_terminal(self, **environment):
        master, slave = pty.openpty()
        process = subprocess.Popen(
            self.command("control", inside=False), cwd=self.root, stdin=slave,
            stdout=slave, stderr=slave, start_new_session=True,
            env={**self.environment, **environment},
        )
        os.close(slave)

        def cleanup():
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=PROCESS_EXIT_TIMEOUT_SECONDS)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait(timeout=PROCESS_EXIT_TIMEOUT_SECONDS)
            os.close(master)

        self.addCleanup(cleanup)
        return process, master

    def finish_terminal(self, process, master):
        output = bytearray()
        deadline = time.monotonic() + TEST_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            readable, _, _ = select.select([master], [], [], POLL_INTERVAL_SECONDS)
            if readable:
                try:
                    chunk = os.read(master, TERMINAL_READ_SIZE)
                except OSError as error:
                    if error.errno != errno.EIO:
                        raise
                    break
                if not chunk:
                    break
                output.extend(chunk)
            elif process.poll() is not None:
                break
        else:
            self.fail("The control command did not finish.")
        process.wait(timeout=PROCESS_EXIT_TIMEOUT_SECONDS)
        return process.returncode, output.decode(errors="replace")

    def run_terminal(self, **environment):
        return self.finish_terminal(*self.start_terminal(**environment))

    def actions(self):
        return [call[0] for call in self.calls(self.docker_calls)]

    def test_plain_make_shows_environment_specific_help_without_running_tools(self):
        for inside in (False, True):
            result = self.run_make(inside=inside)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("  pair " if inside else "make control", result.stdout)
            if inside:
                self.assertNotIn("make control", result.stdout)
            self.assertFalse(self.adb_calls.exists())
            self.assertFalse(self.docker_calls.exists())
            self.assertFalse(self.build_calls.exists())

    def test_all_host_work_targets_reject_without_touching_tools_or_settings(self):
        self.saved_phone()
        before = self.settings.read_bytes()
        for target in WORK_TARGETS:
            with self.subTest(target=target):
                result = self.run_make(target, inside=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("make control", result.stderr)
        self.assertEqual(self.settings.read_bytes(), before)
        self.assertFalse(self.adb_calls.exists())
        self.assertFalse(self.docker_calls.exists())
        self.assertFalse(self.build_calls.exists())

    def test_inside_control_and_noninteractive_host_control_never_touch_docker(self):
        for inside in (False, True):
            result = self.run_make("control", inside=inside)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(self.docker_calls.exists())

    def test_stopped_container_starts_opens_correct_shell_and_stops(self):
        code, output = self.run_terminal()
        self.assertEqual(code, 0, output)
        self.assertEqual(self.actions(), ["inspect", "start", "exec", "stop"])
        calls = self.calls(self.docker_calls)
        self.assertEqual(calls[1], ["start", "words"])
        self.assertEqual(calls[-1], ["stop", "words"])
        self.assertEqual(calls[-2], [
            "exec", "-it", "--user", "vscode", "--workdir", "/words", "words", "bash",
        ])

    def test_running_container_is_left_running(self):
        code, output = self.run_terminal(TEST_RUNNING="true")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.actions(), ["inspect", "exec"])

    def test_shell_failure_still_stops_owned_container(self):
        code, output = self.run_terminal(TEST_EXEC_EXIT=str(CUSTOM_FAILURE_CODE))
        self.assertNotEqual(code, 0, output)
        self.assertEqual(self.actions(), ["inspect", "start", "exec", "stop"])

    def test_inspect_or_start_failure_never_opens_shell_or_stops_container(self):
        for action, expected in (("INSPECT", ["inspect"]), ("START", ["inspect", "start"])):
            with self.subTest(action=action):
                self.docker_calls.unlink(missing_ok=True)
                code, output = self.run_terminal(**{f"TEST_{action}_EXIT": "1"})
                self.assertNotEqual(code, 0, output)
                self.assertEqual(self.actions(), expected)

    def test_stop_failure_is_reported(self):
        code, output = self.run_terminal(TEST_STOP_EXIT="1")
        self.assertNotEqual(code, 0, output)
        self.assertIn("Could not stop", output)

    def test_second_control_session_cannot_stop_first(self):
        marker = self.root / "exec-started"
        release = self.root / "exec-release"
        first = self.start_terminal(TEST_EXEC_MARKER=str(marker), TEST_EXEC_RELEASE=str(release))
        deadline = time.monotonic() + TEST_TIMEOUT_SECONDS
        while not marker.exists():
            if time.monotonic() >= deadline:
                self.fail("The first control shell did not start.")
            time.sleep(POLL_INTERVAL_SECONDS)
        code, output = self.run_terminal()
        self.assertNotEqual(code, 0, output)
        self.assertIn("already open", output)
        self.assertEqual(self.actions(), ["inspect", "start", "exec"])
        release.touch()
        first_code, first_output = self.finish_terminal(*first)
        self.assertEqual(first_code, 0, first_output)
        self.assertEqual(self.actions(), ["inspect", "start", "exec", "stop"])


if __name__ == "__main__":
    unittest.main()
