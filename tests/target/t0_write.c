/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
/* T0 writer: take focus, select raw dots, write cells 1, 12 and 14. */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include <devctl.h>
#include "brl.h"

int main(void)
{
    static const unsigned char dots[] = { 0x01, 0x03, 0x09 };
    struct brl_raw_mode raw = { 1 };
    int fd = open(BRL_DEVICE, O_RDWR);
    int rc;
    if (fd < 0) { perror("open " BRL_DEVICE); return 1; }
    rc = devctl(fd, BRL_TAKE_FOCUS, NULL, 0, NULL);
    if (rc != EOK) { fprintf(stderr, "take focus: %s\n", strerror(rc)); return 1; }
    rc = devctl(fd, BRL_SET_RAW, &raw, sizeof raw, NULL);
    if (rc != EOK) { fprintf(stderr, "set raw: %s\n", strerror(rc)); return 1; }
    if (write(fd, dots, sizeof dots) != (ssize_t)sizeof dots) { perror("write"); return 1; }
    /* Keep focus long enough for the reader to see the row. */
    sleep(3);
    close(fd);
    return 0;
}