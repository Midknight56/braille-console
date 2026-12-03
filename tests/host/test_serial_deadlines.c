/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define BRL_SERIAL_HOST_TEST
#include "../../src/qnx/brl_resmgr.c"

static uint8_t output[8];
static size_t output_size;
static size_t quota;

int serial_write(int fd, const uint8_t *bytes, size_t count, size_t *sent)
{
    assert(fd == 5);
    *sent = count < quota ? count : quota;
    assert(output_size + *sent <= sizeof output);
    memcpy(output + output_size, bytes, *sent);
    output_size += *sent;
    return *sent == count ? 0 : EAGAIN;
}

int main(void)
{
    const uint64_t start = 123;
    const uint64_t silent_at = start + SERIAL_SILENCE_NS;
    struct serial_watch watch = {.last_input = start};
    assert(!serial_silence_check(&watch, silent_at - 1));
    assert(serial_silence_check(&watch, silent_at));
    assert(watch.silent);
    assert(!serial_silence_check(&watch, silent_at + 1));
    assert(serial_receive(&watch, silent_at + 2));
    assert(!serial_receive(&watch, silent_at + 3));
    assert(!watch.silent);
    assert(!serial_silence_check(&watch, silent_at + 3 + SERIAL_SILENCE_NS - 1));
    assert(serial_silence_check(&watch, silent_at + 3 + SERIAL_SILENCE_NS));
    puts("PASS serial silence: one transition per idle period, renewed by input");

    const uint8_t first[] = {0x1b, 0x01, 0x11};
    const uint8_t second[] = {0x1b, 0x01, 0x22};
    const uint64_t due = start + ROW_REFRESH_NS;
    struct serial_row row = {0};
    assert(!serial_row_due(&row, start));
    assert(serial_row_queue(&row, first, sizeof first));
    assert(serial_row_queue(&row, second, sizeof second));
    quota = 1;
    assert(serial_row_send(&row, 5, start) == EAGAIN);
    assert(!serial_row_queue(&row, first, sizeof first));
    assert(!serial_row_due(&row, due - 1));
    assert(serial_row_due(&row, due));
    quota = 0;
    assert(serial_row_send(&row, 5, due) == EAGAIN);
    assert(!serial_row_due(&row, due + ROW_REFRESH_NS - 1));
    assert(serial_row_due(&row, due + ROW_REFRESH_NS));
    quota = sizeof second;
    assert(serial_row_send(&row, 5, due + ROW_REFRESH_NS) == 0);
    assert(output_size == sizeof second && memcmp(output, second, sizeof second) == 0);
    assert(!serial_row_due(&row, due + 2 * ROW_REFRESH_NS));
    assert(serial_row_queue(&row, first, sizeof first));
    puts("PASS row deadline: retry at expiry, preserve partial frame, stop after delivery");
}
