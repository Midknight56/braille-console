/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include "baum.h"
#include "serial.h"
#include <errno.h>
#include <stdio.h>
#include <sys/dispatch.h>
#include <sys/iofunc.h>

enum { COLUMNS = 40 };
static int port;

static int write_cells(resmgr_context_t *ctx, io_write_t *msg, void *open_context)
{
    int status = iofunc_write_verify(ctx, msg, open_context, NULL);
    if (status)
        return status;
    if ((msg->i.xtype & _IO_XTYPE_MASK) != _IO_XTYPE_NONE)
        return ENOSYS;

    size_t count = _IO_WRITE_GET_NBYTES(msg);
    uint8_t cells[COLUMNS] = {0};
    if (count > sizeof cells)
        return EMSGSIZE;
    if (count) {
        ssize_t copied = resmgr_msgread(ctx, cells, count, sizeof msg->i);
        if (copied < 0)
            return errno;
        if ((size_t)copied != count)
            return EBADMSG;

        uint8_t packet[2 + 2 * COLUMNS];
        size_t length = baum_encode_display(cells, sizeof cells, packet, sizeof packet);
        if (length == 0)
            return EIO;
        status = serial_send(port, packet, length);
        if (status)
            return status;
    }
    _IO_SET_WRITE_NBYTES(ctx, count);
    return _RESMGR_NPARTS(0);
}

int main(int argc, char **argv)
{
    if (argc != 2) {
        fputs("usage: brl-lab SERIAL_DEVICE\n", stderr);
        return 2;
    }
    port = serial_open(argv[1]);
    if (port < 0) {
        perror(argv[1]);
        return 1;
    }

    dispatch_t *dispatch = dispatch_create();
    if (!dispatch)
        return 1;
    resmgr_connect_funcs_t connect;
    resmgr_io_funcs_t io;
    iofunc_attr_t attr;
    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &connect, _RESMGR_IO_NFUNCS, &io);
    iofunc_attr_init(&attr, S_IFCHR | 0222, NULL, NULL);
    io.write = write_cells;
    if (resmgr_attach(dispatch, NULL, "/dev/brl-lab", _FTYPE_ANY, 0,
                      &connect, &io, &attr) < 0) {
        perror("/dev/brl-lab");
        return 1;
    }

    dispatch_context_t *ctx = dispatch_context_alloc(dispatch);
    if (!ctx)
        return 1;
    for (;;) {
        dispatch_context_t *next = dispatch_block(ctx);
        if (!next) {
            if (errno == EINTR)
                continue;
            return 1;
        }
        ctx = next;
        dispatch_handler(ctx);
    }
}
