#!/usr/bin/env bash
# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
set -eo pipefail
cd -- "$(dirname -- "$0")/../.."

check() {
    local script=$1 requirement=$2 line revision
    if ! line=$(bash "$script" --requirement 2>&1); then
        printf 'FAIL %s: %s\n' "$script" "$line"
        return 1
    fi
    revision=${line##* }
    if [[ ! $revision =~ ^[a-f0-9]{40}$ ||
          $line != "Requirement: $requirement. Commit: $revision" ]] ||
          ! git merge-base --is-ancestor "$revision" HEAD ||
          ! git show "$revision:$script" | grep -Fq "$requirement"; then
        printf 'FAIL %s: missing committed requirement: %s\n' "$script" "$line"
        return 1
    fi
    printf 'PASS %s reports its committed requirement\n' "$script"
}

result=0
check tests/target/t11_latency.sh 'raised priority 99th percentile under 100 ms, every press answered' || result=1
check tests/target/t14_alarm.sh '99th percentile alarm to all 40 cells under 100 ms, and every alarm shown' || result=1
exit "$result"
