#!/usr/bin/env bash
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
set -eo pipefail

machine=braille-console-g4-1
display_port=35773
api_display=22
api_port=$((4101 + api_display))
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
scratch=$(mktemp -d)
server=
owns_machine=0

cleanup() {
    if ((owns_machine)); then
        qvm down "$machine"
    fi
    if [[ -n $server ]]; then
        kill "$server" 2>/dev/null || true
        for _ in {1..10}; do
            kill -0 "$server" 2>/dev/null || break
            sleep 0.1
        done
        kill -KILL "$server" 2>/dev/null || true
        wait "$server" 2>/dev/null || true
    fi
    if [[ -d $scratch ]]; then
        rm -f -- "$scratch/read_serial" "$scratch/emulator" "$scratch/brltty.pid" "$scratch/brltty.log"
        rmdir -- "$scratch"
    fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if systemctl is-active --quiet "qvm-$machine.service"; then
    printf 'Machine %s is already running\n' "$machine" >&2
    exit 2
fi
if [[ -n $(ss -H -ltn "sport = :$display_port or sport = :$api_port") ]]; then
    printf 'A probe port is already in use\n' >&2
    exit 2
fi

source ~/qnx800/qnxsdp-env.sh >/dev/null
qcc -Vgcc_ntox86_64 -Wall -Wextra -Werror -o "$scratch/read_serial" "$here/read_serial.c"
cat > "$scratch/emulator" <<WRAPPER
#!/usr/bin/env bash
export BRLAPI_HOST=127.0.0.1:$api_display
exec "$HOME/qemu-local/bin/qemu-system-x86_64" "\$@"
WRAPPER
chmod +x "$scratch/emulator"

brltty -n -e -f /dev/null -P "$scratch/brltty.pid" \
    -b vr -d "server:127.0.0.1:$display_port" -x no -s no \
    -A "auth=none,host=127.0.0.1:$api_display" > "$scratch/brltty.log" 2>&1 &
server=$!
owns_machine=1
python3 "$here/check_keys.py" "$machine" "$display_port" "$api_port" "$scratch/emulator"
