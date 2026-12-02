/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/procfs.h>
#include <sys/states.h>
#include <unistd.h>
#include "brl.h"

struct request {
    int fd;
    atomic_int tid;
    atomic_int done;
    int result;
    pthread_t thread;
};

static void check(int condition, const char *step, int status)
{
    if (!condition) {
        fprintf(stderr, "FAIL T6: %s (status %d)\n", step, status);
        exit(EXIT_FAILURE);
    }
}

static int focus(int fd, int command)
{
    return devctl(fd, command, NULL, 0, NULL);
}

static int client(int flags)
{
    int fd = open(BRL_DEVICE, O_RDWR | flags);
    check(fd >= 0, "open client", errno);
    return fd;
}

static void raw(int fd)
{
    struct brl_raw_mode mode = {.enabled = 1};
    int status = devctl(fd, BRL_SET_RAW, &mode, sizeof mode, NULL);
    check(status == 0, "select raw mode", status);
}

static void *take_focus(void *arg)
{
    struct request *request = arg;
    atomic_store(&request->tid, gettid());
    request->result = focus(request->fd, BRL_TAKE_FOCUS);
    atomic_store(&request->done, 1);
    return NULL;
}

static void *wait_for_key(void *arg)
{
    struct request *request = arg;
    atomic_store(&request->tid, gettid());
    struct brl_key_event key;
    ssize_t count = read(request->fd, &key, sizeof key);
    request->result = count == -1 ? errno : 0;
    atomic_store(&request->done, 1);
    return NULL;
}

static void wait_for_request(struct request *request, int process,
                             void *(*operation)(void *))
{
    int status = pthread_create(&request->thread, NULL, operation, request);
    check(status == 0, "start blocking caller", status);
    for (int attempt = 0; attempt < 500; ++attempt) {
        check(!atomic_load(&request->done), "request must wait", 0);
        int tid = atomic_load(&request->tid);
        if (tid != 0) {
            procfs_status thread = {.tid = tid};
            status = devctl(process, DCMD_PROC_TIDSTATUS, &thread, sizeof thread, NULL);
            check(status == 0 && thread.tid == tid, "inspect blocking caller", status);
            if (thread.state == STATE_REPLY)
                return;
        }
        usleep(10000);
    }
    check(0, "caller did not start waiting", 0);
}

static void noop(int signal_number)
{
    (void)signal_number;
}

static void join(struct request *request)
{
    int status = pthread_join(request->thread, NULL);
    check(status == 0, "join waiting caller", status);
}

static void row(int fd, unsigned char dots, unsigned int step)
{
    unsigned char cells[40];
    for (size_t i = 0; i < sizeof cells; ++i)
        cells[i] = dots;
    check(write(fd, cells, sizeof cells) == sizeof cells, "write owner row", errno);
    printf("ROW %u\n", step);
    fflush(stdout);
    char path[64];
    snprintf(path, sizeof path, "/tmp/brl-t6-row-%u", step);
    for (int attempt = 0; attempt < 500; ++attempt) {
        if (access(path, F_OK) == 0)
            return;
        usleep(20000);
    }
    check(0, "independent display row was not confirmed", (int)step);
}

static void denied_write(int fd)
{
    const unsigned char dots = 0x3f;
    ssize_t count = write(fd, &dots, sizeof dots);
    check(count == -1 && errno == EACCES, "reject a write without focus", errno);
}

int main(void)
{
    alarm(60);
    int first = client(0);
    int status = focus(first, BRL_TAKE_FOCUS);
    check(status == 0, "first client takes focus", status);
    status = focus(first, BRL_TAKE_FOCUS);
    check(status == 0, "owner can take focus again", status);
    raw(first);

    int process = open("/proc/self/as", O_RDONLY);
    check(process >= 0, "open this process for thread status", errno);
    int nonblocking = client(O_NONBLOCK);
    status = focus(nonblocking, BRL_TAKE_FOCUS);
    check(status == EAGAIN, "busy nonblocking client gets EAGAIN", status);
    denied_write(nonblocking);

    struct sigaction action = {.sa_handler = noop};
    sigemptyset(&action.sa_mask);
    check(sigaction(SIGUSR1, &action, NULL) == 0, "set interrupt handler", errno);
    struct request reading = {.fd = first};
    wait_for_request(&reading, process, wait_for_key);
    status = pthread_kill(reading.thread, SIGUSR1);
    check(status == 0, "interrupt a blocked read", status);
    join(&reading);
    check(reading.result == EINTR, "blocked read returns EINTR", reading.result);

    struct request second = {.fd = client(0)};
    struct request closed = {.fd = client(0)};
    struct request last = {.fd = client(0)};
    raw(second.fd);
    raw(last.fd);
    wait_for_request(&second, process, take_focus);
    wait_for_request(&closed, process, take_focus);
    wait_for_request(&last, process, take_focus);
    check(close(closed.fd) == 0, "close a waiting client", errno);
    join(&closed);
    check(closed.result != 0, "closed waiter leaves the queue", closed.result);

    denied_write(second.fd);
    row(first, 0x01, 1);
    status = focus(first, BRL_RELEASE_FOCUS);
    check(status == 0, "release first owner", status);
    join(&second);
    check(second.result == 0, "first waiter becomes owner", second.result);
    check(!atomic_load(&last.done), "last waiter remains queued", 0);
    denied_write(first);
    row(second.fd, 0x03, 2);

    check(close(second.fd) == 0, "close the current owner", errno);
    join(&last);
    check(last.result == 0, "last live waiter becomes owner", last.result);
    denied_write(first);
    row(last.fd, 0x09, 3);
    status = focus(last.fd, BRL_RELEASE_FOCUS);
    check(status == 0, "release last owner", status);
    status = focus(first, BRL_TAKE_FOCUS);
    check(status == 0, "nonblocking caller did not enter the queue", status);
    puts("Focus order, closing a waiter, closing an owner and blocked read interrupt passed.");
    return EXIT_SUCCESS;
}
