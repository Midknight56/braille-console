/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include "brl.h"
#include <fcntl.h>
#include <stdio.h>
#include <unistd.h>

int main(void)
{
    int fd = open(BRL_DEVICE, O_RDONLY);
    if (fd < 0 || devctl(fd, BRL_TAKE_FOCUS, NULL, 0, NULL) != 0) {
        fputs("Could not take display focus\n", stderr);
        return 1;
    }
    puts("READY");
    fflush(stdout);
    for (unsigned pressed = 1; ; pressed--) {
        struct brl_key_event event;
        if (read(fd, &event, sizeof event) != sizeof event ||
            event.type != BRL_EVENT_KEY || event.code != BRL_ROUTING_KEY(2) ||
            event.pressed != pressed) {
            fputs("Unexpected routing event\n", stderr);
            return 1;
        }
        printf("Guest read key 0x%03x %s\n", (unsigned)event.code,
               event.pressed ? "press" : "release");
        if (pressed == 0)
            break;
    }
    return close(fd) != 0;
}
