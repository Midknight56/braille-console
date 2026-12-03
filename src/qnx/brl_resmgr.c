/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#ifndef BRL_POLICY_HOST_TEST
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#ifndef BRL_SERIAL_HOST_TEST
struct display_client;
#define IOFUNC_OCB_T struct display_client
#define RESMGR_OCB_T struct display_client
#include <sys/iofunc.h>
#include <sys/dispatch.h>
#include <sys/queue.h>
#include <secpol/secpol.h>
#include <fcntl.h>
#include <limits.h>
#include <pthread.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>
#include "baum.h"
#include "brl_resmgr.h"
#include "serial.h"
#include "tables.h"
#include "../libbrl/profile.h"
#endif

enum {
    MAX_DISPLAY_WIDTH = 80,
    /* Rig B uses a distinct command so either row length is unambiguous. */
    SERIAL_SILENCE_NS = 500000000,
    ROW_REFRESH_NS = 50000000,
    TIMER_TICK_NS = 10000000
};

struct serial_watch {
    uint64_t last_input;
    bool silent;
};

struct serial_row {
    uint8_t bytes[2 + 2 * MAX_DISPLAY_WIDTH];
    size_t size, offset;
    uint64_t retry_at;
};

/* The port implementation also exposes the accepted byte count on error. */
int serial_write(int fd, const uint8_t *bytes, size_t count, size_t *sent);

static bool serial_silence_check(struct serial_watch *watch, uint64_t now)
{
    if (watch->silent || now - watch->last_input < SERIAL_SILENCE_NS)
        return false;
    watch->silent = true;
    return true;
}

static bool serial_receive(struct serial_watch *watch, uint64_t now)
{
    bool was_silent = watch->silent;
    watch->silent = false;
    watch->last_input = now;
    return was_silent;
}

static bool serial_row_due(const struct serial_row *row, uint64_t now)
{
    return row->size != 0 && now >= row->retry_at;
}

static bool serial_row_queue(struct serial_row *row, const uint8_t *bytes, size_t size)
{
    if (row->offset)
        return false;
    memcpy(row->bytes, bytes, size);
    row->size = size;
    return true;
}

static int serial_row_send(struct serial_row *row, int fd, uint64_t now)
{
    size_t sent;
    int error = serial_write(fd, row->bytes + row->offset, row->size - row->offset, &sent);
    row->offset += sent;
    if (row->offset == row->size) {
        row->size = 0;
        row->offset = 0;
    } else {
        row->retry_at = now + ROW_REFRESH_NS;
    }
    return error;
}
#endif

#ifndef BRL_SERIAL_HOST_TEST
static uint32_t display_policy_id, display_type;
static const secpol_permission_t *display_permission;

static int display_access(const struct _msg_info *info)
{
    uint32_t active_id;
    if (secpol_get_policy_id(&active_id) == -1 || active_id != display_policy_id)
        return EPERM;
    if (active_id == SECPOL_POLICY_ID_NO_POLICY)
        return 0;
    if (!display_permission || secpol_check_permission(info, display_type, display_permission))
        return EPERM;
    return 0;
}

#ifndef BRL_POLICY_HOST_TEST
static const secpol_permission_t *alarm_permission;

static int alarm_access(const struct _msg_info *info)
{
    uint32_t active_id;
    if (secpol_get_policy_id(&active_id) == -1 || active_id != display_policy_id)
        return EPERM;
    if (active_id == SECPOL_POLICY_ID_NO_POLICY) {
        struct _client_info client;
        if (ConnectClientInfo(info->scoid, &client, 0) == -1 || client.cred.euid != 0)
            return EPERM;
        return 0;
    }
    if (!alarm_permission || secpol_check_permission(info, display_type, alarm_permission))
        return EPERM;
    return 0;
}

