/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include "tables.h"
#include <errno.h>

/* Dot 1 is the low bit. See tables/README.md for the table sources. */
static const uint8_t computer_ascii[] = {
    0x00, 0x2e, 0x10, 0x3c, 0x2b, 0x29, 0x2f, 0x04,
    0x37, 0x3e, 0x21, 0x2c, 0x20, 0x24, 0x28, 0x0c,
    0x34, 0x02, 0x06, 0x12, 0x32, 0x22, 0x16, 0x36,
    0x26, 0x14, 0x31, 0x30, 0x23, 0x3f, 0x1c, 0x39,
    0x48, 0x41, 0x43, 0x49, 0x59, 0x51, 0x4b, 0x5b,
    0x53, 0x4a, 0x5a, 0x45, 0x47, 0x4d, 0x5d, 0x55,
    0x4f, 0x5f, 0x57, 0x4e, 0x5e, 0x65, 0x67, 0x7a,
    0x6d, 0x7d, 0x75, 0x6a, 0x73, 0x7b, 0x58, 0x38,
    0x08, 0x01, 0x03, 0x09, 0x19, 0x11, 0x0b, 0x1b,
    0x13, 0x0a, 0x1a, 0x05, 0x07, 0x0d, 0x1d, 0x15,
    0x0f, 0x1f, 0x17, 0x0e, 0x1e, 0x25, 0x27, 0x3a,
    0x2d, 0x3d, 0x35, 0x2a, 0x33, 0x3b, 0x18,
};

static const uint8_t computer_latin1[] = {
    0x00, 0x6e, 0x6b, 0x7c, 0x69, 0x6f, 0x71, 0x54,
    0x50, 0x76, 0x80, 0x63, 0x72, 0x64, 0x66, 0x62,
    0x74, 0x6c, 0x46, 0x52, 0x44, 0x70, 0x56, 0x68,
    0x60, 0x42, 0x40, 0x5c, 0x77, 0x7f, 0x7e, 0x79,
    0xd6, 0xe1, 0xc2, 0xd0, 0xef, 0xdc, 0xc4, 0xec,
    0xf6, 0xe3, 0xc6, 0xff, 0xe6, 0xe9, 0xd2, 0xf7,
    0xe0, 0xe8, 0xd4, 0xf9, 0xf2, 0xf0, 0xee, 0x61,
    0xcc, 0xf4, 0xf1, 0xe2, 0xfe, 0xeb, 0xe4, 0xfc,
    0x96, 0xa1, 0x82, 0x90, 0xaf, 0x9c, 0x84, 0xac,
    0xb6, 0xa3, 0x86, 0xbf, 0xa6, 0xa9, 0x92, 0xb7,
    0xa0, 0xa8, 0x94, 0xb9, 0xb2, 0xb0, 0xae, 0x4c,
    0x8c, 0xb4, 0xb1, 0xa2, 0xbe, 0xab, 0xa4, 0xbc,
};

/* The second cell is zero for punctuation that takes just one cell. */
static const uint8_t english_marks[127][2] = {
    [' '] = {0x00}, ['!'] = {0x16}, ['"'] = {0x20, 0x36},
    ['#'] = {0x38, 0x39}, ['$'] = {0x08, 0x0e}, ['%'] = {0x28, 0x34},
    ['&'] = {0x08, 0x2f}, ['\''] = {0x04}, ['('] = {0x10, 0x23},
    [')'] = {0x10, 0x1c}, ['*'] = {0x10, 0x14}, ['+'] = {0x10, 0x16},
    [','] = {0x02}, ['-'] = {0x24}, ['.'] = {0x32}, ['/'] = {0x38, 0x0c},
    [':'] = {0x12}, [';'] = {0x06}, ['<'] = {0x08, 0x23},
    ['='] = {0x10, 0x36}, ['>'] = {0x08, 0x1c}, ['?'] = {0x26},
    ['@'] = {0x08, 0x01}, ['['] = {0x28, 0x23}, ['\\'] = {0x38, 0x21},
    [']'] = {0x28, 0x1c}, ['^'] = {0x08, 0x22}, ['_'] = {0x28, 0x24},
    ['`'] = {0x28, 0x21}, ['{'] = {0x38, 0x23}, ['|'] = {0x38, 0x33},
    ['}'] = {0x38, 0x1c}, ['~'] = {0x08, 0x14},
};

