/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include <stdbool.h>
#include <stddef.h>
#include <string.h>

static bool alarm_matches(unsigned severity, unsigned threshold)
{
    /* Lower numbers are more severe. The log defines levels 0 through 7. */
    return severity <= 7 && severity <= threshold;
}

static size_t text_character(const unsigned char *text, size_t left)
{
    unsigned char lead = text[0];
    if (lead < 0x80)
        return 1;
    if (lead < 0xc2 || lead > 0xf4)
        return 0;
    size_t bytes = lead < 0xe0 ? 2 : lead < 0xf0 ? 3 : 4;
    if (left < bytes)
        return 0;
    for (size_t i = 1; i < bytes; ++i) {
        if ((text[i] & 0xc0) != 0x80)
            return 0;
    }
    if ((lead == 0xe0 && text[1] < 0xa0) || (lead == 0xed && text[1] >= 0xa0) ||
        (lead == 0xf0 && text[1] < 0x90) || (lead == 0xf4 && text[1] >= 0x90))
        return 0;
    return bytes;
}

static size_t alarm_text(char *row, size_t columns, const char *message, size_t length)
{
    const char prefix[] = "ALARM: ";
    size_t written = columns < sizeof prefix - 1 ? columns : sizeof prefix - 1;
    memcpy(row, prefix, written);
    for (size_t column = written; column < columns && length && *message; ++column) {
        size_t bytes = text_character((const unsigned char *)message, length);
        if (!bytes) {
            row[written++] = '?';
            bytes = 1;
        } else if (bytes == 1 && ((unsigned char)*message < 0x20 || *message == 0x7f)) {
            row[written++] = ' ';
        } else {
            memcpy(row + written, message, bytes);
            written += bytes;
        }
        message += bytes;
        length -= bytes;
    }
    row[written] = '\0';
    return written;
}

#ifndef BRLALERT_HOST_TEST
#include "brl.h"
#include "libbrl.h"
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <poll.h>
#include <pthread.h>
#include <slog2_parse.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/slog2.h>
#include <time.h>
#include <unistd.h>

enum { DEFAULT_PRIORITY = 20, DEFAULT_SECONDS = 5, MAX_COLUMNS = 80 };

struct watcher {
    int fd;
    unsigned severity;
    long seconds;
    size_t columns;
    int error;
};

static int64_t milliseconds(void)
{
    struct timespec now;
    if (clock_gettime(CLOCK_MONOTONIC, &now) < 0)
        return -1;
    return (int64_t)now.tv_sec * 1000 + now.tv_nsec / 1000000;
}

static int wait_for_key(int fd, long seconds)
{
    int64_t now = milliseconds();
    if (now < 0)
        return errno;
    const int64_t until = now + seconds * 1000;
    struct pollfd display = {.fd = fd, .events = POLLIN};
    while (now < until) {
        int ready = poll(&display, 1, (int)(until - now));
        if (ready < 0 && errno != EINTR)
            return errno;
        if (ready > 0) {
            if (display.revents & (POLLERR | POLLHUP | POLLNVAL))
                return EIO;
            struct brl_key_event key;
            ssize_t count = read(fd, &key, sizeof key);
            if (count < 0 && errno != EINTR && errno != EAGAIN)
                return errno;
            if (count == sizeof key && key.type == BRL_EVENT_KEY && key.pressed)
                return 0;
        }
        now = milliseconds();
        if (now < 0)
            return errno;
    }
    return 0;
}

static int show_alarm(slog2_packet_info_t *info, void *payload, void *context)
{
    struct watcher *watcher = context;
    if (info->data_type != SLOG2_TYPE_ASCII_STRING || !payload ||
        !alarm_matches(info->severity, watcher->severity))
        return 0;

    char row[4 * MAX_COLUMNS + 1];
    size_t length = alarm_text(row, watcher->columns, payload, info->data_size);
    int status = brl_alarm_take(watcher->fd);
    if (!status) {
        status = brl_write_text(watcher->fd, row, length);
        if (!status)
            status = wait_for_key(watcher->fd, watcher->seconds);
        int release = brl_alarm_release(watcher->fd);
        if (!status)
            status = release;
    }
    watcher->error = status;
    return status;
}

static long number(const char *value, long minimum, long maximum)
{
    char *end;
    errno = 0;
    long parsed = strtol(value, &end, 10);
    return errno || end == value || *end || parsed < minimum || parsed > maximum ? -1 : parsed;
}

static int usage(void)
{
    fputs("usage: brlalert [-s 0..7] [-b BUFFER_SET] [-p PRIORITY] [-n SECONDS]\n", stderr);
    return EXIT_FAILURE;
}

int main(int argc, char **argv)
{
    struct watcher watcher = {.severity = SLOG2_CRITICAL, .seconds = DEFAULT_SECONDS};
    int priority = DEFAULT_PRIORITY;
    char *filter = NULL;
    int option;
    while ((option = getopt(argc, argv, "s:b:p:n:")) != -1) {
        long value;
        switch (option) {
        case 's':
            value = number(optarg, SLOG2_SHUTDOWN, SLOG2_DEBUG2);
            if (value < 0)
                return usage();
            watcher.severity = (unsigned)value;
            break;
        case 'b':
            if (!*optarg || strchr(optarg, ','))
                return usage();
            filter = optarg;
            break;
        case 'p':
            value = number(optarg, 1, INT_MAX);
            if (value < 0)
                return usage();
            priority = (int)value;
            break;
        case 'n':
            value = number(optarg, 1, INT_MAX / 1000);
            if (value < 0)
                return usage();
            watcher.seconds = value;
            break;
        default:
            return usage();
        }
    }
    if (optind != argc)
        return usage();
    int status = pthread_setschedprio(pthread_self(), priority);
    if (status) {
        errno = status;
        perror("Alarm priority");
        return EXIT_FAILURE;
    }
    watcher.fd = open(BRL_DEVICE, O_RDWR | O_NONBLOCK | O_CLOEXEC);
    if (watcher.fd < 0) {
        perror(BRL_DEVICE);
        return EXIT_FAILURE;
    }
    status = brl_get_columns(watcher.fd, &watcher.columns);
    if (!status && (watcher.columns == 0 || watcher.columns > MAX_COLUMNS))
        status = ENOTSUP;
    if (!status) {
        fprintf(stderr, "Alarm watcher priority %d\n", priority);
        slog2_packet_info_t info = SLOG2_PACKET_INFO_INIT;
        int result = slog2_parse_all(SLOG2_PARSE_FLAGS_DYNAMIC | SLOG2_PARSE_FLAGS_CURRENT,
                                     NULL, filter, &info, show_alarm, &watcher);
        status = watcher.error;
        if (!status && result)
            status = errno ? errno : EIO;
    }
    close(watcher.fd);
    if (status) {
        errno = status;
        perror("Alarm watcher");
        return EXIT_FAILURE;
    }
    return EXIT_SUCCESS;
}
#endif
