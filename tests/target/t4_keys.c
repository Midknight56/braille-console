/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/iomsg.h>
#include <sys/neutrino.h>
#include <sys/procfs.h>
#include <sys/select.h>
#include <sys/states.h>
#include <unistd.h>
#include "brl.h"

static void check(int condition, const char *step, int status)
{
    if (!condition) {
        fprintf(stderr, "FAIL T4: %s (status %d)\n", step, status);
        exit(EXIT_FAILURE);
    }
}

static int ready(int fd, int seconds)
{
    fd_set input;
    FD_ZERO(&input);
    FD_SET(fd, &input);
    struct timeval timeout = {.tv_sec = seconds};
    int result = select(fd + 1, &input, NULL, NULL, &timeout);
    check(result >= 0, "select call", errno);
    return result == 1 && FD_ISSET(fd, &input);
}

static void focus(int fd, int command)
{
    int result = devctl(fd, command, NULL, 0, NULL);
    check(result == 0, "set focus", result);
}

static size_t checked_events;
static uint64_t last_time;

static void expect_event(struct brl_key_event event, uint16_t code, uint8_t pressed)
{
    if (event.code != code || event.pressed != pressed)
        fprintf(stderr, "Expected code %u state %u, got code %u state %u\n",
                code, pressed, event.code, event.pressed);
    check(event.code == code && event.pressed == pressed, "key and state", checked_events);
    check(event.type == BRL_EVENT_KEY, "key event type", event.type);
    check(event.time_ns != 0 && event.time_ns >= last_time, "key event timestamp", 0);
    check(!event.reserved[0] && !event.reserved[1] && !event.reserved[2],
          "reserved event bytes are zero", 0);
    last_time = event.time_ns;
    ++checked_events;
}

static void empty(int fd)
{
    struct brl_key_event event;
    check(!ready(fd, 0), "empty client is not readable", 0);
    ssize_t result = read(fd, &event, sizeof event);
    check(result == -1 && errno == EAGAIN, "empty read returns EAGAIN", errno);
}

struct waiter {
    int fd;
    atomic_int tid, done;
    ssize_t result;
    struct brl_key_event event;
};

static void *wait_select(void *arg)
{
    struct waiter *waiter = arg;
    atomic_store(&waiter->tid, gettid());
    waiter->result = ready(waiter->fd, 5);
    atomic_store(&waiter->done, 1);
    return NULL;
}

static void *wait_read(void *arg)
{
    struct waiter *waiter = arg;
    atomic_store(&waiter->tid, gettid());
    waiter->result = read(waiter->fd, &waiter->event, sizeof waiter->event);
    atomic_store(&waiter->done, 1);
    return NULL;
}

static void inject(const char *phase)
{
    puts(phase);
    fflush(stdout);
}

static void wait_for_input(struct waiter *waiter, void *(*operation)(void *),
                           unsigned long long states, const char *phase)
{
    int process = open("/proc/self/as", O_RDONLY);
    check(process >= 0, "open thread status file", errno);
    pthread_t thread;
    int status = pthread_create(&thread, NULL, operation, waiter);
    check(status == 0, "start input waiter", status);
    unsigned observed = STATE_DEAD;
    for (int attempt = 0; attempt < 200; ++attempt) {
        check(!atomic_load(&waiter->done), "input call returned before injection", 0);
        int tid = atomic_load(&waiter->tid);
        if (tid) {
            procfs_status info = {.tid = tid};
            status = devctl(process, DCMD_PROC_TIDSTATUS, &info, sizeof info, NULL);
            check(status == 0 && info.tid == tid, "inspect input waiter", status);
            observed = info.state;
            if (states & (1ull << observed)) {
                close(process);
                inject(phase);
                status = pthread_join(thread, NULL);
                check(status == 0, "join input waiter", status);
                return;
            }
        }
        usleep(10000);
    }
    check(0, "input caller did not block", observed);
}

static void notify_release(int fd)
{
    sigset_t signals;
    sigemptyset(&signals);
    sigaddset(&signals, SIGUSR1);
    int status = pthread_sigmask(SIG_BLOCK, &signals, NULL);
    check(status == 0, "block notification signal", status);
    struct sigevent event;
    SIGEV_SIGNAL_INIT(&event, SIGUSR1);
    check(MsgRegisterEvent(&event, fd) == 0, "register notification", errno);
    status = ionotify(fd, _NOTIFY_ACTION_POLLARM, _NOTIFY_COND_INPUT, &event);
    check(status == 0, "arm notification on empty client", status);
    inject("NOTIFY");
    const struct timespec timeout = {.tv_sec = 5};
    status = sigtimedwait(&signals, NULL, &timeout);
    check(status == SIGUSR1, "ionotify did not report input", errno);
    check(MsgUnregisterEvent(&event) == 0, "unregister notification", errno);
    struct brl_key_event key;
    ssize_t n = read(fd, &key, sizeof key);
    check(n == sizeof key, "read the notified release", (int)n);
    expect_event(key, BRL_PAN_LEFT, 0);
}

