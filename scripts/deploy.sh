#!/usr/bin/env bash
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
PATH="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/tools:$PATH"; export PATH  # repo copy of qvm first
set -eu
cd "$(dirname "$0")/.."
[[ $# == 1 ]] || { echo "usage: scripts/deploy.sh MACHINE" >&2; exit 2; }
qvm put "$1" build/x86_64/brl-baum /tmp/
qvm ssh "$1" chmod 755 /tmp/brl-baum
