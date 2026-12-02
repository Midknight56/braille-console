/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#ifndef BRL_TABLES_H
#define BRL_TABLES_H
#include <stddef.h>
#include <stdint.h>
enum brl_table { BRL_COMPUTER_8, BRL_ENGLISH_UNCONTRACTED };
/* Convert one complete UTF-8 string (length in bytes, no terminator).
 * Return 0 on success, EILSEQ for invalid input, EINVAL for unknown table.
 * With out == NULL measure only. ENOSPC returns required cell count in
 * *count and leaves out unchanged. Unmapped characters use the '?' cells.
 * text can be NULL for empty input. count must point to a size_t. */
int brl_text_to_dots(enum brl_table table, const char *text, size_t length,
                     uint8_t *out, size_t capacity, size_t *count);
#endif
