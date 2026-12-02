/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include "baum.h"
#include <stdio.h>
#include <string.h>

#define CHECK(condition) do { \
    if (!(condition)) { \
        fprintf(stderr, "FAIL %s:%d: %s\n", __func__, __LINE__, #condition); \
        return 0; \
    } \
} while (0)

static int requests(void)
{
    const uint8_t cells[] = {0x01, 0x1b, 0x00};
    const uint8_t display[] = {0x1b, 0x01, 0x01, 0x1b, 0x1b, 0x00};
    const uint8_t mode[] = {0x1b, 0x12, 0x1b, 0x1b, 0x00};
    const uint8_t protocol[] = {0x1b, 0x15, 0x1b, 0x1b};
    const uint8_t queries[] = {0x05, 0x08, 0x84, 0x8a};
    uint8_t out[sizeof display];

    CHECK(baum_encode_display(cells, sizeof cells, out, sizeof out) == sizeof display);
    CHECK(memcmp(out, display, sizeof display) == 0);
    CHECK(baum_encode_request(BAUM_DISPLAY, cells, sizeof cells, out, sizeof out) == sizeof display);
    CHECK(memcmp(out, display, sizeof display) == 0);
    for (size_t i = 0; i < sizeof queries; ++i) {
        CHECK(baum_encode_request(queries[i], NULL, 0, out, 2) == 2);
        CHECK(out[0] == 0x1b && out[1] == queries[i]);
    }
    CHECK(baum_encode_request(BAUM_SET_MODE, cells + 1, 2, out, sizeof mode) == sizeof mode);
    CHECK(memcmp(out, mode, sizeof mode) == 0);
    CHECK(baum_encode_request(BAUM_SET_PROTOCOL, cells + 1, 1, out, sizeof protocol) == sizeof protocol);
    CHECK(memcmp(out, protocol, sizeof protocol) == 0);

    memset(out, 0x55, sizeof out);
    CHECK(baum_encode_display(cells, sizeof cells, out, sizeof out - 1) == 0);
    CHECK(baum_encode_request(BAUM_SET_MODE, cells + 1, 2, out, sizeof mode - 1) == 0);
    CHECK(baum_encode_request(BAUM_SET_MODE, cells, 1, out, sizeof out) == 0);
    CHECK(baum_encode_request(BAUM_SET_PROTOCOL, NULL, 1, out, sizeof out) == 0);
    CHECK(baum_encode_request(BAUM_GET_ID, cells, 1, out, sizeof out) == 0);
    CHECK(baum_encode_request(0xff, NULL, 0, out, sizeof out) == 0);
    for (size_t i = 0; i < sizeof out; ++i)
        CHECK(out[i] == 0x55);
    return 1;
}

struct frame {
    size_t end;
    struct baum_packet packet;
};

static int feed(const uint8_t *wire, size_t begin, size_t end,
                struct baum_decoder *decoder, const struct frame *frames,
                size_t count, size_t *next)
{
    for (size_t i = begin; i < end; ++i) {
        struct baum_packet packet;
        int complete = *next < count && frames[*next].end == i + 1;
        CHECK(baum_decode_byte(decoder, wire[i], &packet) == complete);
        if (complete) {
            const struct baum_packet *expected = &frames[(*next)++].packet;
            CHECK(packet.code == expected->code && packet.length == expected->length);
            CHECK(memcmp(packet.data, expected->data, expected->length) == 0);
        }
    }
    return 1;
}

static int packets(void)
{
    /* Version and keys from C1. Identity from C3. */
    const uint8_t wire[] = {
        0x1b, 0x05, 0x01,
        0x1b, 0x84, 0x42, 0x61, 0x75, 0x6d, 0x20, 0x56, 0x61, 0x72,
        0x69, 0x6f, 0x34, 0x30, 0x00, 0x00, 0x00, 0x00,
        0x1b, 0x24, 0x10, 0x1b, 0x24, 0x00, 0x1b, 0x27, 0x04, 0x1b, 0x27, 0x00,
        0x1b, 0x01, 0x1b, 0x1b,
        0x1b, 0x33, 0x1b, 0x1b, 0x1b, 0x1b,
        0x1b, 0x8a, '1', '2', '3', '4', '5', '6', '7', '8',
    };
    const struct frame frames[] = {
        {3, {BAUM_VERSION, 1, {1}}},
        {21, {BAUM_ID, 16, "Baum Vario40"}},
        {24, {BAUM_DISPLAY_KEYS, 1, {0x10}}},
        {27, {BAUM_DISPLAY_KEYS, 1, {0}}},
        {30, {BAUM_ROUTING_KEY, 1, {4}}},
        {33, {BAUM_ROUTING_KEY, 1, {0}}},
        {37, {BAUM_CELL_COUNT, 1, {0x1b}}},
        {43, {BAUM_ENTRY_KEYS, 2, {0x1b, 0x1b}}},
        {53, {BAUM_SERIAL, 8, "12345678"}},
    };
    const size_t count = sizeof frames / sizeof frames[0];
    for (size_t split = 0; split <= sizeof wire; ++split) {
        struct baum_decoder decoder = {0};
        size_t next = 0;
        CHECK(feed(wire, 0, split, &decoder, frames, count, &next));
        CHECK(feed(wire, split, sizeof wire, &decoder, frames, count, &next));
        CHECK(next == count);
    }
    return 1;
}

