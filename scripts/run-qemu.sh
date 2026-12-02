#!/usr/bin/env bash
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
PATH="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/tools:$PATH"; export PATH  # repo copy of qvm first
set -eu
serial=(-serial tcp:127.0.0.1:5556,server,nowait)
binary=${QEMU:-qemu-system-x86_64}
if [[ ${1:-} == --rig-a ]]; then
    shift
    binary=${BRAILLE_QEMU:-$HOME/qemu-local/bin/qemu-system-x86_64}
    serial=(-chardev braille,id=brl -serial chardev:brl)
    export CONTROLVT=1
fi
image=${1:?usage: run-qemu.sh [--rig-a] IMAGE_FOLDER [extra arguments]}
shift
exec "$binary" -smp 2 -m 2G -enable-kvm -cpu host -snapshot \
    -drive "file=$image/disk-qemu,if=ide,format=raw" -kernel "$image/ifs.bin" \
    -netdev user,id=net0,hostfwd=tcp:127.0.0.1:2222-:22 -device virtio-net-pci,netdev=net0 \
    -serial mon:stdio "${serial[@]}" -vga none -device virtio-vga -display none \
    -object rng-random,filename=/dev/urandom,id=rng0 -device virtio-rng-pci,rng=rng0 "$@"