static void expect_next(int fd, uint16_t code, uint8_t pressed)
{
    struct brl_key_event event;
    ssize_t n = read(fd, &event, sizeof event);
    check(n == sizeof event, "read one whole key event", (int)n);
    expect_event(event, code, pressed);
}

int main(void)
{
    alarm(25);
    int owner = open(BRL_DEVICE, O_RDWR);
    int observer = open(BRL_DEVICE, O_RDWR | O_NONBLOCK);
    check(owner >= 0 && observer >= 0, "open two clients", errno);
    focus(owner, BRL_TAKE_FOCUS);
    empty(observer);
    char tail[sizeof(struct brl_key_event) - 1];
    check(read(owner, tail, sizeof tail) == -1 && errno == EINVAL,
          "reject a buffer shorter than an event", errno);

    struct waiter selecting = {.fd = owner};
    wait_for_input(&selecting, wait_select,
                   (1ull << STATE_RECEIVE) | (1ull << STATE_SIGWAITINFO), "SELECT");
    check(selecting.result == 1, "select did not report input", selecting.result);
    empty(observer);
    int flags = ionotify(owner, _NOTIFY_ACTION_POLL, _NOTIFY_COND_INPUT, NULL);
    check(flags == _NOTIFY_COND_INPUT, "ionotify sees queued input", flags);
    union {
        struct brl_key_event event;
        unsigned char bytes[sizeof(struct brl_key_event) + 1];
    } frame = {.bytes = {[sizeof(struct brl_key_event)] = 0xa5}};
    ssize_t n = read(owner, frame.bytes, sizeof frame.bytes);
    check(n == sizeof frame.event && frame.bytes[n] == 0xa5,
          "read leaves room for a partial event untouched", (int)n);
    expect_event(frame.event, BRL_PAN_LEFT, 1);
    notify_release(owner);

    struct waiter reading = {.fd = owner};
    wait_for_input(&reading, wait_read, 1ull << STATE_REPLY, "READ");
    check(reading.result == sizeof reading.event, "blocked read returns a whole event",
          reading.result);
    expect_event(reading.event, BRL_ROUTING_KEY(0), 1);

    inject("KEYS");
    struct brl_key_event change[2];
    n = read(owner, change, sizeof change);
    check(n == sizeof change, "one route change returns two events", (int)n);
    expect_event(change[0], BRL_ROUTING_KEY(0), 0);
    expect_event(change[1], BRL_ROUTING_KEY(26), 1);
    check(change[0].time_ns == change[1].time_ns, "one timestamp per report", 0);
    expect_next(owner, BRL_ROUTING_KEY(26), 0);
    for (int cell = 1; cell < 40; ++cell) {
        if (cell == 26)
            continue;
        expect_next(owner, BRL_ROUTING_KEY(cell), 1);
        expect_next(owner, BRL_ROUTING_KEY(cell), 0);
    }
    const uint16_t display[] = {
        BRL_DISPLAY_KEY(0), BRL_PAN_LEFT, BRL_DISPLAY_KEY(2), BRL_LINE_UP,
        BRL_PAN_RIGHT, BRL_LINE_DOWN, BRL_DISPLAY_KEY(6), BRL_DISPLAY_KEY(7)
    };
    for (size_t bit = 0; bit < sizeof display / sizeof display[0]; ++bit) {
        if (display[bit] == BRL_PAN_LEFT)
            continue;
        expect_next(owner, display[bit], 1);
        expect_next(owner, display[bit], 0);
    }
    for (int bit = 0; bit < 16; ++bit) {
        expect_next(owner, BRL_ENTRY_KEY(bit), 1);
        expect_next(owner, BRL_ENTRY_KEY(bit), 0);
    }
    int mode = fcntl(owner, F_GETFL);
    check(mode >= 0 && fcntl(owner, F_SETFL, mode | O_NONBLOCK) == 0,
          "switch to nonblocking reads", errno);
    empty(owner);
    inject("TRANSFER");
    check(ready(owner, 5), "old owner has a pending key", 0);
    empty(observer);
    focus(owner, BRL_RELEASE_FOCUS);
    focus(observer, BRL_TAKE_FOCUS);
    empty(observer);
    empty(owner);
    check(close(observer) == 0 && close(owner) == 0, "close clients", errno);
    printf("PASS T4: %zu events. select, ionotify, blocked read and focus isolation.\n",
           checked_events);
    return EXIT_SUCCESS;
}
