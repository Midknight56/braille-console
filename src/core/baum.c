/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include "baum.h"
#include <string.h>

size_t baum_encode_display(const uint8_t *cells, size_t count,
                           uint8_t *out, size_t capacity)
{
    return baum_encode_request(BAUM_DISPLAY, cells, count, out, capacity);
}

size_t baum_encode_request(enum baum_request code, const uint8_t *data,
                           size_t length, uint8_t *out, size_t capacity)
{
    if (!out || (length && !data))
        return 0;

    switch (code) {
    case BAUM_DISPLAY:
        if (length == 0 || length > BAUM_MAX_CELLS)
            return 0;
        break;
    case BAUM_SET_MODE:
        if (length != 2)
            return 0;
        break;
    case BAUM_SET_PROTOCOL:
        if (length != 1)
            return 0;
        break;
    case BAUM_GET_VERSION:
    case BAUM_GET_KEYS:
    case BAUM_GET_ID:
    case BAUM_GET_SERIAL:
        if (length != 0)
            return 0;
        break;
    default:
        return 0;
    }

    size_t needed = 2 + length;
    for (size_t i = 0; i < length; ++i)
        needed += data[i] == BAUM_ESC;
    if (capacity < needed)
        return 0;

    out[0] = BAUM_ESC;
    out[1] = code;
    size_t used = 2;
    for (size_t i = 0; i < length; ++i) {
        out[used++] = data[i];
        if (data[i] == BAUM_ESC)
            out[used++] = BAUM_ESC;
    }
    return used;
}

enum decoder_phase { SEEK_ESCAPE, READ_CODE, READ_DATA, READ_AFTER_ESCAPE };

static uint8_t response_length(uint8_t code)
{
    switch (code) {
    case BAUM_CELL_COUNT:
    case BAUM_VERSION:
    case BAUM_DISPLAY_KEYS:
    case BAUM_ROUTING_KEY:
        return 1;
    case BAUM_ENTRY_KEYS:
        return 2;
    case BAUM_SERIAL:
        return 8;
    case BAUM_ID:
        return 16;
    default:
        return 0;
    }
}

static int start_response(struct baum_decoder *state, uint8_t code)
{
    if (code == BAUM_ESC) {
        state->phase = READ_CODE;
        return 0;
    }
    state->pending.code = code;
    state->pending.length = 0;
    state->expected = response_length(code);
    state->phase = state->expected ? READ_DATA : SEEK_ESCAPE;
    return 0;
}

int baum_decode_byte(struct baum_decoder *state, uint8_t byte,
                     struct baum_packet *out)
{
    switch (state->phase) {
    case READ_CODE:
        return start_response(state, byte);
    case READ_DATA:
        if (byte == BAUM_ESC) {
            state->phase = READ_AFTER_ESCAPE;
            return 0;
        }
        break;
    case READ_AFTER_ESCAPE:
        if (byte != BAUM_ESC)
            return start_response(state, byte);
        state->phase = READ_DATA;
        break;
    default:
        state->phase = byte == BAUM_ESC ? READ_CODE : SEEK_ESCAPE;
        return 0;
    }

    struct baum_packet *pending = &state->pending;
    pending->data[pending->length++] = byte;
    if (pending->length != state->expected)
        return 0;

    out->code = pending->code;
    out->length = pending->length;
    memcpy(out->data, pending->data, pending->length);
    state->phase = SEEK_ESCAPE;
    return 1;
}

static void add_event(struct brl_key_event *event, uint16_t code,
                      uint8_t pressed, uint64_t time_ns)
{
    *event = (struct brl_key_event){
        .time_ns = time_ns, .type = BRL_EVENT_KEY, .code = code, .pressed = pressed
    };
}

static int mask_events(uint16_t previous, uint16_t current, const uint16_t *codes,
                       size_t bits, uint64_t time_ns, struct brl_key_event *events)
{
    int count = 0;
    const uint16_t changes[] = {previous & ~current, current & ~previous};
    for (uint8_t pressed = 0; pressed < 2; ++pressed) {
        for (size_t bit = 0; bit < bits; ++bit) {
            if (changes[pressed] & (1u << bit)) {
                uint16_t code = codes ? codes[bit] : BRL_ENTRY_KEY(bit);
                add_event(&events[count++], code, pressed, time_ns);
            }
        }
    }
    return count;
}

int baum_decode_keys(struct baum_keys *state, const struct baum_packet *packet,
                     uint64_t time_ns, struct brl_key_event *out, size_t capacity)
{
    static const uint16_t display_codes[] = {
        BRL_DISPLAY_KEY(0), BRL_PAN_LEFT, BRL_DISPLAY_KEY(2), BRL_LINE_UP,
        BRL_PAN_RIGHT, BRL_LINE_DOWN, BRL_DISPLAY_KEY(6), BRL_DISPLAY_KEY(7)
    };
    struct baum_keys next = *state;
    struct brl_key_event events[16];
    int count = 0;

    switch (packet->code) {
    case BAUM_DISPLAY_KEYS:
        if (packet->length != 1)
            return 0;
        next.display = packet->data[0];
        count = mask_events(state->display, next.display, display_codes, 8, time_ns, events);
        break;
    case BAUM_ENTRY_KEYS:
        if (packet->length != 2)
            return 0;
        next.entry[0] = packet->data[0];
        next.entry[1] = packet->data[1];
        count = mask_events((state->entry[0] << 8) | state->entry[1],
                            (next.entry[0] << 8) | next.entry[1], NULL, 16, time_ns, events);
        break;
    case BAUM_ROUTING_KEY:
        if (packet->length != 1)
            return 0;
        next.routing = packet->data[0];
        if (next.routing == state->routing)
            return 0;
        if (state->routing)
            add_event(&events[count++], BRL_ROUTING_KEY(state->routing - 1), 0, time_ns);
        if (next.routing)
            add_event(&events[count++], BRL_ROUTING_KEY(next.routing - 1), 1, time_ns);
        break;
    default:
        return 0;
    }

    if ((size_t)count > capacity || (count && !out))
        return -1;
    if (count)
        memcpy(out, events, (size_t)count * sizeof events[0]);
    *state = next;
    return count;
}
