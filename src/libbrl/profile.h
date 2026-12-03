/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#ifndef BRL_PROFILE_H
#define BRL_PROFILE_H

#include "brl.h"
#include <errno.h>
#include <stddef.h>
#include <string.h>

enum { BRL_WIDTH_40 = 40, BRL_WIDTH_80 = 80 };
#define BRL_PROFILE_40 "Baum Vario 40"
#define BRL_PROFILE_80 "Baum Vario 80"

static inline int brl_profile_width(int fd, size_t *width)
{
    struct brl_identity identity;
    int status;
    do {
        status = devctl(fd, BRL_GET_IDENTITY, &identity, sizeof identity, NULL);
    } while (status == EINTR);
    if (status)
        return status;
    if (!strncmp(identity.name, BRL_PROFILE_40, sizeof identity.name))
        *width = BRL_WIDTH_40;
    else if (!strncmp(identity.name, BRL_PROFILE_80, sizeof identity.name))
        *width = BRL_WIDTH_80;
    else
        return ENOTSUP;
    return 0;
}

/* One more character gives the English table a lookahead at the edge. */
static inline size_t brl_text_limit(size_t width)
{
    return 4 * (width + 1);
}

static inline size_t brl_text_prefix(const char *text, size_t length, size_t limit)
{
    if (length <= limit)
        return length;
    while (limit && ((unsigned char)text[limit] & 0xc0) == 0x80)
        --limit;
    return limit;
}

#endif
