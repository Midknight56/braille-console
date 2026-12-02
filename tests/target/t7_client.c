/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/procfs.h>
#include <sys/states.h>
#include <unistd.h>
#include "brl.h"

static atomic_int reader_tid;

static void check(int condition, const char *step, int status)
{
    if (!condition) {
        fprintf(stderr, "FAIL T7: %s (%d)\n", step, status);
        exit(EXIT_FAILURE);
    }
}

static void device_status(int fd)
{
    struct brl_size size = {0};
    struct brl_identity identity = {0};
    int status = devctl(fd, BRL_GET_SIZE, &size, sizeof size, NULL);
    check(status == 0, "query display size", status);
    check(size.columns == 40 && size.rows == 1, "check display size", size.columns);
    status = devctl(fd, BRL_GET_IDENTITY, &identity, sizeof identity, NULL);
    check(status == 0, "query display identity", status);
    check(identity.name[0] && memchr(identity.name, 0, sizeof identity.name),
          "check display identity", 0);
    puts("DEVICE 40x1 WITH IDENTITY");
}

static void show_row(int fd, unsigned char first)
{
    unsigned char cells[40];
    for (size_t i = 0; i < sizeof cells; ++i)
        cells[i] = first + i;
    ssize_t count = write(fd, cells, sizeof cells);
    check(count == sizeof cells, "write expected row", count == -1 ? errno : (int)count);
}

static void wait_for_marker(void)
{
    for (int i = 0; i < 1000; ++i) {
        if (access("/tmp/brl-t7-reconnected", F_OK) == 0)
            return;
        usleep(20000);
    }
    check(0, "wait for host peer to reconnect", ETIMEDOUT);
}

static int read_key(int fd, unsigned char pressed)
{
    struct brl_key_event key;
    ssize_t count = read(fd, &key, sizeof key);
    if (count == -1)
        return errno;
    check(count == sizeof key, "read one whole key event", (int)count);
    check(key.type == BRL_EVENT_KEY && key.code == BRL_ROUTING_KEY(3) &&
          key.pressed == pressed, "unexpected key event", key.code);
    return 0;
}

static void *read_keys(void *arg)
{
    int fd = *(const int *)arg;
    atomic_store(&reader_tid, gettid());
    int status = read_key(fd, 1);
    if (status) {
        check(status == EIO || status == ENODEV || status == ENOTCONN || status == ETIMEDOUT,
              "unexpected read error", status);
        puts("READ RETURNED A DEVICE ERROR");
        wait_for_marker();
        status = read_key(fd, 1);
        check(status == 0, "read a key after reconnect", status);
    }
    status = read_key(fd, 0);
    check(status == 0, "read the matching key release", status);
    puts("KEY ROUTE 3 PRESS AND RELEASE");
    return NULL;
}

static void wait_for_reader(void)
{
    int process = open("/proc/self/as", O_RDONLY);
    check(process >= 0, "open client thread status", errno);
    for (int i = 0; i < 500; ++i) {
        int tid = atomic_load(&reader_tid);
        if (tid) {
            procfs_status thread = {.tid = tid};
            int status = devctl(process, DCMD_PROC_TIDSTATUS, &thread, sizeof thread, NULL);
            check(status == 0 && thread.tid == tid, "query waiting reader", status);
            if (thread.state == STATE_REPLY) {
                close(process);
                return;
            }
        }
        usleep(10000);
    }
    check(0, "reader did not enter a blocking read", ETIMEDOUT);
}

int main(int argc, char **argv)
{
    alarm(55);
    setvbuf(stdout, NULL, _IOLBF, 0);
    int fd = open(BRL_DEVICE, O_RDWR);
    check(fd >= 0, "open display client", errno);
    device_status(fd);
    if (argc == 2 && strcmp(argv[1], "status") == 0)
        return close(fd) != 0;
    check(argc == 1, "unexpected argument", argc);

    int status = devctl(fd, BRL_TAKE_FOCUS, NULL, 0, NULL);
    check(status == 0, "take focus", status);
    struct brl_raw_mode raw = {.enabled = 1};
    status = devctl(fd, BRL_SET_RAW, &raw, sizeof raw, NULL);
    check(status == 0, "select raw rows", status);
    show_row(fd, 0);

    pthread_t reader;
    status = pthread_create(&reader, NULL, read_keys, &fd);
    check(status == 0, "start waiting reader", status);
    wait_for_reader();
    puts("WAITING FOR KEY");

    wait_for_marker();
    device_status(fd);
    show_row(fd, 0xc0);
    status = pthread_join(reader, NULL);
    check(status == 0, "join reader", status);
    return close(fd) != 0;
}
