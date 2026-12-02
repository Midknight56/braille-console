#!/usr/bin/env bash
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
set -eu
cd "$(dirname "$0")/.."
make -C tests/host all
if [[ ${1:-} == --host-only && $# == 1 ]]; then exit 0; fi
if (($#)); then echo "usage: scripts/build.sh [--host-only]" >&2; exit 2; fi
: "${QNX_TARGET:?source ~/qnx800/qnxsdp-env.sh first}"
mkdir -p build/x86_64
qcc -Vgcc_ntox86_64 -std=gnu11 -Wall -Wextra -Werror -Iinclude -Isrc/core \
    src/qnx/brl_resmgr.c src/qnx/serial.c src/core/baum.c -o build/x86_64/brl-baum
