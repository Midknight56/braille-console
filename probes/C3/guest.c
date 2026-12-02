#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <termios.h>
#include <unistd.h>

static int transfer(int fd, uint8_t *bytes, size_t size, int sending)
{
    size_t offset = 0;
    while (offset < size) {
        ssize_t count = sending ? write(fd, bytes + offset, size - offset)
                                : read(fd, bytes + offset, size - offset);
        if (count < 0 && errno == EINTR)
            continue;
        if (count <= 0) {
            if (count == 0)
                errno = sending ? EIO : ETIMEDOUT;
            return -1;
        }
        offset += (size_t)count;
    }
    return 0;
}

static int exchange(int fd)
{
    uint8_t request[] = {0x1b, 0x84};
    const uint8_t expected[] = "\x1b\x84" "Baum Vario40\0\0\0";
    uint8_t reply[sizeof(expected)];

    if (transfer(fd, request, sizeof(request), 1) == -1) {
        perror("Guest write identity request");
        return EXIT_FAILURE;
    }
    if (transfer(fd, reply, sizeof(reply), 0) == -1) {
        perror("Guest read identity");
        return EXIT_FAILURE;
    }
    printf("Guest read identity (%zu bytes):", sizeof(reply));
    for (size_t i = 0; i < sizeof(reply); ++i)
        printf(" %02X", (unsigned int)reply[i]);
    putchar('\n');
    if (memcmp(reply, expected, sizeof(reply)) != 0) {
        fputs("Guest identity did not match the test bytes.\n", stderr);
        return EXIT_FAILURE;
    }

    uint8_t frame[2 + 2 * 40] = {0x1b, 0x01};
    size_t length = 2;
    for (uint8_t dot = 0; dot < 38; ++dot) {
        frame[length++] = dot;
        if (dot == 0x1b)
            frame[length++] = dot;
    }
    frame[length++] = 0x80;
    frame[length++] = 0xff;
    if (transfer(fd, frame, length, 1) == -1 || tcdrain(fd) == -1) {
        perror("Guest write display packet");
        return EXIT_FAILURE;
    }
    return EXIT_SUCCESS;
}

int main(void)
{
    int fd = open("/dev/ser2", O_RDWR | O_NOCTTY);
    if (fd == -1) {
        perror("Guest open serial port");
        return EXIT_FAILURE;
    }
    struct termios saved;
    if (tcgetattr(fd, &saved) == -1) {
        perror("Guest read serial settings");
        close(fd);
        return EXIT_FAILURE;
    }

    struct termios raw = saved;
    raw.c_iflag = 0;
    raw.c_oflag = 0;
    raw.c_lflag = 0;
    raw.c_cflag &= ~(CSIZE | PARENB | CSTOPB | IHFLOW | OHFLOW);
    raw.c_cflag |= CS8 | CREAD | CLOCAL;
    raw.c_cc[VMIN] = 0;
    raw.c_cc[VTIME] = 50;
    if (cfsetispeed(&raw, B115200) == -1 || cfsetospeed(&raw, B115200) == -1 ||
        tcsetattr(fd, TCSAFLUSH, &raw) == -1) {
        perror("Guest set raw serial mode");
        close(fd);
        return EXIT_FAILURE;
    }

    int result = exchange(fd);
    if (tcsetattr(fd, TCSANOW, &saved) == -1) {
        perror("Guest restore serial settings");
        result = EXIT_FAILURE;
    }
    close(fd);
    return result;
}
