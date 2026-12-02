/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include <sys/iofunc.h>
#include <sys/dispatch.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include "baum.h"
#include "serial.h"

enum { DISPLAY_WIDTH = 40 };
static int serial_fd;

static int display_write(resmgr_context_t *ctp, io_write_t *msg, iofunc_ocb_t *ocb)
{
    int status = iofunc_write_verify(ctp, msg, ocb, NULL);
    if (status)
        return status;
    if ((msg->i.xtype & _IO_XTYPE_MASK) != _IO_XTYPE_NONE)
        return ENOSYS;
    size_t count = _IO_WRITE_GET_NBYTES(msg);
    if (count > DISPLAY_WIDTH)
        return EMSGSIZE;
    if (count) {
        uint8_t cells[DISPLAY_WIDTH] = {0};
        uint8_t wire[2 + 2 * DISPLAY_WIDTH];
        ssize_t got = resmgr_msgread(ctp, cells, count, sizeof msg->i);
        if (got < 0)
            return errno;
        if ((size_t)got != count)
            return EBADMSG;
        size_t size = baum_encode_display(cells, sizeof cells, wire, sizeof wire);
        if (!size)
            return EIO;
        status = serial_send(serial_fd, wire, size);
        if (status)
            return status;
    }
    _IO_SET_WRITE_NBYTES(ctp, count);
    return _RESMGR_NPARTS(0);
}

int main(int argc, char **argv)
{
    const char *path = "/dev/ser2";
    int option;
    while ((option = getopt(argc, argv, "d:")) != -1) {
        if (option != 'd')
            return EXIT_FAILURE;
        path = optarg;
    }
    if (optind != argc) {
        fputs("usage: brl-baum [-d SERIAL_DEVICE]\n", stderr);
        return EXIT_FAILURE;
    }
    serial_fd = serial_open(path);
    if (serial_fd < 0) {
        perror(path);
        return EXIT_FAILURE;
    }
    dispatch_t *dispatch = dispatch_create();
    if (!dispatch) {
        perror("dispatch_create");
        return EXIT_FAILURE;
    }
    resmgr_connect_funcs_t connect;
    resmgr_io_funcs_t io;
    iofunc_attr_t attr;
    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &connect, _RESMGR_IO_NFUNCS, &io);
    io.write = display_write;
    iofunc_attr_init(&attr, S_IFCHR | 0666, NULL, NULL);
    if (resmgr_attach(dispatch, NULL, BRL_DEVICE, _FTYPE_ANY, 0,
                      &connect, &io, &attr) < 0) {
        perror(BRL_DEVICE);
        return EXIT_FAILURE;
    }
    dispatch_context_t *ctx = dispatch_context_alloc(dispatch);
    if (!ctx) {
        perror("dispatch_context_alloc");
        return EXIT_FAILURE;
    }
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
