#!/usr/bin/env bash
# Open the existing development container and clean up a session-owned start.
set -euo pipefail

if [[ ! -t 0 || ! -t 1 ]]; then
    printf '%s\n' 'Run make control in an interactive terminal.' >&2
    exit 1
fi

container=words
started=0
project_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
lock_directory=${XDG_RUNTIME_DIR:-"$project_root/.devcontainer/state"}
umask 077
mkdir -p "$lock_directory"
exec 9>"$lock_directory/words-control-$(id -u).lock"
if ! flock -n 9; then
    printf '%s\n' 'A control shell is already open. Use that terminal.' >&2
    exit 1
fi

cleanup() {
    status=$?
    trap - EXIT HUP INT TERM
    if (( started )); then
        printf '%s\n' 'Stopping the development container...'
        if ! docker stop "$container" >/dev/null; then
            printf '%s\n' 'Could not stop the development container.' >&2
            if (( status == 0 )); then
                status=1
            fi
        fi
    fi
    exit "$status"
}

trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

if ! running=$(docker inspect --type container --format '{{.State.Running}}' "$container"); then
    printf '%s\n' "Cannot access the existing development container '$container'. Check Docker and the development environment." >&2
    exit 1
fi

if [[ "$running" == false ]]; then
    printf '%s\n' 'Starting the development container...'
    docker start "$container" >/dev/null
    started=1
elif [[ "$running" != true ]]; then
    printf '%s\n' 'Could not determine the development container state.' >&2
    exit 1
fi

printf '%s\n' 'Words development control shell. Run make help for commands; type exit or press Ctrl+D to leave.'
if (( ! started )); then
    printf '%s\n' 'The container was already running and will remain running when you leave.'
fi
docker exec -it --user vscode --workdir /words "$container" bash
