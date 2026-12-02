/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <termios.h>
#include <unistd.h>

static int transfer(int fd, uint8_t *bytes, size_t length, int sending)
{
    size_t offset = 0;
    while (offset < length) {
        if (!sending) {
            struct pollfd port = {fd, POLLIN, 0};
            int ready = poll(&port, 1, 10000);
            if (ready < 0 && errno == EINTR)
                continue;
            if (ready <= 0) {
                if (!ready)
                    errno = ETIMEDOUT;
                return -1;
            }
        }
        ssize_t n = sending ? write(fd, bytes + offset, length - offset)
                            : read(fd, bytes + offset, length - offset);
        if (n < 0 && errno == EINTR)
            continue;
        if (n <= 0) {
            if (!n)
                errno = ETIMEDOUT;
            return -1;
        }
        offset += (size_t)n;
    }
    return 0;
}

static int read_keys(int fd, const char *label, const uint8_t *expected, size_t length)
{
    uint8_t keys[7];
    if (transfer(fd, keys, length, 0)) {
        perror(label);
        return 1;
    }
    printf("%s", label);
    for (size_t i = 0; i < length; ++i)
        printf(" %02X", (unsigned int)keys[i]);
    putchar('\n');
    fflush(stdout);
    return memcmp(keys, expected, length) != 0;
}

static int check(int fd, int browser)
{
    uint8_t version[] = {0x1b, 0x05, 0x01};
    uint8_t reply[sizeof(version)];
    if (transfer(fd, version, 2, 1) || transfer(fd, reply, sizeof(reply), 0) ||
        memcmp(reply, version, sizeof(version))) {
        fputs("The display version reply did not match.\n", stderr);
        return 1;
    }

    uint8_t row[43] = {0x1b, 0x01};
    size_t used = 2;
    for (uint8_t dot = 0; dot < 38; ++dot) {
        row[used++] = dot;
        if (dot == 0x1b)
            row[used++] = dot;
    }
    row[used++] = 0x80;
    row[used++] = 0xff;
    if (transfer(fd, row, used, 1)) {
        perror("Write display row");
        return 1;
    }
    puts("ROW SENT");
    fflush(stdout);

    const uint8_t display[] = {0x1b, 0x24, 0x10, 0x1b, 0x24, 0x00};
    const uint8_t rig_a[] = {0x1b, 0x27, 0x04, 0x1b, 0x27, 0x00};
    const uint8_t rig_b[] = {0x1b, 0x27, 0x1b, 0x1b, 0x1b, 0x27, 0x00};
    const uint8_t *expected = browser ? rig_b : rig_a;
    size_t length = browser ? sizeof(rig_b) : sizeof(rig_a);
    return read_keys(fd, "DISPLAY", display, sizeof(display)) ||
           read_keys(fd, "ROUTE", expected, length);
}

int main(int argc, char **argv)
{
    if (argc != 2 || (strcmp(argv[1], "a") && strcmp(argv[1], "b")))
        return 2;
    int fd = open("/dev/ser2", O_RDWR | O_NOCTTY);
    struct termios saved;
    if (fd < 0 || tcgetattr(fd, &saved)) {
        perror("Open serial port");
        return 1;
    }
    struct termios raw = saved;
    cfmakeraw(&raw);
    if (cfsetispeed(&raw, B19200) || cfsetospeed(&raw, B19200) ||
        tcsetattr(fd, TCSAFLUSH, &raw)) {
        perror("Set serial mode");
        close(fd);
        return 1;
    }
    int result = check(fd, !strcmp(argv[1], "b"));
    if (tcsetattr(fd, TCSANOW, &saved)) {
        perror("Restore serial mode");
        result = 1;
    }
    close(fd);
    return result;
}
