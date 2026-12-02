/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#ifndef BRL_RESMGR_H
#define BRL_RESMGR_H
#include <stddef.h>
#include "brl.h"

/* Call from the dispatch loop with one complete decoded report. If the
 * queue is full, return ENOSPC without appending any of the report. */
int brl_queue_keys(const struct brl_key_event *events, size_t count);
#endif
