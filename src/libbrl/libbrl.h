/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#ifndef LIBBRL_H
#define LIBBRL_H

#include <stddef.h>

/* Show one row of UTF-8 text on the braille device.
 * Wait for focus and release it when done. Return 0 or an errno value.
 * Length is in bytes and excludes the terminating NUL. */
int brl_show_text(const char *text, size_t length);

/* Use an open display descriptor. These calls return 0 or an errno value. */
int brl_alarm_take(int fd);
int brl_alarm_release(int fd);
int brl_get_columns(int fd, size_t *columns);
int brl_write_text(int fd, const char *text, size_t length);

#endif