static int init_display_policy(const char *path)
{
    if (secpol_get_policy_id(&display_policy_id) == -1)
        return -1;
    if (display_policy_id == SECPOL_POLICY_ID_NO_POLICY)
        return 0;
    if (path && !secpol_open(path, SECPOL_USE_AS_DEFAULT))
        return -1;
    display_type = secpol_type_id();
    display_permission = secpol_get_permission(NULL, "brl_display", "use",
                                               SECPOL_PERM_STRICT);
    alarm_permission = secpol_get_permission(NULL, "brl_display", "alarm",
                                             SECPOL_PERM_STRICT);
    return display_permission ? 0 : -1;
}

enum { KEY_CAPACITY = 256, CURSOR_DOTS = 0xc0 };

struct pending {
    TAILQ_ENTRY(pending) link;
    struct display_client *client;
    rcvid_t rcvid;
    int scoid, coid;
    size_t events;
};
TAILQ_HEAD(wait_queue, pending);

struct display_client {
    iofunc_ocb_t base;
    bool raw;
    int32_t cursor;
    iofunc_notify_t notify[3];
    struct wait_queue readers;
};

struct serial_input {
    struct baum_decoder decoder;
    struct baum_keys keys;
    struct serial_watch watch;
};

static int serial_fd;
static int display_width = BRL_WIDTH_40;
static struct serial_row output_row;
static uint8_t next_wire[2 + 2 * MAX_DISPLAY_WIDTH];
static size_t next_size;
static uint8_t normal_cells[MAX_DISPLAY_WIDTH];
static enum brl_table text_table = BRL_COMPUTER_8;
static struct display_client *focus_owner;
static struct display_client *alarm_owner;
static struct wait_queue focus_queue = TAILQ_HEAD_INITIALIZER(focus_queue);
static struct brl_key_event keys[KEY_CAPACITY];
static size_t key_count;
static bool alarm_pressed[BRL_ENTRY_BASE + 256];

static uint64_t monotonic_ns(void)
{
    struct timespec now;
    if (clock_gettime(CLOCK_MONOTONIC, &now) == -1)
        return 0;
    return (uint64_t)now.tv_sec * UINT64_C(1000000000) + now.tv_nsec;
}

static int send_output(uint64_t now)
{
    if (output_row.offset) {
        int status = serial_row_send(&output_row, serial_fd, now);
        if (status)
            return status;
    }
    if (next_size) {
        serial_row_queue(&output_row, next_wire, next_size);
        next_size = 0;
    }
    return output_row.size ? serial_row_send(&output_row, serial_fd, now) : 0;
}

static int send_cells(const uint8_t *cells)
{
    uint64_t now = monotonic_ns();
    if (!now)
        return errno;
    next_size = baum_encode_display(cells, display_width, next_wire, sizeof next_wire);
    if (!next_size)
        return EIO;
    int status = send_output(now);
    return status == EAGAIN ? 0 : status;
}

static struct display_client *client_open(resmgr_context_t *ctp, iofunc_attr_t *attr)
{
    (void)ctp;
    (void)attr;
    struct display_client *client = calloc(1, sizeof *client);
    if (client) {
        client->cursor = -1;
        IOFUNC_NOTIFY_INIT(client->notify);
        TAILQ_INIT(&client->readers);
    }
    return client;
}

static int defer(struct wait_queue *queue, resmgr_context_t *ctp,
                 struct display_client *client, size_t events)
{
    struct pending *request = malloc(sizeof *request);
    if (!request)
        return ENOMEM;
    *request = (struct pending){
        .client = client, .rcvid = ctp->rcvid, .scoid = ctp->info.scoid,
        .coid = ctp->info.coid, .events = events
    };
    TAILQ_INSERT_TAIL(queue, request, link);
    return _RESMGR_NOREPLY;
}

static void finish(struct wait_queue *queue, struct pending *request)
{
    TAILQ_REMOVE(queue, request, link);
    free(request);
}

static void cancel_closed(struct wait_queue *queue, const struct display_client *client,
                          const resmgr_context_t *ctp)
{
    struct pending *request, *next;
    TAILQ_FOREACH_SAFE(request, queue, link, next) {
        if (request->client == client &&
            (!ctp || (request->scoid == ctp->info.scoid && request->coid == ctp->info.coid))) {
            MsgError(request->rcvid, EBADF);
            finish(queue, request);
        }
    }
}

