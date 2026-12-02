/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#ifndef BRL_SERIAL_H
#define BRL_SERIAL_H
#include <stddef.h>
#include <stdint.h>
int serial_open(const char *path);
int serial_send(int fd, const uint8_t *bytes, size_t count);
#endif
