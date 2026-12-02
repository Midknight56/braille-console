/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include "screen_model.h"

#include <stdbool.h>
#include <stdlib.h>
#include <string.h>

enum parse_state { TEXT, ESCAPE, ESC_INTERMEDIATE, CSI, STRING, STRING_ESCAPE };

struct position {
    size_t row, column;
    bool wrap;
};

struct page {
    uint32_t *cells;
    struct position cursor, saved;
    size_t top, bottom;
};

struct brl_screen {
    size_t rows, columns;
    struct page primary, alternate;
    struct page *active;
    enum parse_state state;
    size_t params[16], param;
    unsigned utf_left;
    uint32_t scalar, minimum;
    bool private, unsupported, string_bell;
    bool application_cursor, cursor_visible, autowrap, insert, origin;
};

static size_t smaller(size_t a, size_t b)
{
    return a < b ? a : b;
}

static uint32_t *row_cells(const struct brl_screen *screen, size_t row)
{
    return screen->active->cells + row * screen->columns;
}

static void blank(uint32_t *cells, size_t count)
{
    for (size_t i = 0; i < count; ++i)
        cells[i] = ' ';
}

static void reset_page(struct brl_screen *screen, struct page *page)
{
    blank(page->cells, screen->rows * screen->columns);
    page->cursor = (struct position){0};
    page->saved = page->cursor;
    page->top = 0;
    page->bottom = screen->rows - 1;
}

static void reset_modes(struct brl_screen *screen)
{
    screen->application_cursor = false;
    screen->cursor_visible = true;
    screen->autowrap = true;
    screen->insert = false;
    screen->origin = false;
}

struct brl_screen *brl_screen_create(size_t rows, size_t columns)
{
    if (!rows || !columns || rows > SIZE_MAX / sizeof(uint32_t) / columns)
        return NULL;
    struct brl_screen *screen = calloc(1, sizeof *screen);
    if (!screen)
        return NULL;
    screen->primary.cells = malloc(rows * columns * sizeof(uint32_t));
    screen->alternate.cells = malloc(rows * columns * sizeof(uint32_t));
    if (!screen->primary.cells || !screen->alternate.cells) {
        brl_screen_destroy(screen);
        return NULL;
    }
    screen->rows = rows;
    screen->columns = columns;
    screen->active = &screen->primary;
    reset_page(screen, &screen->primary);
    reset_page(screen, &screen->alternate);
    reset_modes(screen);
    return screen;
}

void brl_screen_destroy(struct brl_screen *screen)
{
    if (screen) {
        free(screen->primary.cells);
        free(screen->alternate.cells);
        free(screen);
    }
}

const uint32_t *brl_screen_line(const struct brl_screen *screen, size_t row)
{
    return row < screen->rows ? row_cells(screen, row) : NULL;
}

void brl_screen_cursor(const struct brl_screen *screen, size_t *row, size_t *column)
{
    if (row)
        *row = screen->active->cursor.row;
    if (column)
        *column = screen->active->cursor.column;
}

bool brl_screen_application_cursor(const struct brl_screen *screen)
{
    return screen->application_cursor;
}

bool brl_screen_cursor_visible(const struct brl_screen *screen)
{
    return screen->cursor_visible;
}

/* Move one range of rows within the page and blank the newly exposed rows. */
static void scroll(struct brl_screen *screen, size_t top, size_t bottom,
                   size_t count, bool down)
{
    size_t height = bottom - top + 1;
    count = smaller(count, height);
    size_t retained = (height - count) * screen->columns;
    uint32_t *start = row_cells(screen, top);
    uint32_t *shift = row_cells(screen, top + count);
    if (down) {
        memmove(shift, start, retained * sizeof *start);
        blank(start, count * screen->columns);
    } else {
        memmove(start, shift, retained * sizeof *start);
        blank(start + retained, count * screen->columns);
    }
}

static void index_line(struct brl_screen *screen, bool reverse)
{
    struct page *page = screen->active;
    struct position *cursor = &page->cursor;
    if (cursor->row == (reverse ? page->top : page->bottom))
        scroll(screen, page->top, page->bottom, 1, reverse);
    else if (reverse && cursor->row)
        --cursor->row;
    else if (!reverse && cursor->row < screen->rows - 1)
        ++cursor->row;
    cursor->wrap = false;
}

static void shift_cells(struct brl_screen *screen, size_t count, bool insert)
{
    struct position cursor = screen->active->cursor;
    uint32_t *start = row_cells(screen, cursor.row) + cursor.column;
    size_t rest = screen->columns - cursor.column;
    count = smaller(count, rest);
    size_t retained = rest - count;
    if (insert) {
        memmove(start + count, start, retained * sizeof *start);
        blank(start, count);
    } else {
        memmove(start, start + count, retained * sizeof *start);
        blank(start + retained, count);
    }
}