static bool cancel_reply(struct wait_queue *queue, rcvid_t rcvid)
{
    struct pending *request;
    TAILQ_FOREACH(request, queue, link) {
        if (request->rcvid == rcvid) {
            MsgError(rcvid, -1);
            finish(queue, request);
            return true;
        }
    }
    return false;
}

static bool reply_to_focus(rcvid_t rcvid)
{
    struct _msg_info info;
    if (MsgInfo(rcvid, &info) == -1)
        return false;
    if (info.flags & _NTO_MI_UNBLOCK_REQ) {
        MsgError(rcvid, -1);
        return false;
    }
    int status = display_access(&info);
    if (status) {
        MsgError(rcvid, status);
        return false;
    }
    struct _io_devctl_reply reply = {0};
    return MsgReply(rcvid, EOK, &reply, sizeof reply) == 0;
}

static void promote_focus(void)
{
    while (!focus_owner && !TAILQ_EMPTY(&focus_queue)) {
        struct pending *request = TAILQ_FIRST(&focus_queue);
        if (reply_to_focus(request->rcvid))
            focus_owner = request->client;
        finish(&focus_queue, request);
    }
    if (focus_owner) {
        struct pending *request, *next;
        TAILQ_FOREACH_SAFE(request, &focus_queue, link, next) {
            if (request->client == focus_owner) {
                reply_to_focus(request->rcvid);
                finish(&focus_queue, request);
            }
        }
    }
}

static void release_focus(void)
{
    focus_owner = NULL;
    if (!alarm_owner) {
        key_count = 0;
        promote_focus();
    }
}

static int release_alarm(void)
{
    alarm_owner = NULL;
    key_count = 0;
    int status = send_cells(normal_cells);
    if (!focus_owner)
        promote_focus();
    return status;
}

static void client_free(struct display_client *client)
{
    cancel_closed(&focus_queue, client, NULL);
    cancel_closed(&client->readers, client, NULL);
    iofunc_notify_remove(NULL, client->notify);
    if (focus_owner == client)
        release_focus();
    if (alarm_owner == client)
        release_alarm();
    free(client);
}

static int display_close(resmgr_context_t *ctp, io_close_t *msg,
                         struct display_client *client)
{
    cancel_closed(&focus_queue, client, ctp);
    cancel_closed(&client->readers, client, ctp);
    for (int i = 0; i < 3; ++i)
        iofunc_notify_trigger_strict(ctp, client->notify, INT_MAX, i);
    iofunc_notify_remove(ctp, client->notify);
    return iofunc_close_dup_default(ctp, msg, &client->base);
}

static int display_unblock(resmgr_context_t *ctp, io_pulse_t *msg,
                           struct display_client *client)
{
    int status = iofunc_unblock_default(ctp, msg, &client->base);
    if (status != _RESMGR_DEFAULT)
        return status;
    struct _msg_info info;
    if (MsgInfo(ctp->rcvid, &info) == 0 && (info.flags & _NTO_MI_UNBLOCK_REQ)) {
        if (!cancel_reply(&client->readers, ctp->rcvid))
            cancel_reply(&focus_queue, ctp->rcvid);
    }
    return _RESMGR_NOREPLY;
}

static struct display_client *key_owner(void)
{
    return alarm_owner ? alarm_owner : focus_owner;
}

static size_t readable(const struct display_client *client)
{
    return client == key_owner() ? key_count : 0;
}

static void consume_keys(size_t count)
{
    key_count -= count;
    memmove(keys, keys + count, key_count * sizeof keys[0]);
}

