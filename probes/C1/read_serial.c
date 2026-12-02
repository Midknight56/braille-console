/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0
 */
#include <fcntl.h>
#include <poll.h>
#include <stdio.h>
#include <string.h>
#include <termios.h>
#include <unistd.h>

int main(void)
{
    const unsigned char query[] = {0x1B, 0x05};
    const unsigned char version[] = {0x1B, 0x05, 0x01};
    unsigned char data[64];
    struct termios settings;
    const int fd = open("/dev/ser2", O_RDWR | O_NOCTTY);
    struct pollfd port = {fd, POLLIN, 0};
    size_t count = 0;

    if (fd < 0 || tcgetattr(fd, &settings) == -1) {
        perror("open serial port");
        return 2;
    }
    cfmakeraw(&settings);
    if (cfsetispeed(&settings, B19200) == -1 ||
        cfsetospeed(&settings, B19200) == -1 ||
        tcsetattr(fd, TCSAFLUSH, &settings) == -1 ||
        write(fd, query, sizeof(query)) != sizeof(query)) {
        perror("prepare serial port");
        return 2;
    }
    for (size_t i = 0; i < sizeof(version); ++i) {
        if (poll(&port, 1, 6000) != 1 || read(fd, data + i, 1) != 1) {
            fputs("No complete version reply\n", stderr);
            return 2;
        }
    }
    if (memcmp(data, version, sizeof(version)) != 0) {
        fputs("Unexpected version reply\n", stderr);
        return 2;
    }
    puts("READY /dev/ser2 version 1B 05 01");
    fflush(stdout);

    while (count < sizeof(data)) {
        int ready = poll(&port, 1, count ? 500 : 5000);
        if (ready == 0)
            break;
        ssize_t n = ready < 0 ? -1 : read(fd, data + count, sizeof(data) - count);
        if (n <= 0) {
            fputs("Serial read ended early\n", stderr);
            return 2;
        }
        count += (size_t)n;
    }
    printf("RX");
    for (size_t i = 0; i < count; ++i)
        printf(" %02X", (unsigned int)data[i]);
    if (!count)
        printf(" (empty)");
    puts("");
    close(fd);
    return 0;
}
