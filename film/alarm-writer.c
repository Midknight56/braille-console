/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include <stdio.h>
#include <stdlib.h>
#include <sys/slog2.h>

int main(int argc, char **argv)
{
    if (argc != 2)
        return EXIT_FAILURE;

    const slog2_buffer_set_config_t config = {
        .num_buffers = 1,
        .buffer_set_name = "film_alarm",
        .verbosity_level = SLOG2_INFO,
        .buffer_config = {{.buffer_name = "events", .num_pages = 1}}
    };
    slog2_buffer_t buffer;
    if (slog2_register(&config, &buffer, 0) != 0 ||
        slog2f(buffer, 1, SLOG2_CRITICAL, "%s", argv[1]) != 0) {
        perror("Write critical log entry");
        return EXIT_FAILURE;
    }
    puts("Critical log entry written.");
    return EXIT_SUCCESS;
}
