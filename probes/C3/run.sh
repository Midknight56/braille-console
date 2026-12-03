#!/usr/bin/env bash
set -eo pipefail
cd -- "$(dirname -- "$0")"

if [[ ! -f guest.c ]]; then
    echo 'C3 FAIL: guest.c is missing.' >&2
    exit 1
fi

vm=braille-console-g5-1
qemu=/usr/bin/qemu-system-x86_64
build=$(mktemp -d)
owns_vm=0
cleanup() {
    if ((owns_vm)); then
        qvm down "$vm"
        local state
        state=$(systemctl show -p ActiveState --value "qvm-$vm")
        echo "Test machine state: $state"
        [[ $state == inactive ]] || exit 1
    fi
    unlink "$build/c3-guest" 2>/dev/null || true
    rmdir "$build"
}
trap cleanup EXIT

source ~/qnx800/qnxsdp-env.sh
qcc -Vgcc_ntox86_64 -Wall -Wextra -Werror guest.c -o "$build/c3-guest"

for ((attempt = 0; ; attempt++)); do
    if boot_output=$(qvm up "$vm" --serial-link --qemu "$qemu" 2>&1); then
        owns_vm=1
        break
    fi
    if [[ $boot_output == 'qvm: limit reached:'* ]]; then
        echo "$boot_output" >&2
        ((attempt < 15)) || exit 1
        sleep 120
        continue
    fi
    if [[ $boot_output != "qvm: $vm is already up"* ]]; then
        owns_vm=1
    fi
    echo "$boot_output" >&2
    exit 1
done

"$qemu" --version | sed -n '1p'
port=$(qvm info "$vm" | sed -n 's/^serial_link_tcp=\([0-9]*\) .*/\1/p')
[[ -n $port ]]
echo "Serial link: 127.0.0.1:$port to /dev/ser2"
qvm put "$vm" "$build/c3-guest" /tmp
python3 check.py "$vm" "$port" /tmp/c3-guest
