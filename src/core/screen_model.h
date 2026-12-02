/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#ifndef BRL_SCREEN_MODEL_H
#define BRL_SCREEN_MODEL_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
struct brl_screen;
/* Fixed visible dimensions. Zero dimensions or allocation failure return NULL.
 * New cells are spaces and the cursor starts at (0,0). */
struct brl_screen *brl_screen_create(size_t rows, size_t columns);
void brl_screen_destroy(struct brl_screen *screen);
/* Preserve incomplete UTF-8 and terminal escape sequences across calls. */
void brl_screen_feed(struct brl_screen *screen, const uint8_t *bytes, size_t count);
/* Borrow a row of columns Unicode scalar cells until the next feed or destroy.
 * Indices are zero based. An invalid row returns NULL. */
const uint32_t *brl_screen_line(const struct brl_screen *screen, size_t row);
void brl_screen_cursor(const struct brl_screen *screen, size_t *row, size_t *column);
/* The application can select its arrow sequences and hide its cursor. */
bool brl_screen_application_cursor(const struct brl_screen *screen);
bool brl_screen_cursor_visible(const struct brl_screen *screen);
#endif
