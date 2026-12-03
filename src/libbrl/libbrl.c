/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include "libbrl.h"
#include "profile.h"
#include <errno.h>
#include <fcntl.h>
#include <unistd.h>

static int request(int fd, int operation)
{
    int status;
    do {
        status = devctl(fd, operation, NULL, 0, NULL);
    } while (status == EINTR);
    return status;
}

int brl_alarm_take(int fd)
{
    return request(fd, BRL_ALARM_TAKE);
}

int brl_alarm_release(int fd)
{
    return request(fd, BRL_ALARM_RELEASE);
}

int brl_get_columns(int fd, size_t *columns)
{
    return brl_profile_width(fd, columns);
}

int brl_write_text(int fd, const char *text, size_t length)
{
    struct brl_raw_mode mode = {0};
    int status;
    do {
        status = devctl(fd, BRL_SET_RAW, &mode, sizeof mode, NULL);
    } while (status == EINTR);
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
    int status = brl_get_columns(fd, &width);
    if (!status)
        status = request(fd, BRL_TAKE_FOCUS);
    if (!status) {
        length = brl_text_prefix(text, length, brl_text_limit(width));
        status = brl_write_text(fd, text, length);
        int release = request(fd, BRL_RELEASE_FOCUS);
        if (!status)
            status = release;
    }
    if (close(fd) < 0 && !status)
        status = errno;
    return status;
}
