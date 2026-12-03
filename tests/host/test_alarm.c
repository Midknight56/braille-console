/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#define BRLALERT_HOST_TEST
#include "../../tools/brlalert.c"
#include <assert.h>
#include <stdio.h>

static void check_row(const char *input, size_t bytes, size_t columns,
                      const char *expected)
{
    char row[4 * 80 + 1];
    size_t length = alarm_text(row, columns, input, bytes);
    assert(length == strlen(expected));
    assert(strcmp(row, expected) == 0);
}

int main(void)
{
    for (unsigned severity = 0; severity < 8; ++severity) {
        assert(alarm_matches(severity, 1) == (severity <= 1));
        assert(alarm_matches(severity, 3) == (severity <= 3));
    }
    assert(!alarm_matches(8, 7));
    char long_line[90];
    memset(long_line, 'a', sizeof long_line);
    char expected[81] = "ALARM: ";
    memset(expected + 7, 'a', 73);
    check_row(long_line, sizeof long_line, 80, expected);
    expected[40] = 0;
    check_row(long_line, sizeof long_line, 40, expected);
    check_row("caf\xc3\xa9!", 6, 11, "ALARM: caf\xc3\xa9");
    check_row("a\n\t\xff" "b\0hidden", 12, 40, "ALARM: a  ?b");
    check_row("\xed\xa0\x80", 3, 8, "ALARM: ?");
    check_row("", 0, 3, "ALA");
    puts("PASS alarm host. Severity and row clipping, including UTF-8.");
    return 0;
}
