/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include "brl.h"
#include "libbrl.h"
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/neutrino.h>
#include <sys/slog2.h>
#include <sys/syspage.h>
#include <time.h>
#include <unistd.h>

enum { CPUS = 2, LOAD_PRIORITY = 10, WRITER_PRIORITY = 22 };
static atomic_uint running;

static void check(int ok, const char *step)
{
    if (!ok) {
        fprintf(stderr, "T14 writer: %s\n", step);
        exit(EXIT_FAILURE);
    }
}

static uint64_t now_ns(void)
{
    struct timespec now;
    check(clock_gettime(CLOCK_MONOTONIC, &now) == 0, "read guest clock");
    return (uint64_t)now.tv_sec * UINT64_C(1000000000) + now.tv_nsec;
}

static void *busy(void *arg)
{
    unsigned cpu = *(const unsigned *)arg;
    int policy;
    struct sched_param sched;
    check(pthread_getschedparam(pthread_self(), &policy, &sched) == 0 &&
          policy == SCHED_RR && sched.sched_priority == LOAD_PRIORITY, "verify load priority");
    check(ThreadCtl(_NTO_TCTL_RUNMASK, (void *)(uintptr_t)(1u << cpu)) == 0, "pin load to CPU");
    atomic_fetch_add(&running, 1);
    for (;;)
        atomic_signal_fence(memory_order_seq_cst);
    return NULL;
}

static void start_load(void)
{
    static const unsigned cpus[] = {0, 1};
    check(_syspage_ptr->num_cpu == CPUS, "expected two CPUs");
    pthread_attr_t attr;
    struct sched_param sched = {.sched_priority = LOAD_PRIORITY};
    check(pthread_attr_init(&attr) == 0 &&
          pthread_attr_setinheritsched(&attr, PTHREAD_EXPLICIT_SCHED) == 0 &&
          pthread_attr_setschedpolicy(&attr, SCHED_RR) == 0 &&
          pthread_attr_setschedparam(&attr, &sched) == 0, "set load attributes");
    for (unsigned cpu = 0; cpu < CPUS; ++cpu) {
        pthread_t thread;
        check(pthread_create(&thread, &attr, busy, (void *)&cpus[cpu]) == 0, "start CPU load");
    }
    pthread_attr_destroy(&attr);
    while (atomic_load(&running) != CPUS)
        usleep(1000);
}

static slog2_buffer_t open_buffer(const char *name)
{
    slog2_buffer_t buffer;
    const slog2_buffer_set_config_t config = {
        .num_buffers = 1, .buffer_set_name = name, .verbosity_level = SLOG2_INFO,
        .buffer_config = {{.buffer_name = "events", .num_pages = 8}}
    };
    check(slog2_register(&config, &buffer, 0) == 0, "register log buffer");
    return buffer;
}

static void write_events(void)
{
    struct sched_param sched = {.sched_priority = WRITER_PRIORITY};
    check(pthread_setschedparam(pthread_self(), SCHED_RR, &sched) == 0, "set writer priority");
    slog2_buffer_t matching = open_buffer("t14match");
    slog2_buffer_t other = open_buffer("t14other");
    puts("READY");

    char line[64];
    while (fgets(line, sizeof line, stdin)) {
        unsigned index;
        if (!strcmp(line, "load\n")) {
            check(atomic_load(&running) == 0, "load already started");
            start_load();
            printf("LOAD %d %d %d\n", CPUS, LOAD_PRIORITY, WRITER_PRIORITY);
        } else if (!strcmp(line, "clock\n")) {
            printf("CLOCK %" PRIu64 "\n", now_ns());
        } else if (sscanf(line + 1, "%u", &index) == 1 && strchr("eio", line[0])) {
            slog2_buffer_t buffer = line[0] == 'o' ? other : matching;
            unsigned severity = line[0] == 'i' ? SLOG2_INFO : SLOG2_CRITICAL;
            uint64_t start = now_ns();
            int status = slog2f(buffer, 14, severity,
                                "pump %03u check the water pressure now at %" PRIu64,
                                index, start);
            check(status == 0, "write a test log");
            printf("WROTE %u %" PRIu64 "\n", index, start);
        } else {
            check(!strcmp(line, "stop\n"), "unexpected test command");
            return;
        }
    }
}

int main(int argc, char **argv)
{
    setvbuf(stdout, NULL, _IOLBF, 0);
    if (argc == 2) {
        bool allowed = !strcmp(argv[1], "allowed");
        check(allowed || !strcmp(argv[1], "denied"), "unexpected permission check");
        int fd = open(BRL_DEVICE, O_RDWR | O_NONBLOCK);
        check(fd >= 0, "open display for permission check");
        int take = brl_alarm_take(fd);
        int release = brl_alarm_release(fd);
        int expected = allowed ? 0 : EPERM;
        check(take == expected && release == expected, "alarm take and release permission");
        check(close(fd) == 0, "close permission check display");
        puts(allowed ? "ALLOWED" : "DENIED");
        return 0;
    }
    check(argc == 1, "unexpected argument");
    alarm(180);
    write_events();
    return 0;
}
