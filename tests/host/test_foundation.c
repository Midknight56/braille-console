/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include "baum.h"
#include "tables.h"
#include "screen_model.h"
#include <stdio.h>
#include <string.h>

static int display_frame(void)
{
    const uint8_t cells[] = {1, 3, 9, 0x1b};
    const uint8_t expected[] = {0x1b, 1, 1, 3, 9, 0x1b, 0x1b};
    uint8_t out[sizeof expected];
    size_t n = baum_encode_display(cells, sizeof cells, out, sizeof out);
    return n == sizeof expected && memcmp(out, expected, n) == 0;
}

static int short_buffer(void)
{
    uint8_t dot = 0x1b;
    uint8_t out[] = {9, 9, 9};
    return baum_encode_display(&dot, 1, out, sizeof out) == 0 &&
           memcmp(out, (uint8_t[]){9, 9, 9}, sizeof out) == 0;
}

int main(void)
{
    struct { const char *name; int (*run)(void); } tests[] = {
        {"display packet and doubled escape", display_frame},
        {"short buffer stays intact", short_buffer},
    };
    int failures = 0;
    for (size_t i = 0; i < sizeof tests / sizeof tests[0]; ++i) {
        int ok = tests[i].run();
        printf("%s %s\n", ok ? "PASS" : "FAIL", tests[i].name);
        failures += !ok;
    }
    return failures != 0;
}
