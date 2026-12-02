#!/usr/bin/env bash
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
set -eu
cd -- "$(dirname -- "$0")/../.."
test_bin=$(mktemp)
trap 'rm -f -- "$test_bin"' EXIT
gcc -std=c11 -Wall -Wextra -Werror -Isrc/core \
    tests/host/test_screen.c src/core/screen_model.c -o "$test_bin"
"$test_bin"
