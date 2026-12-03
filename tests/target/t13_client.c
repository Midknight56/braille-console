/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include "brl.h"
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

int main(void)
{
    int fd = open(BRL_DEVICE, O_RDWR);
    struct brl_size size;
    struct brl_identity identity;
    struct brl_cursor cursor = {.column = 79};
    if (fd < 0 || devctl(fd, BRL_GET_SIZE, &size, sizeof size, NULL) != 0 ||
        size.columns != 80 || size.rows != 1 ||
        devctl(fd, BRL_GET_IDENTITY, &identity, sizeof identity, NULL) != 0 ||
        strcmp(identity.name, "Baum Vario 80") ||
        devctl(fd, BRL_TAKE_FOCUS, NULL, 0, NULL) != 0 ||
        devctl(fd, BRL_SET_CURSOR, &cursor, sizeof cursor, NULL) != 0)
        return 1;
    cursor.column = 80;
    if (devctl(fd, BRL_SET_CURSOR, &cursor, sizeof cursor, NULL) != EINVAL)
        return 1;
    puts("80 cells, one row, cursor at cell 80 accepted, cell 81 rejected.");
    puts("READY");
    fflush(stdout);
    for (int pressed = 1; pressed >= 0; --pressed) {
        struct brl_key_event event;
        if (read(fd, &event, sizeof event) != sizeof event ||
            event.type != BRL_EVENT_KEY || event.code != BRL_ROUTING_KEY(79) ||
            event.pressed != pressed)
            return 1;
        printf("Guest read routing key 80 %s. Code 0x%03x.\n",
               pressed ? "press" : "release", (unsigned)event.code);
    }
    return close(fd) != 0;
}
