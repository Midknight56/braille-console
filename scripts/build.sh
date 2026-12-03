#!/usr/bin/env bash
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
PATH="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/tools:$PATH"; export PATH  # repo copy of qvm first
set -eu
cd "$(dirname "$0")/.."
make -C tests/host all
if [[ ${1:-} == --host-only && $# == 1 ]]; then exit 0; fi
if (($#)); then echo "usage: scripts/build.sh [--host-only]" >&2; exit 2; fi
: "${QNX_TARGET:?source ~/qnx800/qnxsdp-env.sh first}"
mkdir -p build/x86_64
qcc -Vgcc_ntox86_64 -std=gnu11 -Wall -Wextra -Werror -Iinclude -Isrc/core \
    src/qnx/*.c src/core/baum.c src/core/tables.c -lsecpol -o build/x86_64/brl-baum
qcc -Vgcc_ntox86_64 -std=gnu11 -Wall -Wextra -Werror -Iinclude -Isrc/core \
    src/brlterm/brlterm.c src/core/screen_model.c -o build/x86_64/brlterm
qcc -Vgcc_ntox86_64 -std=gnu11 -Wall -Wextra -Werror -Iinclude -Isrc/libbrl \
    -c src/libbrl/libbrl.c -o build/x86_64/libbrl.o
ntox86_64-ar rcs build/x86_64/libbrl.a build/x86_64/libbrl.o
qcc -Vgcc_ntox86_64 -std=gnu11 -Wall -Wextra -Werror -Isrc/libbrl \
    tools/brlsay.c build/x86_64/libbrl.a -o build/x86_64/brlsay
qcc -Vgcc_ntox86_64 -std=gnu11 -Wall -Wextra -Werror -Iinclude -Isrc/libbrl \
    tools/brlalert.c build/x86_64/libbrl.a -lslog2parse \
    -o build/x86_64/brlalert
