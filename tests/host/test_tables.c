/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include "tables.h"

static size_t unhex(const char *hex, uint8_t *bytes)
{
    size_t length = strlen(hex);
    assert(length % 2 == 0);
    for (size_t i = 0; i < length / 2; ++i) {
        unsigned byte;
        assert(sscanf(hex + 2 * i, "%2x", &byte) == 1);
        bytes[i] = (uint8_t)byte;
    }
    return length / 2;
}

static void check_row(enum brl_table table, const char *input, size_t length,
                      const uint8_t *expected, size_t cells)
{
    uint8_t out[64];
    uint8_t untouched[sizeof out];
    memset(untouched, 0xa5, sizeof untouched);
    memcpy(out, untouched, sizeof out);
    size_t count = 999;
    assert(brl_text_to_dots(table, input, length, NULL, 0, &count) == 0);
    assert(count == cells);
    if (cells) {
        assert(brl_text_to_dots(table, input, length, out, cells - 1, &count)
               == ENOSPC);
        assert(count == cells);
        assert(memcmp(out, untouched, sizeof out) == 0);
    }
    assert(brl_text_to_dots(table, input, length, out, cells, &count) == 0);
    assert(count == cells);
    assert(memcmp(out, expected, cells) == 0);
    assert(memcmp(out + cells, untouched + cells, sizeof out - cells) == 0);
}

static void check_errors(enum brl_table table)
{
    const char *invalid[] = {
        "a\x80", "a\xc0\xaf", "a\xc2", "a\xe2\x82", "a\xe2\x28\xa1",
        "a\xe0\x80\x80", "a\xed\xa0\x80", "a\xf0\x80\x80\x80",
        "a\xf4\x90\x80\x80", "a\xf5\x80\x80\x80", "a\xff",
    };
    for (size_t i = 0; i < sizeof invalid / sizeof invalid[0]; ++i) {
        uint8_t out[] = {0xa5, 0xa5};
        size_t count = 0;
        size_t length = strlen(invalid[i]);
        assert(brl_text_to_dots(table, invalid[i], length, NULL, 0, &count)
               == EILSEQ);
        assert(brl_text_to_dots(table, invalid[i], length, out, 0, &count)
               == EILSEQ);
        assert(out[0] == 0xa5 && out[1] == 0xa5);
    }
    const char empty[] = "";
    const uint8_t blank[] = {0};
    check_row(table, empty, 0, blank, 0);
}

int main(int argc, char **argv)
{
    assert(argc == 2);
    FILE *fixtures = fopen(argv[1], "r");
    assert(fixtures);
    char row[512];
    unsigned checked = 0;
    while (fgets(row, sizeof row, fixtures)) {
        if (row[0] == '#')
            continue;
        char text_hex[129], computer_hex[81], english_hex[81];
        assert(sscanf(row, "%128s %80s %80s", text_hex, computer_hex, english_hex)
               == 3);
        uint8_t input[64], computer[40], english[40];
        size_t length = unhex(text_hex, input);
        size_t computer_cells = unhex(computer_hex, computer);
        size_t english_cells = unhex(english_hex, english);
        check_row(BRL_COMPUTER_8, (const char *)input, length, computer,
                  computer_cells);
        check_row(BRL_ENGLISH_UNCONTRACTED, (const char *)input, length, english,
                  english_cells);
        ++checked;
    }
    assert(!ferror(fixtures));
    fclose(fixtures);
    assert(checked == 200);
    check_errors(BRL_COMPUTER_8);
    check_errors(BRL_ENGLISH_UNCONTRACTED);
    size_t count = 0;
    assert(brl_text_to_dots((enum brl_table)99, "a", 1, NULL, 0, &count)
           == EINVAL);
    puts("PASS T3 host: 200 strings in both tables, buffer and UTF8 errors");
    return 0;
}
