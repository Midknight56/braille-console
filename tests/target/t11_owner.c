/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include <errno.h>
#include <stdint.h>
#include <unistd.h>

#ifdef BRL_T11_STALL_WRITE
/* Stall the second part of the first row until a later dispatch pass. */
ssize_t __real_write(int, const void *, size_t);

ssize_t __wrap_write(int fd, const void *buf, size_t size)
{
    static unsigned calls;
    if (fd > STDERR_FILENO) {
        if (++calls == 1 && size > 1)
            return __real_write(fd, buf, 1);
        if (calls == 2 || calls == 3) {
            errno = EAGAIN;
            return -1;
        }
    }
    return __real_write(fd, buf, size);
}
#else
#include "brl.h"
#include <fcntl.h>
#include <limits.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/neutrino.h>
#include <sys/syspage.h>

static atomic_uint running;
static int load_priority;

static void check(int ok, const char *step)
{
    if (!ok) {
        fprintf(stderr, "T11 owner: %s\n", step);
        exit(EXIT_FAILURE);
    }
}

static void *busy(void *arg)
{
    unsigned cpu = *(const unsigned *)arg;
    int policy;
    struct sched_param sched;
    check(pthread_getschedparam(pthread_self(), &policy, &sched) == 0 &&
          policy == SCHED_RR && sched.sched_priority == load_priority,
          "set load priority");
    check(ThreadCtl(_NTO_TCTL_RUNMASK, (void *)(uintptr_t)(1u << cpu)) == 0,
          "pin busy loop to one CPU");
    atomic_fetch_add(&running, 1);
    for (;;)
        atomic_signal_fence(memory_order_seq_cst);
    return NULL;
}

int main(int argc, char **argv)
{
    check(argc == 4, "need press count, owner priority and load priority");
    unsigned count = strtoul(argv[1], NULL, 10);
    int owner_priority = atoi(argv[2]);
    load_priority = atoi(argv[3]);
    alarm(180);
    struct sched_param sched = {.sched_priority = owner_priority};
    check(pthread_setschedparam(pthread_self(), SCHED_RR, &sched) == 0,
          "set owner priority");
    int fd = open(BRL_DEVICE, O_RDWR);
    struct brl_raw_mode raw = {.enabled = 1};
    check(fd >= 0 && devctl(fd, BRL_TAKE_FOCUS, NULL, 0, NULL) == 0 &&
          devctl(fd, BRL_SET_RAW, &raw, sizeof raw, NULL) == 0, "take raw display focus");

    unsigned cpus = load_priority ? _syspage_ptr->num_cpu : 0;
    unsigned ids[sizeof(unsigned) * CHAR_BIT];
    check(cpus <= sizeof ids / sizeof ids[0], "fit every CPU in the run mask");
    if (cpus) {
        pthread_attr_t attr;
        sched.sched_priority = load_priority;
        check(pthread_attr_init(&attr) == 0 &&
              pthread_attr_setinheritsched(&attr, PTHREAD_EXPLICIT_SCHED) == 0 &&
              pthread_attr_setschedpolicy(&attr, SCHED_RR) == 0 &&
              pthread_attr_setschedparam(&attr, &sched) == 0, "set busy loop attributes");
        for (unsigned cpu = 0; cpu < cpus; ++cpu) {
            ids[cpu] = cpu;
            pthread_t thread;
            check(pthread_create(&thread, &attr, busy, &ids[cpu]) == 0, "start busy loop");
        }
        pthread_attr_destroy(&attr);
        while (atomic_load(&running) != cpus)
            usleep(1000);
    }
    printf("READY %u %d %d\n", cpus, owner_priority, load_priority);
    fflush(stdout);
    for (unsigned i = 0; i < count; ++i) {
        struct brl_key_event key;
        check(read(fd, &key, sizeof key) == sizeof key && key.type == BRL_EVENT_KEY &&
              key.pressed == 1 && key.code == 0x100 + i % 40, "read expected routing press");
        uint8_t row[40] = {i & 0xff, i >> 8, key.code - 0x100, 0x1b};
        check(write(fd, row, sizeof row) == sizeof row, "write all 40 cells");
        check(read(fd, &key, sizeof key) == sizeof key && key.type == BRL_EVENT_KEY &&
              key.pressed == 0 && key.code == 0x100 + i % 40, "read expected release");
    }
    return EXIT_SUCCESS;
}
#endif