int brl_queue_keys(const struct brl_key_event *events, size_t count)
{
    struct display_client *client = key_owner();
    size_t previous_count = key_count;
    bool full = false;
    for (size_t i = 0; i < count; ++i) {
        struct brl_key_event event = events[i];
        if (event.code < sizeof alarm_pressed / sizeof alarm_pressed[0]) {
            bool was_alarm_key = alarm_pressed[event.code];
            alarm_pressed[event.code] = event.pressed && (was_alarm_key || alarm_owner);
            /* Keep a release with the alarm that received its press. */
            if (was_alarm_key && !alarm_owner)
                continue;
        }
        if (client) {
            if (key_count < KEY_CAPACITY)
                keys[key_count++] = event;
            else
                full = true;
        }
    }
    if (full) {
        key_count = previous_count;
        return ENOSPC;
    }
    if (!client)
        return 0;

    struct pending *request;
    while (key_count && (request = TAILQ_FIRST(&client->readers))) {
        struct _msg_info info;
        size_t n = request->events < key_count ? request->events : key_count;
        size_t bytes = n * sizeof keys[0];
        if (MsgInfo(request->rcvid, &info) == 0) {
            int status = display_access(&info);
            if (status)
                MsgError(request->rcvid, status);
            else if (MsgReply(request->rcvid, (int)bytes, keys, bytes) == 0)
                consume_keys(n);
        }
        finish(&client->readers, request);
    }
    if (key_count)
        iofunc_notify_trigger(client->notify, (int)key_count, IOFUNC_NOTIFY_INPUT);
    return 0;
}

static int serial_ready(select_context_t *ctp, int fd, unsigned flags, void *handle)
{
    (void)ctp;
    (void)flags;
    struct serial_input *input = handle;
    uint8_t bytes[128];
    int count = readcond(fd, bytes, sizeof bytes, 0, 0, 0);
    if (count < 0) {
        if (errno != EINTR && errno != EAGAIN)
            perror("read braille port");
        return 0;
    }
    if (count == 0)
        return 0;
    uint64_t time_ns = monotonic_ns();
    if (time_ns && serial_receive(&input->watch, time_ns))
        fputs("Braille serial input resumed\n", stderr);
    for (int i = 0; i < count; ++i) {
        struct baum_packet packet;
        if (!baum_decode_byte(&input->decoder, bytes[i], &packet))
            continue;
        if (packet.code == BAUM_ROUTING_KEY && packet.data[0] > display_width)
            continue;
        struct brl_key_event events[16];
        int n = baum_decode_keys(&input->keys, &packet, time_ns, events,
                                 sizeof events / sizeof events[0]);
        if (n > 0)
            brl_queue_keys(events, n);
    }
    return 0;
}

static int serial_timer_pulse(message_context_t *ctp, int code, unsigned flags, void *handle)
{
    (void)ctp;
    (void)code;
    (void)flags;
    struct serial_input *input = handle;
    uint64_t now = monotonic_ns();
    if (!now)
        return 0;
    if (serial_silence_check(&input->watch, now)) {
        input->decoder = (struct baum_decoder){0};
        fputs("Braille serial peer silent\n", stderr);
    }
    if (serial_row_due(&output_row, now))
        send_output(now);
    return 0;
}

static int start_serial_timer(dispatch_t *dispatch, struct serial_input *input,
                              int priority, timer_t *timer)
{
    int code = pulse_attach(dispatch, MSG_FLAG_ALLOC_PULSE, 0, serial_timer_pulse, input);
    if (code == -1)
        return -1;
    int coid = message_connect(dispatch, MSG_FLAG_SIDE_CHANNEL);
    if (coid == -1)
        return -1;
    struct sigevent event;
    SIGEV_PULSE_INIT(&event, coid, priority, code, 0);
    if (timer_create(CLOCK_MONOTONIC, &event, timer) == -1)
        return -1;
    const struct itimerspec tick = {
        .it_value = {.tv_nsec = TIMER_TICK_NS}, .it_interval = {.tv_nsec = TIMER_TICK_NS}
    };
    return timer_settime(*timer, 0, &tick, NULL);
}

