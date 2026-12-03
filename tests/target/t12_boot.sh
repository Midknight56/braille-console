#!/usr/bin/env bash
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
set -eo pipefail
cd -- "$(dirname -- "$0")/../.."
export PATH="$PWD/tools:$PATH"
export PYTHONDONTWRITEBYTECODE=1
if [[ ${2:-} != --stock ]]; then
    source ~/qnx800/qnxsdp-env.sh >/dev/null
    bash scripts/build.sh >/dev/null
fi
exec python3 -Bu film/boot.py "$@"
