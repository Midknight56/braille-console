/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include <stdio.h>
#include <string.h>
#include "libbrl.h"

int main(void)
{
    char text[128];
    while (fgets(text, sizeof text, stdin)) {
        size_t length = strlen(text);
        if (!length || text[length - 1] != '\n')
            return 2;
        int status = brl_show_text(text, length - 1);
        if (status) {
            fprintf(stderr, "brl_show_text: %s\n", strerror(status));
            return 1;
        }
        puts("WRITTEN");
        fflush(stdout);
    }
    return ferror(stdin) ? 1 : 0;
}