static int display_read(resmgr_context_t *ctp, io_read_t *msg, struct display_client *client)
{
    int status = display_access(&ctp->info);
    if (status)
        return status;
    int nonblock;
    status = iofunc_read_verify(ctp, msg, &client->base, &nonblock);
    if (status)
        return status;
    if ((msg->i.xtype & _IO_XTYPE_MASK) != _IO_XTYPE_NONE)
        return ENOSYS;
    size_t capacity = _IO_READ_GET_NBYTES(msg) / sizeof keys[0];
    if (!capacity)
        return EINVAL;
    size_t count = readable(client);
    if (!count)
        return nonblock ? EAGAIN : defer(&client->readers, ctp, client, capacity);
    if (count > capacity)
        count = capacity;
    size_t bytes = count * sizeof keys[0];
    ssize_t sent = resmgr_msgwrite(ctp, keys, bytes, 0);
    if (sent < 0)
        return errno;
    if ((size_t)sent != bytes)
        return EIO;
    consume_keys(count);
    _IO_SET_READ_NBYTES(ctp, bytes);
    return _RESMGR_NPARTS(0);
}

static int display_notify(resmgr_context_t *ctp, io_notify_t *msg,
                          struct display_client *client)
{
    int status = display_access(&ctp->info);
    if (status)
        return status;
    int ready = _NOTIFY_COND_OUTPUT;
    if (readable(client))
        ready |= _NOTIFY_COND_INPUT;
    return iofunc_notify(ctp, msg, client->notify, ready, NULL, NULL);
}

static int control_reply(resmgr_context_t *ctp, io_devctl_t *msg,
                         const void *data, size_t size)
{
    msg->o = (struct _io_devctl_reply){.nbytes = size};
    if (size)
        memcpy(_DEVCTL_DATA(msg->o), data, size);
    return _RESMGR_PTR(ctp, &msg->o, sizeof msg->o + size);
}

static int control_data(resmgr_context_t *ctp, io_devctl_t *msg, void *data, size_t size)
{
    if (msg->i.nbytes != size)
        return EINVAL;
    ssize_t got = resmgr_msgread(ctp, data, size, sizeof msg->i);
    if (got < 0)
        return errno;
    return (size_t)got == size ? 0 : EINVAL;
}

static int display_control(resmgr_context_t *ctp, io_devctl_t *msg,
                           struct display_client *client)
{
    int status = iofunc_devctl_default(ctp, msg, &client->base);
    if (status != _RESMGR_DEFAULT)
        return status;
    switch (msg->i.dcmd) {
    case BRL_ALARM_TAKE:
    case BRL_ALARM_RELEASE:
        status = alarm_access(&ctp->info);
        if (status)
            return status;
        if (msg->i.nbytes)
            return EINVAL;
        break;
    case BRL_SET_RAW:
    case BRL_SET_CURSOR:
    case BRL_TAKE_FOCUS:
    case BRL_RELEASE_FOCUS:
        status = display_access(&ctp->info);
        if (status)
            return status;
        break;
    }
    switch (msg->i.dcmd) {
    case BRL_GET_SIZE: {
        const struct brl_size size = {.columns = display_width, .rows = 1};
        if (msg->i.nbytes < sizeof size)
            return EINVAL;
        return control_reply(ctp, msg, &size, sizeof size);
    }
    case BRL_GET_IDENTITY: {
        struct brl_identity identity = {0};
        if (msg->i.nbytes < sizeof identity)
            return EINVAL;
        strcpy(identity.name, display_width == BRL_WIDTH_80 ? BRL_PROFILE_80 : BRL_PROFILE_40);
        return control_reply(ctp, msg, &identity, sizeof identity);
    }
    case BRL_SET_RAW: {
        struct brl_raw_mode mode;
        status = control_data(ctp, msg, &mode, sizeof mode);
        if (status)
            return status;
        if (mode.enabled > 1)
            return EINVAL;
        client->raw = mode.enabled == 1;
        break;
    }
    case BRL_SET_CURSOR: {
        if (focus_owner != client)
            return EACCES;
        struct brl_cursor cursor;
        status = control_data(ctp, msg, &cursor, sizeof cursor);
        if (status)
            return status;
        if (cursor.column < -1 || cursor.column >= display_width)
            return EINVAL;
        client->cursor = cursor.column;
        break;
    }
    case BRL_TAKE_FOCUS:
        if (alarm_owner == client)
            return EBUSY;
        if (focus_owner == client)
            break;
        if (focus_owner || alarm_owner) {
            if (client->base.ioflag & O_NONBLOCK)
                return EAGAIN;
            return defer(&focus_queue, ctp, client, 0);
        }
        focus_owner = client;
        break;
    case BRL_RELEASE_FOCUS:
        if (focus_owner != client)
            return EACCES;
        release_focus();
        break;
    case BRL_ALARM_TAKE:
        if (alarm_owner == client)
            break;
        if (alarm_owner || focus_owner == client)
            return EBUSY;
        alarm_owner = client;
        key_count = 0;
        next_size = 0;
        if (!output_row.offset)
            output_row.size = 0;
        break;
    case BRL_ALARM_RELEASE:
        if (alarm_owner != client)
            return EACCES;
        status = release_alarm();
        if (status)
            return status;
        break;
    default:
        return _RESMGR_DEFAULT;
    }
    return control_reply(ctp, msg, NULL, 0);
}