static void put_scalar(struct brl_screen *screen, uint32_t scalar)
{
    struct position *cursor = &screen->active->cursor;
    if (cursor->wrap) {
        index_line(screen, false);
        cursor->column = 0;
    }
    if (screen->insert)
        shift_cells(screen, 1, true);
    row_cells(screen, cursor->row)[cursor->column] = scalar;
    if (cursor->column < screen->columns - 1)
        ++cursor->column;
    else
        cursor->wrap = screen->autowrap;
}

static void erase(struct brl_screen *screen, size_t mode, bool display)
{
    struct position cursor = screen->active->cursor;
    size_t base = display ? 0 : cursor.row * screen->columns;
    size_t count = display ? screen->rows * screen->columns : screen->columns;
    size_t offset = cursor.row * screen->columns + cursor.column - base;
    uint32_t *cells = screen->active->cells + base;
    switch (mode) {
        case 0: blank(cells + offset, count - offset); break;
        case 1: blank(cells, offset + 1); break;
        case 2: blank(cells, count); break;
    }
}

static void place_cursor(struct brl_screen *screen, size_t row, size_t column)
{
    struct page *page = screen->active;
    size_t top = screen->origin ? page->top : 0;
    size_t bottom = screen->origin ? page->bottom : screen->rows - 1;
    page->cursor = (struct position){
        top + smaller(row, bottom - top), smaller(column, screen->columns - 1), false
    };
}

static void move_cursor(struct brl_screen *screen, uint8_t action, size_t count)
{
    struct page *page = screen->active;
    struct position *cursor = &page->cursor;
    const bool inside = cursor->row >= page->top && cursor->row <= page->bottom;
    const size_t top = inside ? page->top : 0;
    const size_t bottom = inside ? page->bottom : screen->rows - 1;
    switch (action) {
        case 'F': cursor->column = 0; /* fall through */
        case 'A': cursor->row -= smaller(count, cursor->row - top); break;
        case 'E': cursor->column = 0; /* fall through */
        case 'B':
        case 'e': cursor->row += smaller(count, bottom - cursor->row); break;
        case 'C':
        case 'a': cursor->column += smaller(count, screen->columns - 1 - cursor->column); break;
        case 'D': cursor->column -= smaller(count, cursor->column); break;
    }
    cursor->wrap = false;
}

static void set_mode(struct brl_screen *screen, size_t mode, bool on)
{
    if (!screen->private) {
        if (mode == 4)
            screen->insert = on;
        return;
    }
    struct page *page = screen->active;
    switch (mode) {
        case 1: screen->application_cursor = on; break;
        case 6:
            screen->origin = on;
            place_cursor(screen, 0, 0);
            break;
        case 7:
            screen->autowrap = on;
            if (!on)
                page->cursor.wrap = false;
            break;
        case 25: screen->cursor_visible = on; break;
        case 1048:
            if (on)
                page->saved = page->cursor;
            else
                page->cursor = page->saved;
            break;
        case 47:
        case 1047:
        case 1049:
            if (on && page == &screen->primary) {
                screen->active = &screen->alternate;
                reset_page(screen, screen->active);
            } else if (!on) {
                screen->active = &screen->primary;
            }
            break;
    }
}

static void run_csi(struct brl_screen *screen, uint8_t action)
{
    if (screen->unsupported)
        return;
    if (action == 'h' || action == 'l') {
        for (size_t i = 0; i <= screen->param; ++i)
            set_mode(screen, screen->params[i], action == 'h');
        return;
    }
    if (screen->private)
        return;
    struct page *page = screen->active;
    struct position *cursor = &page->cursor;
    size_t value = screen->params[0];
    size_t second = screen->params[1];
    size_t count = value ? value : 1;
    switch (action) {
        case 'A': case 'B': case 'C': case 'D': case 'E': case 'F':
        case 'a': case 'e':
            move_cursor(screen, action, count);
            break;
        case 'G': case '\x60':
            cursor->column = smaller(count - 1, screen->columns - 1);
            cursor->wrap = false;
            break;
        case 'H': case 'f':
            place_cursor(screen, count - 1, second ? second - 1 : 0);
            break;
        case 'd':
            place_cursor(screen, count - 1, cursor->column);
            break;
        case 'J': case 'K':
            erase(screen, value, action == 'J');
            cursor->wrap = false;
            break;
        case '@': case 'P':
            shift_cells(screen, count, action == '@');
            cursor->wrap = false;
            break;
        case 'X':
            blank(row_cells(screen, cursor->row) + cursor->column,
                  smaller(count, screen->columns - cursor->column));
            cursor->wrap = false;
            break;
        case 'L': case 'M':
            if (cursor->row >= page->top && cursor->row <= page->bottom)
                scroll(screen, cursor->row, page->bottom, count, action == 'L');
            cursor->wrap = false;
            break;
        case 'S': case 'T':
            scroll(screen, page->top, page->bottom, count, action == 'T');
            break;
        case 'r': {
            size_t top = count - 1;
            size_t bottom = second ? smaller(second - 1, screen->rows - 1) : screen->rows - 1;
            if (top < bottom) {
                page->top = top;
                page->bottom = bottom;
                place_cursor(screen, 0, 0);
            }
            break;
        }
        case 's': page->saved = *cursor; break;
        case 'u': *cursor = page->saved; break;
    }
}

