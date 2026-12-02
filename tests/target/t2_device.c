/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/iomsg.h>
#include <sys/select.h>
#include <unistd.h>
#include "brl.h"

static void check(int condition, const char *step, int status)
{
    if (!condition) {
        fprintf(stderr, "FAIL T2: %s (status %d)\n", step, status);
        exit(EXIT_FAILURE);
    }
}

int main(void)
{
    int fd = open(BRL_DEVICE, O_RDWR | O_NONBLOCK);
    check(fd >= 0, "open the device", errno);

    struct brl_size size = {0};
    int status = devctl(fd, BRL_GET_SIZE, &size, sizeof size, NULL);
    check(status == 0, "get display size", status);
    check(size.columns == 40 && size.rows == 1, "40 columns and one row", 0);
    struct brl_identity identity;
    memset(&identity, 0xff, sizeof identity);
    status = devctl(fd, BRL_GET_IDENTITY, &identity, sizeof identity, NULL);
    check(status == 0, "get display identity", status);
    check(memchr(identity.name, '\0', sizeof identity.name) &&
          strcmp(identity.name, "Baum Vario 40") == 0, "Baum Vario 40 identity", 0);
    printf("Identity: %s. Size: %u columns, %u row.\n", identity.name,
           (unsigned)size.columns, (unsigned)size.rows);

    struct brl_raw_mode bad_mode = {.enabled = 2};
    status = devctl(fd, BRL_SET_RAW, &bad_mode, sizeof bad_mode, NULL);
    check(status == EINVAL, "reject invalid mode", status);
    struct brl_cursor cursor = {.column = 0};
    status = devctl(fd, BRL_SET_CURSOR, &cursor, sizeof cursor, NULL);
    check(status == EACCES, "reject cursor without focus", status);
    status = devctl(fd, BRL_TAKE_FOCUS, NULL, 0, NULL);
    check(status == 0, "take focus", status);
    cursor.column = 40;
    status = devctl(fd, BRL_SET_CURSOR, &cursor, sizeof cursor, NULL);
    check(status == EINVAL, "reject cursor past last cell", status);
    cursor.column = -1;
    status = devctl(fd, BRL_SET_CURSOR, &cursor, sizeof cursor, NULL);
    check(status == 0, "hide cursor", status);
    struct brl_raw_mode raw = {.enabled = 1};
    status = devctl(fd, BRL_SET_RAW, &raw, sizeof raw, NULL);
    check(status == 0, "set raw mode", status);

    struct brl_key_event event;
    ssize_t got = read(fd, &event, sizeof event - 1);
    check(got == -1 && errno == EINVAL, "reject a short event buffer", errno);
    got = read(fd, &event, sizeof event);
    check(got == -1 && errno == EAGAIN, "report an empty key queue", errno);
    fd_set reads;
    FD_ZERO(&reads);
    FD_SET(fd, &reads);
    struct timeval immediate = {0};
    status = select(fd + 1, &reads, NULL, NULL, &immediate);
    check(status == 0 && !FD_ISSET(fd, &reads), "empty key queue is not ready", status);
    status = ionotify(fd, _NOTIFY_ACTION_POLL, _NOTIFY_COND_INPUT, NULL);
    check(status == 0, "empty key queue has no input notification", status);

    unsigned char oversized[41] = {0};
    got = write(fd, oversized, sizeof oversized);
    check(got == -1 && errno == EMSGSIZE, "reject an oversized raw row", errno);
    const unsigned char dots[] = {0x01, 0x03, 0x09, 0x1b};
    got = write(fd, dots, sizeof dots);
    check(got == sizeof dots, "write four raw cells", errno);
    puts("Device controls, empty reads and raw write passed.");
    return EXIT_SUCCESS;
}