static int display_write(resmgr_context_t *ctp, io_write_t *msg, struct display_client *client)
{
    int status = display_access(&ctp->info);
    if (status)
        return status;
    status = iofunc_write_verify(ctp, msg, &client->base, NULL);
    if (status)
        return status;
    if ((msg->i.xtype & _IO_XTYPE_MASK) != _IO_XTYPE_NONE)
        return ENOSYS;
    size_t count = _IO_WRITE_GET_NBYTES(msg);
    if (count) {
        if (focus_owner != client && alarm_owner != client)
            return EACCES;
        if (client->raw && count > (size_t)display_width)
            return EMSGSIZE;
        char text[4 * (MAX_DISPLAY_WIDTH + 1) + 1];
        uint8_t cells[MAX_DISPLAY_WIDTH] = {0};
        size_t limit = brl_text_limit(display_width);
        size_t received = !client->raw && count > limit ? limit + 1 : count;
        void *payload = client->raw ? (void *)cells : (void *)text;
        ssize_t got = resmgr_msgread(ctp, payload, received, sizeof msg->i);
        if (got < 0)
            return errno;
        if ((size_t)got != received)
            return EBADMSG;
        if (!client->raw) {
            uint8_t dots[3 * sizeof text];
            size_t used, length = brl_text_prefix(text, received, limit);
            status = brl_text_to_dots(text_table, text, length, dots, sizeof dots, &used);
            if (status)
                return status;
            memcpy(cells, dots, used < (size_t)display_width ? used : (size_t)display_width);
            if (client->cursor >= 0)
                cells[client->cursor] |= CURSOR_DOTS;
        }
        if (focus_owner == client)
            memcpy(normal_cells, cells, display_width);
        if (!alarm_owner || alarm_owner == client) {
            status = send_cells(cells);
            if (status)
                return status;
        }
    }
    _IO_SET_WRITE_NBYTES(ctp, count);
    return _RESMGR_NPARTS(0);
}

static int usage(void)
{
    fputs("usage: brl-baum [-d SERIAL_DEVICE] [-t english] [-P POLICY_FILE] [-p PRIORITY] [-w 40|80]\n",
          stderr);
    return EXIT_FAILURE;
}