static int damaged_framing(void)
{
    const uint8_t wire[] = {
        0x05, 0x30, 0x1b, 0xff,
        0x1b, 0x84, 'B', 'a', 0x1b, 0xff, 'm',
        0x1b, 0x33, 0x10, 0x1b, 0x05, 0x01,
        0x1b, 0x1b, 0x27, 0x04,
    };
    const struct frame frames[] = {
        {17, {BAUM_VERSION, 1, {1}}},
        {21, {BAUM_ROUTING_KEY, 1, {4}}},
    };
    struct baum_decoder decoder = {0};
    size_t next = 0;
    CHECK(feed(wire, 0, sizeof wire, &decoder, frames, 2, &next));
    CHECK(next == 2);
    return 1;
}

static int event_is(const struct brl_key_event *event, uint16_t code,
                    uint8_t pressed, uint64_t time_ns)
{
    return event->code == code && event->pressed == pressed &&
           event->time_ns == time_ns && event->type == BRL_EVENT_KEY &&
           memcmp(event->reserved, (uint8_t[3]){0}, 3) == 0;
}

static int captured_keys(void)
{
    const uint8_t wire[] = {0x1b, 0x24, 0x10, 0x1b, 0x24, 0x00,
                            0x1b, 0x27, 0x04, 0x1b, 0x27, 0x00};
    const uint16_t codes[] = {BRL_PAN_RIGHT, BRL_PAN_RIGHT, BRL_ROUTING_KEY(3), BRL_ROUTING_KEY(3)};
    struct baum_decoder decoder = {0};
    struct baum_keys keys = {0};
    struct baum_packet packet;
    struct brl_key_event event;

    for (size_t i = 0; i < sizeof wire; ++i) {
        int ready = (i + 1) % 3 == 0;
        CHECK(baum_decode_byte(&decoder, wire[i], &packet) == ready);
        if (ready) {
            CHECK(baum_decode_keys(&keys, &packet, i, &event, 1) == 1);
            CHECK(event_is(&event, codes[i / 3], (i / 3) % 2 == 0, i));
            CHECK(baum_decode_keys(&keys, &packet, i, NULL, 0) == 0);
        }
    }
    return 1;
}

static int changed_keys(void)
{
    struct baum_keys keys = {0};
    struct brl_key_event events[16];
    struct baum_packet packet = {BAUM_DISPLAY_KEYS, 1, {0x34}};
    CHECK(baum_decode_keys(&keys, &packet, 100, events, 3) == 3);
    CHECK(event_is(&events[0], BRL_DISPLAY_KEY(2), 1, 100));
    CHECK(event_is(&events[1], BRL_PAN_RIGHT, 1, 100));
    CHECK(event_is(&events[2], BRL_LINE_DOWN, 1, 100));
    packet.data[0] = 0x1a;
    memset(events, 0x55, sizeof events);
    CHECK(baum_decode_keys(&keys, &packet, 101, events, 3) == -1);
    CHECK(keys.display == 0x34 && events[0].pressed == 0x55);
    CHECK(baum_decode_keys(&keys, &packet, 102, events, 4) == 4);
    CHECK(event_is(&events[0], BRL_DISPLAY_KEY(2), 0, 102));
    CHECK(event_is(&events[1], BRL_LINE_DOWN, 0, 102));
    CHECK(event_is(&events[2], BRL_PAN_LEFT, 1, 102));
    CHECK(event_is(&events[3], BRL_LINE_UP, 1, 102));

    packet = (struct baum_packet){BAUM_ROUTING_KEY, 1, {4}};
    CHECK(baum_decode_keys(&keys, &packet, 103, events, 1) == 1);
    packet.data[0] = 255;
    CHECK(baum_decode_keys(&keys, &packet, 104, events, 2) == 2);
    CHECK(event_is(&events[0], BRL_ROUTING_KEY(3), 0, 104));
    CHECK(event_is(&events[1], BRL_ROUTING_KEY(254), 1, 104));

    packet = (struct baum_packet){BAUM_ENTRY_KEYS, 2, {0xff, 0xff}};
    CHECK(baum_decode_keys(&keys, &packet, 105, events, 16) == 16);
    for (size_t i = 0; i < 16; ++i)
        CHECK(event_is(&events[i], BRL_ENTRY_KEY(i), 1, 105));
    packet.data[0] = 0x02;
    packet.data[1] = 0x80;
    CHECK(baum_decode_keys(&keys, &packet, 106, events, 16) == 14);
    CHECK(event_is(&events[7], BRL_ENTRY_KEY(8), 0, 106));
    CHECK(event_is(&events[13], BRL_ENTRY_KEY(15), 0, 106));
    packet.data[0] = 0x01;
    packet.data[1] = 0x01;
    CHECK(baum_decode_keys(&keys, &packet, 107, events, 4) == 4);
    CHECK(event_is(&events[0], BRL_ENTRY_KEY(7), 0, 107));
    CHECK(event_is(&events[1], BRL_ENTRY_KEY(9), 0, 107));
    CHECK(event_is(&events[2], BRL_ENTRY_KEY(0), 1, 107));
    CHECK(event_is(&events[3], BRL_ENTRY_KEY(8), 1, 107));
    packet = (struct baum_packet){BAUM_VERSION, 1, {1}};
    CHECK(baum_decode_keys(&keys, &packet, 108, NULL, 0) == 0);
    CHECK(keys.display == 0x1a && keys.routing == 255 && keys.entry[0] == 1 && keys.entry[1] == 1);
    return 1;
}

int main(void)
{
    int ok = requests();
    ok &= packets();
    ok &= damaged_framing();
    ok &= captured_keys();
    ok &= changed_keys();
    if (ok)
        puts("PASS T1: requests, split packets, framing recovery, key presses and releases");
    return !ok;
}
