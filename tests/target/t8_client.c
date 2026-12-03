/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include "brl.h"

static int expect_denied(const char *operation, int status)
{
    if (status == EPERM)
        return 0;
    fprintf(stderr, "%s returned %d, expected EPERM\n", operation, status);
    return 1;
}

static int hold_focus(int fd, const char *release_path)
{
    int status = devctl(fd, BRL_TAKE_FOCUS, NULL, 0, NULL);
    if (status) {
        fprintf(stderr, "Owner focus returned %d\n", status);
        return 1;
    }
    if (!release_path)
        return 0;
    puts("HOLDING");
    fflush(stdout);
    for (int attempt = 0; attempt < 300; ++attempt) {
        if (access(release_path, F_OK) == 0)
            return 0;
        nanosleep(&(const struct timespec){.tv_nsec = 100000000}, NULL);
    }
    fputs("Owner release signal missing\n", stderr);
    return 1;
}

int main(int argc, char **argv)
{
    if (argc < 2 || argc > 3)
        return 2;
    int fd = open(BRL_DEVICE, O_RDWR | O_NONBLOCK);
    if (fd == -1) {
        perror("open " BRL_DEVICE);
        return 1;
    }
    int result;
    if (strcmp(argv[1], "hold") == 0) {
        result = hold_focus(fd, argv[2]);
    } else if (strcmp(argv[1], "blocked") == 0 && argc == 2) {
        result = expect_denied("focus", devctl(fd, BRL_TAKE_FOCUS, NULL, 0, NULL));
        result |= expect_denied("write", write(fd, "X", 1) == -1 ? errno : 0);
        struct brl_key_event key;
        result |= expect_denied("read", read(fd, &key, sizeof key) == -1 ? errno : 0);
    } else if (strcmp(argv[1], "after") == 0 && argc == 2) {
        result = expect_denied("focus after owner exit",
                               devctl(fd, BRL_TAKE_FOCUS, NULL, 0, NULL));
    } else {
        result = 2;
    }
    if (close(fd) == -1) {
        perror("close " BRL_DEVICE);
        return 1;
    }
    return result;
}
