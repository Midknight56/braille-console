/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include "baum.h"

size_t baum_encode_display(const uint8_t *cells, size_t count,
                           uint8_t *out, size_t capacity)
{
    if (!cells || !out || count == 0 || count > BAUM_MAX_CELLS)
        return 0;
    size_t needed = 2 + count;
    for (size_t i = 0; i < count; ++i)
        needed += cells[i] == BAUM_ESC;
    if (capacity < needed)
        return 0;

    out[0] = BAUM_ESC;
    out[1] = BAUM_DISPLAY;
    size_t used = 2;
    for (size_t i = 0; i < count; ++i) {
        out[used++] = cells[i];
        if (cells[i] == BAUM_ESC)
            out[used++] = BAUM_ESC;
    }
    return used;
}