int main(int argc, char **argv)
{
    const char *path = "/dev/ser2";
    const char *policy_path = NULL;
    int priority = 0;
    int option;
    while ((option = getopt(argc, argv, "d:t:P:p:w:")) != -1) {
        if (option == 'd')
            path = optarg;
        else if (option == 't' && strcmp(optarg, "english") == 0)
            text_table = BRL_ENGLISH_UNCONTRACTED;
        else if (option == 'P')
            policy_path = optarg;
        else if (option == 'w' && strcmp(optarg, "40") == 0)
            display_width = BRL_WIDTH_40;
        else if (option == 'w' && strcmp(optarg, "80") == 0)
            display_width = BRL_WIDTH_80;
        else if (option == 'p') {
            char *end;
            errno = 0;
            long parsed = strtol(optarg, &end, 10);
            if (errno || end == optarg || *end || parsed < 1 || parsed > INT_MAX)
                return usage();
            priority = (int)parsed;
        }
        else
            return usage();
    }
    if (optind != argc)
        return usage();
    if (init_display_policy(policy_path) == -1) {
        perror("braille display policy");
        return EXIT_FAILURE;
    }
    serial_fd = serial_open(path);
    if (serial_fd < 0) {
        perror(path);
        return EXIT_FAILURE;
    }
    dispatch_t *dispatch;
    int policy;
    struct sched_param sched;
    int status = pthread_getschedparam(pthread_self(), &policy, &sched);
    if (!status && priority)
        status = pthread_setschedprio(pthread_self(), priority);
    if (status) {
        errno = status;
        perror("braille dispatch priority");
        return EXIT_FAILURE;
    }
    if (priority) {
        int channel = ChannelCreate(_NTO_CHF_FIXED_PRIORITY | _NTO_CHF_UNBLOCK |
                                    _NTO_CHF_DISCONNECT);
        if (channel == -1) {
            perror("braille dispatch channel");
            return EXIT_FAILURE;
        }
        dispatch = dispatch_create_channel(channel, 0);
    } else {
        dispatch = dispatch_create();
    }
    if (!dispatch) {
        perror("dispatch_create");
        return EXIT_FAILURE;
    }
    resmgr_connect_funcs_t connect;
    resmgr_io_funcs_t io;
    iofunc_attr_t attr;
    iofunc_funcs_t mount_funcs = {
        .nfuncs = _IOFUNC_NFUNCS, .ocb_calloc = client_open, .ocb_free = client_free
    };
    iofunc_mount_t mount;
    if (iofunc_mount_init(&mount, sizeof mount) != EOK)
        return EXIT_FAILURE;
    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &connect, _RESMGR_IO_NFUNCS, &io);
    io.read = display_read;
    io.write = display_write;
    io.devctl = display_control;
    io.notify = display_notify;
    io.close_dup = display_close;
    io.unblock = display_unblock;
    iofunc_attr_init(&attr, S_IFCHR | 0666, NULL, NULL);
    mount.funcs = &mount_funcs;
    attr.mount = &mount;
    if (resmgr_attach(dispatch, NULL, BRL_DEVICE, _FTYPE_ANY, 0,
                      &connect, &io, &attr) < 0) {
        perror(BRL_DEVICE);
        return EXIT_FAILURE;
    }
    struct serial_input input = {.watch.last_input = monotonic_ns()};
    if (select_attach(dispatch, NULL, serial_fd, SELECT_FLAG_READ,
                      serial_ready, &input) == -1) {
        perror("watch braille port");
        return EXIT_FAILURE;
    }
    int pulse_priority = priority ? priority : sched.sched_priority;
    timer_t timer;
    if (!input.watch.last_input || start_serial_timer(dispatch, &input, pulse_priority, &timer) == -1) {
        perror("braille serial timer");
        return EXIT_FAILURE;
    }
    dispatch_context_t *ctx = dispatch_context_alloc(dispatch);
    if (!ctx) {
        perror("dispatch_context_alloc");
        return EXIT_FAILURE;
    }
    fprintf(stderr, "Braille dispatch priority %d, timer pulse priority %d\n",
            pulse_priority, pulse_priority);
    for (;;) {
        dispatch_context_t *ready = dispatch_block(ctx);
        if (!ready) {
            if (errno == EINTR)
                continue;
            perror("dispatch_block");
            return EXIT_FAILURE;
        }
        ctx = ready;
        dispatch_handler(ctx);
    }
}
#endif
#endif