static int next_utf8(const unsigned char **text, size_t *remaining, uint32_t *ch)
{
    const unsigned char *s = *text;
    uint32_t value = s[0];
    uint32_t minimum = 0;
    size_t width = 1;
    if (value >= 0xc2 && value <= 0xdf) {
        width = 2;
        minimum = 0x80;
        value &= 0x1f;
    } else if (value >= 0xe0 && value <= 0xef) {
        width = 3;
        minimum = 0x800;
        value &= 0x0f;
    } else if (value >= 0xf0 && value <= 0xf4) {
        width = 4;
        minimum = 0x10000;
        value &= 0x07;
    } else if (value >= 0x80) {
        return EILSEQ;
    }
    if (width > *remaining)
        return EILSEQ;
    for (size_t i = 1; i < width; ++i) {
        if ((s[i] & 0xc0) != 0x80)
            return EILSEQ;
        value = (value << 6) | (s[i] & 0x3f);
    }
    if (value < minimum || value > 0x10ffff ||
        (value >= 0xd800 && value <= 0xdfff))
        return EILSEQ;
    *text += width;
    *remaining -= width;
    *ch = value;
    return 0;
}

static uint8_t computer_cell(uint32_t ch)
{
    if (ch >= ' ' && ch <= '~')
        return computer_ascii[ch - ' '];
    if (ch >= 0xa0 && ch <= 0xff)
        return computer_latin1[ch - 0xa0];
    return computer_ascii['?' - ' '];
}

struct english_state {
    int numeric;
    int capitals;
};

static size_t english_cells(struct english_state *state, uint32_t ch,
                            unsigned char next, uint8_t cells[3])
{
    size_t count = 0;
    const int capital = ch >= 'A' && ch <= 'Z';
    const int lowercase = ch >= 'a' && ch <= 'z';
    if (state->capitals && lowercase) {
        cells[count++] = 0x20;
        cells[count++] = 0x04;
    }
    if (!capital)
        state->capitals = 0;
    if (capital && !state->capitals) {
        cells[count++] = 0x20;
        if (next >= 'A' && next <= 'Z') {
            cells[count++] = 0x20;
            state->capitals = 1;
        }
    }
    if (capital || lowercase) {
        if (state->numeric && ch >= 'a' && ch <= 'j')
            cells[count++] = 0x30;
        state->numeric = 0;
        cells[count++] = computer_cell(capital ? ch + ('a' - 'A') : ch);
    } else if (ch >= '0' && ch <= '9') {
        if (!state->numeric)
            cells[count++] = 0x3c;
        state->numeric = 1;
        cells[count++] = computer_cell(ch == '0' ? 'j' : 'a' + ch - '1');
    } else {
        uint32_t mark = ch >= ' ' && ch <= '~' ? ch : '?';
        state->numeric = state->numeric && (ch == '.' || ch == ',');
        cells[count++] = english_marks[mark][0];
        if (english_marks[mark][1])
            cells[count++] = english_marks[mark][1];
    }
    return count;
}

static int convert(enum brl_table table, const unsigned char *text, size_t length,
                   uint8_t *out, size_t *count)
{
    size_t total = 0;
    struct english_state state = {0};
    while (length) {
        uint32_t ch;
        int status = next_utf8(&text, &length, &ch);
        if (status)
            return status;
        uint8_t cells[3];
        size_t size = 1;
        if (table == BRL_COMPUTER_8)
            cells[0] = computer_cell(ch);
        else
            size = english_cells(&state, ch, length ? *text : 0, cells);
        if (out) {
            for (size_t i = 0; i < size; ++i)
                out[total + i] = cells[i];
        }
        total += size;
    }
    *count = total;
    return 0;
}

int brl_text_to_dots(enum brl_table table, const char *text, size_t length,
                     uint8_t *out, size_t capacity, size_t *count)
{
    if ((table != BRL_COMPUTER_8 && table != BRL_ENGLISH_UNCONTRACTED) ||
        (!text && length) || !count)
        return EINVAL;
    const unsigned char *bytes = (const unsigned char *)text;
    int status = convert(table, bytes, length, NULL, count);
    if (status || !out)
        return status;
    if (*count > capacity)
        return ENOSPC;
    return convert(table, bytes, length, out, count);
}