static void parse_csi(struct brl_screen *screen, uint8_t byte)
{
    if (byte >= '0' && byte <= '9') {
        size_t *value = &screen->params[screen->param];
        size_t digit = byte - '0';
        *value = *value > (SIZE_MAX - digit) / 10 ? SIZE_MAX : *value * 10 + digit;
    } else if (byte == ';' && screen->param < sizeof screen->params / sizeof *screen->params - 1) {
        ++screen->param;
    } else if (byte == '?' && !screen->param && !screen->params[0]) {
        screen->private = true;
    } else if (byte >= 0x40 && byte <= 0x7e) {
        run_csi(screen, byte);
        screen->state = TEXT;
    } else {
        screen->unsupported = true;
    }
}

static void parse_escape(struct brl_screen *screen, uint8_t byte)
{
    struct page *page = screen->active;
    screen->state = TEXT;
    switch (byte) {
        case '[':
            screen->state = CSI;
            memset(screen->params, 0, sizeof screen->params);
            screen->param = 0;
            screen->private = false;
            screen->unsupported = false;
            break;
        case ']': case 'P': case '^': case '_': case 'X':
            screen->state = STRING;
            screen->string_bell = byte == ']';
            break;
        case '7': page->saved = page->cursor; break;
        case '8': page->cursor = page->saved; break;
        case 'D': index_line(screen, false); break;
        case 'E': page->cursor.column = 0; index_line(screen, false); break;
        case 'M': index_line(screen, true); break;
        case 'c':
            screen->active = &screen->primary;
            reset_page(screen, screen->active);
            reset_modes(screen);
            break;
        default:
            if (byte >= 0x20 && byte <= 0x2f)
                screen->state = ESC_INTERMEDIATE;
            break;
    }
}

static void run_control(struct brl_screen *screen, uint8_t byte)
{
    struct position *cursor = &screen->active->cursor;
    switch (byte) {
        case '\r': cursor->column = 0; cursor->wrap = false; break;
        case '\n': case '\v': case '\f': index_line(screen, false); break;
        case '\b':
            if (cursor->column)
                --cursor->column;
            cursor->wrap = false;
            break;
        case '\t':
            cursor->column += smaller(8 - cursor->column % 8, screen->columns - 1 - cursor->column);
            cursor->wrap = false;
            break;
    }
}

static void feed_byte(struct brl_screen *screen, uint8_t byte)
{
    if (screen->utf_left) {
        if (byte >= 0x80 && byte <= 0xbf) {
            screen->scalar = (screen->scalar << 6) | (byte & 0x3f);
            if (!--screen->utf_left) {
                uint32_t cp = screen->scalar;
                if (cp < screen->minimum || cp > 0x10ffff || (cp >= 0xd800 && cp <= 0xdfff))
                    cp = 0xfffd;
                put_scalar(screen, cp);
            }
            return;
        }
        screen->utf_left = 0;
        put_scalar(screen, 0xfffd);
    }
    if (byte == 0x18 || byte == 0x1a) {
        screen->state = TEXT;
        return;
    }
    if (screen->state == STRING || screen->state == STRING_ESCAPE) {
        if ((screen->state == STRING_ESCAPE && byte == '\\') ||
            (screen->string_bell && byte == '\a'))
            screen->state = TEXT;
        else
            screen->state = byte == 0x1b ? STRING_ESCAPE : STRING;
        return;
    }
    if (byte == 0x1b) {
        screen->state = ESCAPE;
    } else if (byte < 0x20) {
        run_control(screen, byte);
    } else if (byte == 0x7f) {
        return;
    } else if (screen->state == CSI) {
        parse_csi(screen, byte);
    } else if (screen->state == ESCAPE) {
        parse_escape(screen, byte);
    } else if (screen->state == ESC_INTERMEDIATE) {
        if (byte >= 0x30)
            screen->state = TEXT;
    } else if (byte < 0x80) {
        put_scalar(screen, byte);
    } else if (byte >= 0xc2 && byte <= 0xdf) {
        screen->utf_left = 1;
        screen->scalar = byte & 0x1f;
        screen->minimum = 0x80;
    } else if (byte >= 0xe0 && byte <= 0xef) {
        screen->utf_left = 2;
        screen->scalar = byte & 0x0f;
        screen->minimum = 0x800;
    } else if (byte >= 0xf0 && byte <= 0xf4) {
        screen->utf_left = 3;
        screen->scalar = byte & 0x07;
        screen->minimum = 0x10000;
    } else {
        put_scalar(screen, 0xfffd);
    }
}

void brl_screen_feed(struct brl_screen *screen, const uint8_t *bytes, size_t count)
{
    for (size_t i = 0; i < count; ++i)
        feed_byte(screen, bytes[i]);
}
