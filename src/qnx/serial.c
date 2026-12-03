/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include "serial.h"
#include <errno.h>
#include <fcntl.h>
#include <termios.h>
#include <unistd.h>

int serial_open(const char *path)
{
    int fd = open(path, O_RDWR | O_NOCTTY | O_NONBLOCK);
    if (fd < 0)
        return -1;
    struct termios settings;
    if (tcgetattr(fd, &settings) == 0) {
        cfmakeraw(&settings);
        settings.c_cflag &= ~(PARENB | CSTOPB | CSIZE | IHFLOW | OHFLOW);
        settings.c_cflag |= CS8 | CREAD | CLOCAL;
        if (cfsetispeed(&settings, B19200) == 0 &&
            cfsetospeed(&settings, B19200) == 0 &&
            tcsetattr(fd, TCSANOW, &settings) == 0)
            return fd;
    }
    int error = errno;
    close(fd);
    errno = error;
    return -1;
}

int serial_write(int fd, const uint8_t *bytes, size_t count, size_t *sent)
{
    *sent = 0;
    while (*sent < count) {
        ssize_t n = write(fd, bytes + *sent, count - *sent);
        if (n < 0 && errno == EINTR)
            continue;
        if (n <= 0)
            return n < 0 ? errno : EIO;
        *sent += (size_t)n;
    }
    return 0;
}

int serial_send(int fd, const uint8_t *bytes, size_t count)
{
    size_t sent;
    return serial_write(fd, bytes, count, &sent);
}
