/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#ifndef BAUM_H
#define BAUM_H
#include <stddef.h>
#include <stdint.h>
#include "brl.h"

/* Wire facts for the serial Vario profile. Source columns below:
 * Q = QEMU 10.1.2, chardev/baum.c
 * B = BRLTTY e533a4e635e8063c69b864e18eabc21429de0010,
 *     Drivers/Braille/Baum/braille.c
 * Frames start with ESC and a command byte. Double each ESC inside data.
 * Q 45,305..308,366..373; B 1214..1231,1364..1370. */
#define BAUM_ESC 0x1b
enum baum_request {
    BAUM_DISPLAY = 0x01,      /* Q 47 B 602: one byte per cell */
    BAUM_GET_VERSION = 0x05,  /* Q 48 B 603: no data */
    BAUM_GET_KEYS = 0x08,     /* Q 49 B 604: ignored by QEMU */
    BAUM_SET_MODE = 0x12,     /* Q 50 B 606: mode and setting */
    BAUM_SET_PROTOCOL = 0x15, /* Q 51 B 607: protocol selector */
    BAUM_GET_ID = 0x84,       /* Q 52 B 613: no data */
    BAUM_GET_SERIAL = 0x8a    /* Q 53 B 614: no data */
};
enum baum_response {
    BAUM_CELL_COUNT = 0x01,   /* Q 55 B 621: 1 byte */
    BAUM_VERSION = 0x05,      /* Q 56 B 622: 1 byte */
    BAUM_DISPLAY_KEYS = 0x24, /* Q 64 B 630: 1 byte, bit mask */
    BAUM_ROUTING_KEY = 0x27,  /* Q 67 B 633: 1 byte, one based; 0 releases */
    BAUM_ENTRY_KEYS = 0x33,   /* Q 73 B 639: 2 bytes */
    BAUM_ID = 0x84,           /* Q 77 B 645: 16 bytes */
    BAUM_SERIAL = 0x8a        /* Q 78 B 646: 8 bytes */
};
#define BAUM_MAX_CELLS 255
#define BAUM_WIRE_MAX (2 + 2 * BAUM_MAX_CELLS)
struct baum_packet { uint8_t code, length, data[BAUM_MAX_CELLS]; };
struct baum_decoder { struct baum_packet pending; uint8_t phase, expected; };
struct baum_keys { uint8_t display, routing, entry[2]; };

/* Encode exactly count cells. Both encoders return bytes written, or zero
 * without touching out for bad input or insufficient capacity. */
size_t baum_encode_display(const uint8_t *cells, size_t count,
                           uint8_t *out, size_t capacity);
size_t baum_encode_request(enum baum_request code, const uint8_t *data,
                           size_t length, uint8_t *out, size_t capacity);
/* Zero initialize both state structs. Feed one wire byte per call.
 * Return 1 with a complete response in out, 0 while waiting or resyncing. */
int baum_decode_byte(struct baum_decoder *state, uint8_t byte,
                     struct baum_packet *out);
/* Compare a key report with its previous state; releases precede presses.
 * Q 81..86,569..583: bits 1,4,3,5 of the display mask represent pan left,
 * pan right, line up and line down. Use BRL_DISPLAY_KEY(bit) for others.
 * Q 617..619: entry dots are in the second byte. Use BRL_ENTRY_KEY(0..7)
 * for its bits and BRL_ENTRY_KEY(8..15) for the first byte, low bit first.
 * Return event count, or -1 for insufficient space (state unchanged).
 * Non key packets return zero. All events from one report share time_ns. */
int baum_decode_keys(struct baum_keys *state, const struct baum_packet *packet,
                     uint64_t time_ns, struct brl_key_event *out, size_t capacity);
#endif
