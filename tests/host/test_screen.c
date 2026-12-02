/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "screen_model.h"

#define CHECK(condition) do { \
    if (!(condition)) { \
        fprintf(stderr, "FAIL screen: line %d: %s\n", __LINE__, #condition); \
        exit(EXIT_FAILURE); \
    } \
} while (0)

static void feed(struct brl_screen *screen, const char *bytes)
{
    brl_screen_feed(screen, (const uint8_t *)bytes, strlen(bytes));
}

static void cursor(const struct brl_screen *screen, size_t row, size_t column)
{
    size_t actual_row, actual_column;
    brl_screen_cursor(screen, &actual_row, &actual_column);
    CHECK(actual_row == row && actual_column == column);
}

static void line(const struct brl_screen *screen, size_t row, const char *expected)
{
    const uint32_t *cells = brl_screen_line(screen, row);
    CHECK(cells != NULL);
    for (size_t col = 0; expected[col]; ++col)
        CHECK(cells[col] == (uint8_t)expected[col]);
}

int main(void)
{
    CHECK(brl_screen_create(0, 8) == NULL);
    CHECK(brl_screen_create(3, SIZE_MAX) == NULL);
    struct brl_screen *screen = brl_screen_create(4, 8);
    CHECK(screen != NULL);
    cursor(screen, 0, 0);
    line(screen, 0, "        ");
    CHECK(brl_screen_line(screen, 4) == NULL);

    feed(screen, "alpha\r\nbeta\r\ngamma");
    feed(screen, "\033");
    feed(screen, "[2;");
    cursor(screen, 2, 5);
    feed(screen, "3H!");
    cursor(screen, 1, 3);
    line(screen, 1, "be!a    ");
    feed(screen, "\033[1K");
    line(screen, 1, "        ");
    feed(screen, "\033[2;1H\xc3");
    cursor(screen, 1, 0);
    feed(screen, "\xa9\xf0\x9f");
    CHECK(brl_screen_line(screen, 1)[0] == 0xe9);
    feed(screen, "\x98\x80\xe2z");
    const uint32_t *cells = brl_screen_line(screen, 1);
    CHECK(cells[1] == 0x1f600 && cells[2] == 0xfffd && cells[3] == 'z');

    feed(screen, "\033]0;title\033");
    feed(screen, "\\k\033[31");
    feed(screen, "mL\033(B");
    cursor(screen, 1, 6);
    CHECK(brl_screen_line(screen, 1)[4] == 'k' && brl_screen_line(screen, 1)[5] == 'L');

    feed(screen, "\033[2J\033[Habcdefgh");
    cursor(screen, 0, 7);
    feed(screen, "i\t\b*");
    line(screen, 0, "abcdefgh");
    line(screen, 1, "i     * ");
    cursor(screen, 1, 7);

    feed(screen, "\033[2;2H\033[@XY\033[P");
    line(screen, 1, "iXY   * ");
    feed(screen, "mn\033[2D\033[2X");
    line(screen, 1, "iXY   * ");
    feed(screen, "\033[4;1Htail\r\nlast");
    line(screen, 0, "iXY   * ");
    line(screen, 2, "tail    ");
    line(screen, 3, "last    ");
    cursor(screen, 3, 4);

    feed(screen, "\033[?1049");
    feed(screen, "h\033[Hedit");
    line(screen, 0, "edit    ");
    line(screen, 3, "        ");
    feed(screen, "\033[?1049l");
    line(screen, 3, "last    ");
    cursor(screen, 3, 4);

    feed(screen, "\033[2;3r\033[3;1H\n");
    line(screen, 0, "iXY   * ");
    line(screen, 1, "tail    ");
    line(screen, 2, "        ");
    line(screen, 3, "last    ");
    feed(screen, "\033[2;1H\033M");
    line(screen, 1, "        ");
    line(screen, 2, "tail    ");

    CHECK(!brl_screen_application_cursor(screen));
    CHECK(brl_screen_cursor_visible(screen));
    feed(screen, "\033[?1;");
    feed(screen, "7h\033[?25l");
    CHECK(brl_screen_application_cursor(screen));
    CHECK(!brl_screen_cursor_visible(screen));
    feed(screen, "\033[?1l\033[?25h");
    CHECK(!brl_screen_application_cursor(screen));
    CHECK(brl_screen_cursor_visible(screen));
    feed(screen, "\033[999999999999999999999999999C");
    cursor(screen, 1, 7);

    brl_screen_destroy(screen);
    puts("PASS screen: split sequences, cells, cursor and scrolling");
    return EXIT_SUCCESS;
}
