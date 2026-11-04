"""Prompt for wireless ADB endpoints and remember local connection defaults."""

import ipaddress
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile


MAX_PORT = 65535
FILE_MODE_MASK = 0o777


def prompt(label: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    value = input(f"{label}{suffix}: ").strip() or default
    if not value:
        raise ValueError(f"{label} is required.")
    return value


def save_defaults(values: dict[str, str]) -> None:
    path = Path(os.environ.get("ADB_ENV_FILE", ".env"))
    lines = path.read_text().splitlines(keepends=True) if path.exists() else []
    assignment = re.compile(r"^[ \t]*(?:export[ \t]+)?(ADB_HOST|ADB_PORT)[ \t]*[:+?]?=[ \t]*")
    preserved = []
    for line in lines:
        match = assignment.match(line)
        if match is None:
            preserved.append(line)
        elif match.group(1) not in values:
            preserved.append(f"{match.group(1)}={line[match.end():]}")
    lines = preserved
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    lines.extend(f"{name}={value}\n" for name, value in values.items())
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
            temporary_path = Path(stream.name)
            stream.writelines(lines)
        if path.exists():
            temporary_path.chmod(path.stat().st_mode & FILE_MODE_MASK)
        temporary_path.replace(path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def main() -> int:
    action = sys.argv[1]
    if action not in {"pair", "connect"}:
        raise ValueError("Expected pair or connect.")
    host = str(ipaddress.ip_address(prompt("IP address", os.environ.get("ADB_HOST", ""))))
    default_port = os.environ.get("ADB_PORT", "") if action == "connect" else ""
    label = "Pairing port" if action == "pair" else "Connection port"
    port = prompt(label, default_port)
    if not port.isascii() or not port.isdecimal() or not 1 <= int(port) <= MAX_PORT:
        raise ValueError(f"Port must be an integer between 1 and {MAX_PORT}.")
    port = str(int(port))
    endpoint = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
    adb = shlex.split(os.environ.get("ADB", "adb"))
    save_defaults({"ADB_HOST": host})
    if action == "pair":
        print("Enter the pairing code shown on the phone when ADB asks for it.", flush=True)
        return subprocess.call([*adb, "pair", endpoint])

    result = subprocess.run([*adb, "connect", endpoint], stdout=subprocess.PIPE, text=True)
    print(result.stdout, end="", flush=True)
    success_messages = {f"connected to {endpoint}", f"already connected to {endpoint}"}
    if result.returncode or not success_messages.intersection(result.stdout.splitlines()):
        return result.returncode or 1
    save_defaults({"ADB_HOST": host, "ADB_PORT": port})
    print("Connection saved. Run make check to verify this device.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (EOFError, KeyboardInterrupt):
        print("\nCancelled.", file=sys.stderr)
        sys.exit(1)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        sys.exit(1)
