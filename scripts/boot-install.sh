#!/usr/bin/env bash
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
export PATH="$PWD/tools:$PATH"

if [[ $# -lt 1 || $# -gt 2 || ( $# == 2 && $2 != --disable ) ]]; then
    echo "Usage: bash scripts/boot-install.sh GUEST [--disable]" >&2
    exit 2
fi

guest=$1
hook=/boot/onboot
directory=/boot/braille-console
marker='# Braille Console startup hook'

if [[ ${2:-} == --disable ]]; then
    qvm sudo "$guest" "if test -e $hook; then
        grep -Fxq \"$marker\" $hook || { echo Other boot hook left in place >&2; exit 1; }
        rm -f $hook
    fi
    sync"
    exit
fi

for file in brl-baum brlterm; do
    test -x "build/x86_64/$file" || { echo 'Build the guest programs first.' >&2; exit 1; }
done

work=$(mktemp -d -t braille-install.XXXXXX)
stage=
cleanup() {
    rm -f -- "$work/onboot" "$work/start"
    rmdir -- "$work"
    if [[ -n $stage ]]; then
        qvm ssh "$guest" "rm -f $stage/onboot $stage/start $stage/brl-baum $stage/brlterm; rmdir $stage" || true
    fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM

cat > "$work/onboot" <<'HOOK'
#!/bin/sh
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
# Braille Console startup hook
# Return at once so the image can mount /usr and start its devices.
/proc/boot/on -d /proc/boot/ksh /boot/braille-console/start </dev/null >/dev/null 2>&1
HOOK

cat > "$work/start" <<'START'
#!/bin/sh
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
set -eu
exec >/dev/shmem/braille-console-start 2>&1
waitfor /dev/ser2 30
if [ ! -e /dev/ser3 ]; then
    devc-ser8250 -F -u 3 3e8,4
fi
waitfor /dev/ser3 5
waitfor /dev/ptyp0 30
waitfor /data/home/qnxuser 30

on -d /boot/braille-console/brl-baum -d /dev/ser2 </dev/null
waitfor /dev/brl0 5
cd /data/home/qnxuser
export HOME=$PWD USER=qnxuser LOGNAME=qnxuser ENV=
export PS1='console ready> ' PS2='> '
exec on -u 1000:1000 -t /dev/ser3 /boot/braille-console/brlterm
START

stage=$(qvm ssh "$guest" 'mktemp -d /tmp/braille-console.XXXXXX')
[[ $stage =~ ^/tmp/braille-console\.[[:alnum:]]+$ ]] || { stage=; exit 1; }
qvm put "$guest" "$work/onboot" "$work/start" build/x86_64/brl-baum build/x86_64/brlterm "$stage/"
qvm sudo "$guest" "set -e
if test -e $hook; then
    grep -Fxq \"$marker\" $hook || { echo Other boot hook left in place >&2; exit 1; }
fi
umask 022
mkdir -p $directory
for file in start brl-baum brlterm; do
    cp $stage/\$file $directory/.\$file
    chmod 755 $directory/.\$file
    mv -f $directory/.\$file $directory/\$file
done
cp $stage/onboot $directory/.onboot
chmod 644 $directory/.onboot
mv -f $directory/.onboot $hook
sync"
echo 'Installed the Braille Console boot hook on the guest disk.'
