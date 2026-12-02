#!/usr/bin/env bash
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
PATH="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/tools:$PATH"; export PATH  # repo copy of qvm first
set -eo pipefail
cd -- "$(dirname -- "$0")/../.."
source ~/qnx800/qnxsdp-env.sh
exec python3 -Bu tests/target/t5_console.py "$@"
