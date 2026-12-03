/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include "libbrl.h"
#include <stdio.h>
#include <string.h>

int main(int argc, char **argv)
{
    if (argc != 2) {
        fputs("usage: brlsay TEXT\nShows one row on the active braille profile.\n", stderr);
        return 2;
    }
    int status = brl_show_text(argv[1], strlen(argv[1]));
    if (status) {
        fprintf(stderr, "brlsay: %s\n", strerror(status));
        return 1;
    }
    return 0;
}
