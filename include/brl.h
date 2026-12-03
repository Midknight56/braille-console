/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#ifndef BRL_H
#define BRL_H
#include <stdint.h>

#define BRL_DEVICE "/dev/brl0"
struct brl_size { uint16_t columns, rows; };
struct brl_identity { char name[64]; }; /* NUL terminated */
struct brl_raw_mode { uint32_t enabled; }; /* 1 dots, 0 UTF-8 text */
struct brl_cursor { int32_t column; }; /* zero based; -1 hides cursor */
enum brl_event_type { BRL_EVENT_KEY = 1 };
enum brl_key_code {
    BRL_PAN_LEFT = 1, BRL_PAN_RIGHT, BRL_LINE_UP, BRL_LINE_DOWN,
    BRL_ROUTING_BASE = 0x100, BRL_DISPLAY_BASE = 0x200,
    BRL_ENTRY_BASE = 0x300
};
/* Add a zero based cell or switch index in the range 0..254. */
#define BRL_ROUTING_KEY(index) (BRL_ROUTING_BASE + (index))
#define BRL_DISPLAY_KEY(index) (BRL_DISPLAY_BASE + (index))
#define BRL_ENTRY_KEY(index) (BRL_ENTRY_BASE + (index))
struct brl_key_event {
    uint64_t time_ns; /* monotonic time at receipt */
    uint16_t type, code;
    uint8_t pressed; /* 1 press, 0 release */
    uint8_t reserved[3]; /* always zero */
};
_Static_assert(sizeof(struct brl_key_event) == 16, "key event size");

#ifdef __QNXNTO__
#include <devctl.h>
/* __DIOF returns data, __DIOT sends data, __DION takes no argument. */
#define BRL_GET_SIZE      __DIOF(_DCMD_MISC, 0x90, struct brl_size)
#define BRL_GET_IDENTITY  __DIOF(_DCMD_MISC, 0x91, struct brl_identity)
#define BRL_SET_RAW       __DIOT(_DCMD_MISC, 0x92, struct brl_raw_mode)
#define BRL_SET_CURSOR    __DIOT(_DCMD_MISC, 0x93, struct brl_cursor)
#define BRL_TAKE_FOCUS    __DION(_DCMD_MISC, 0x94)
#define BRL_RELEASE_FOCUS __DION(_DCMD_MISC, 0x95)
#define BRL_ALARM_TAKE    __DION(_DCMD_MISC, 0x96)
#define BRL_ALARM_RELEASE __DION(_DCMD_MISC, 0x97)
#endif
#endif
