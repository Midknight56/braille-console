/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include "libbrl.h"
#include "profile.h"
#include <errno.h>
#include <fcntl.h>
#include <unistd.h>

static int request_focus(int fd)
{
    int status;
    do {
        status = devctl(fd, BRL_TAKE_FOCUS, NULL, 0, NULL);
    } while (status == EINTR);
    return status;
}

static int show_row(int fd, const char *text, size_t length)
{
    struct brl_raw_mode mode = {0};
    int status = devctl(fd, BRL_SET_RAW, &mode, sizeof mode, NULL);
    if (status)
        return status;
    ssize_t written;
    do {
        written = write(fd, text, length);
    } while (written < 0 && errno == EINTR);
    if (written < 0)
        return errno;
    return (size_t)written == length ? 0 : EIO;
}

int brl_show_text(const char *text, size_t length)
{
    if (!text)
        return EINVAL;
    int fd = open(BRL_DEVICE, O_WRONLY | O_CLOEXEC);
    if (fd < 0)
        return errno;
    size_t width;
    int status = brl_profile_width(fd, &width);
    if (!status)
        status = request_focus(fd);
    if (!status) {
        length = brl_text_prefix(text, length, brl_text_limit(width));
        status = show_row(fd, text, length);
        int release = devctl(fd, BRL_RELEASE_FOCUS, NULL, 0, NULL);
        if (!status)
            status = release;
    }
    if (close(fd) < 0 && !status)
        status = errno;
    return status;
}
