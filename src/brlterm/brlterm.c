/* Copyright 2026 Adrian Ferguson
 * SPDX-License-Identifier: Apache-2.0 */
#include "brl.h"
#include "screen_model.h"

#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/wait.h>
#include <termios.h>
#include <unistd.h>
#include <unix.h>

enum { TERM_ROWS = 24, TERM_COLUMNS = 80, MAX_DISPLAY_COLUMNS = 255 };

struct view {
    size_t width, row, pan;
    bool follows_cursor;
    bool drawn;
    int32_t last_cursor;
    size_t last_length;
    char last[4 * MAX_DISPLAY_COLUMNS];
};

static volatile sig_atomic_t interrupted;

static void stop(int signal)
{
    interrupted = signal;
}

static int handle_signals(void)
{
    const int signals[] = {SIGHUP, SIGINT, SIGQUIT, SIGTERM};
    struct sigaction action = {.sa_handler = stop};
    sigemptyset(&action.sa_mask);
    for (size_t i = 0; i < sizeof signals / sizeof *signals; ++i)
        if (sigaction(signals[i], &action, NULL) < 0)
            return -1;
    return 0;
}

static int control(int fd, int request, void *data, size_t size)
{
    int status = devctl(fd, request, data, size, NULL);
    if (status) {
        errno = status;
        return -1;
    }
    return 0;
}

static int write_all(int fd, const void *data, size_t count)
{
    const char *bytes = data;
    while (count && !interrupted) {
        ssize_t written = write(fd, bytes, count);
        if (written < 0 && errno == EINTR)
            continue;
        if (written <= 0) {
            if (written == 0)
                errno = EIO;
            return -1;
        }
        bytes += written;
        count -= (size_t)written;
    }
    if (count) {
        errno = EINTR;
        return -1;
    }
    return 0;
}

static size_t encode(uint32_t scalar, char *out)
{
    if (scalar < 0x80) {
        out[0] = (char)scalar;
        return 1;
    }
    if (scalar < 0x800) {
        out[0] = (char)(0xc0 | scalar >> 6);
        out[1] = (char)(0x80 | (scalar & 0x3f));
        return 2;
    }
    if (scalar < 0x10000) {
        out[0] = (char)(0xe0 | scalar >> 12);
        out[1] = (char)(0x80 | (scalar >> 6 & 0x3f));
        out[2] = (char)(0x80 | (scalar & 0x3f));
        return 3;
    }
    out[0] = (char)(0xf0 | scalar >> 18);
    out[1] = (char)(0x80 | (scalar >> 12 & 0x3f));
    out[2] = (char)(0x80 | (scalar >> 6 & 0x3f));
    out[3] = (char)(0x80 | (scalar & 0x3f));
    return 4;
}

static size_t page_at(const struct view *view, size_t column)
{
    return column / view->width * view->width;
}

static void follow(const struct brl_screen *screen, struct view *view)
{
    size_t column;
    brl_screen_cursor(screen, &view->row, &column);
    view->pan = page_at(view, column);
    view->follows_cursor = true;
}

static int render(int display, const struct brl_screen *screen, struct view *view)
{
    if (view->follows_cursor)
        follow(screen, view);
    const uint32_t *line = brl_screen_line(screen, view->row);
    size_t row, column, count = 0;
    char text[4 * MAX_DISPLAY_COLUMNS];
    brl_screen_cursor(screen, &row, &column);
    struct brl_cursor cursor = {.column = -1};
    if (brl_screen_cursor_visible(screen) && row == view->row &&
        column >= view->pan && column - view->pan < view->width)
        cursor.column = (int32_t)(column - view->pan);
    for (size_t i = 0; i < view->width; ++i) {
        size_t cell = view->pan + i;
        count += encode(cell < TERM_COLUMNS ? line[cell] : ' ', text + count);
    }
    if (view->drawn && cursor.column == view->last_cursor &&
        count == view->last_length && !memcmp(text, view->last, count))
        return 0;
    if (control(display, BRL_SET_CURSOR, &cursor, sizeof cursor) < 0)
        return -1;
    ssize_t written;
    do {
        written = write(display, text, count);
    } while (written < 0 && errno == EINTR && !interrupted);
    if (written < 0)
        return -1;
    if ((size_t)written != count) {
        errno = EIO;
        return -1;
    }
    memcpy(view->last, text, count);
    view->last_length = count;
    view->last_cursor = cursor.column;
    view->drawn = true;
    return 0;
}

static size_t last_column(const uint32_t *line)
{
    size_t end = TERM_COLUMNS - 1;
    while (end && line[end] == ' ')
        --end;
    return end;
}

static int route(int master, const struct brl_screen *screen,
                 const struct view *view, size_t cell, size_t row, size_t column)
{
    size_t target = view->pan + cell;
    if (row != view->row || cell >= view->width || target >= TERM_COLUMNS ||
        !brl_screen_cursor_visible(screen))
        return 0;
    /* Ask the terminal program to move. Only its output can move the model. */
    char keys[3 * (TERM_COLUMNS - 1)];
    size_t count = 0;
    bool left = target < column;
    size_t distance = left ? column - target : target - column;
    char prefix = brl_screen_application_cursor(screen) ? 'O' : '[';
    for (size_t i = 0; i < distance; ++i) {
        keys[count++] = '\033';
        keys[count++] = prefix;
        keys[count++] = left ? 'D' : 'C';
    }
    return write_all(master, keys, count);
}

static int key_press(int master, const struct brl_screen *screen, struct view *view,
                     const struct brl_key_event *event)
{
    if (event->type != BRL_EVENT_KEY || !event->pressed)
        return 0;
    size_t row, column;
    brl_screen_cursor(screen, &row, &column);
    switch (event->code) {
        case BRL_PAN_LEFT:
            if (view->pan) {
                view->pan -= view->width;
                view->follows_cursor = false;
            }
            break;
        case BRL_PAN_RIGHT: {
            size_t last = last_column(brl_screen_line(screen, view->row));
            if (view->row == row && column > last)
                last = column;
            if (view->pan < page_at(view, last)) {
                view->pan += view->width;
                view->follows_cursor = false;
            }
            break;
        }
        case BRL_LINE_UP:
        case BRL_LINE_DOWN:
            if (event->code == BRL_LINE_UP && view->row > 0)
                --view->row;
            else if (event->code == BRL_LINE_DOWN && view->row < TERM_ROWS - 1)
                ++view->row;
            else
                break;
            if (view->row == row)
                follow(screen, view);
            else {
                view->pan = 0;
                view->follows_cursor = false;
            }
            break;
        default:
            if (event->code >= BRL_ROUTING_BASE && event->code < BRL_DISPLAY_BASE)
                return route(master, screen, view, event->code - BRL_ROUTING_BASE, row, column);
            break;
    }
    return 0;
}

static int read_keys(int master, int display, struct brl_screen *screen, struct view *view)
{
    struct brl_key_event events[16];
    ssize_t count = read(display, events, sizeof events);
    if (count < 0)
        return errno == EINTR || errno == EAGAIN ? 0 : -1;
    if (count == 0 || (size_t)count % sizeof events[0]) {
        errno = EIO;
        return -1;
    }
    for (size_t i = 0; i < (size_t)count / sizeof events[0]; ++i) {
        if (key_press(master, screen, view, &events[i]) < 0 ||
            render(display, screen, view) < 0)
            return -1;
    }
    return 0;
}

static int relay(int master, int display, struct brl_screen *screen, struct view *view)
{
    enum { PTY, DISPLAY, KEYBOARD };
    struct pollfd fds[] = {
        [PTY] = {master, POLLIN, 0},
        [DISPLAY] = {display, POLLIN, 0},
        [KEYBOARD] = {STDIN_FILENO, POLLIN, 0}
    };
    uint8_t buffer[4096];
    while (!interrupted) {
        if (poll(fds, sizeof fds / sizeof *fds, 250) < 0) {
            if (errno == EINTR)
                continue;
            return -1;
        }
        if (fds[PTY].revents) {
            ssize_t count = read(master, buffer, sizeof buffer);
            if (count == 0 || (count < 0 && errno == EIO))
                return 0;
            if (count < 0 && errno == EINTR)
                continue;
            if (count < 0 || write_all(STDOUT_FILENO, buffer, (size_t)count) < 0)
                return -1;
            brl_screen_feed(screen, buffer, (size_t)count);
            if (render(display, screen, view) < 0)
                return -1;
        }
        if ((fds[DISPLAY].revents & POLLIN) && read_keys(master, display, screen, view) < 0)
            return -1;
        if (fds[DISPLAY].revents & (POLLERR | POLLHUP | POLLNVAL)) {
            errno = EIO;
            return -1;
        }
        if (fds[KEYBOARD].revents) {
            ssize_t count = read(STDIN_FILENO, buffer, sizeof buffer);
            if (count == 0)
                fds[KEYBOARD].fd = -1;
            else if (count < 0 && errno != EINTR)
                return -1;
            else if (count > 0) {
                view->follows_cursor = true;
                if (write_all(master, buffer, (size_t)count) < 0 || render(display, screen, view) < 0)
                    return -1;
            }
        }
    }
    return -1;
}

static pid_t start_shell(int *master, int display)
{
    int slave;
    struct winsize size = {.ws_row = TERM_ROWS, .ws_col = TERM_COLUMNS};
    if (openpty(master, &slave, NULL, NULL, NULL) < 0)
        return -1;
    pid_t pid = -1;
    if (ioctl(slave, TIOCSWINSZ, &size) == 0)
        pid = fork();
    if (pid == 0) {
        close(*master);
        close(display);
        if (signal(SIGPIPE, SIG_DFL) == SIG_ERR || login_tty(slave) < 0 ||
            setenv("TERM", "xterm", 1) < 0 ||
            setenv("PS1", "brl> ", 0) < 0 || setenv("PS2", "> ", 0) < 0) {
            perror("Shell setup");
            _exit(1);
        }
        execl("/bin/sh", "sh", "-i", (char *)NULL);
        perror("/bin/sh");
        _exit(127);
    }
    int error = errno;
    close(slave);
    if (pid < 0)
        close(*master);
    errno = error;
    return pid;
}

static int read_console(int display, struct brl_screen *screen, struct view *view)
{
    struct termios saved;
    bool keyboard = isatty(STDIN_FILENO);
    if (keyboard) {
        if (tcgetattr(STDIN_FILENO, &saved) < 0)
            return -1;
        struct termios raw = saved;
        cfmakeraw(&raw);
        if (tcsetattr(STDIN_FILENO, TCSANOW, &raw) < 0)
            return -1;
    }
    int status = EXIT_FAILURE, master;
    pid_t child = start_shell(&master, display);
    if (child >= 0) {
        int result = relay(master, display, screen, view);
        int error = errno;
        if (keyboard) {
            tcsetattr(STDIN_FILENO, TCSANOW, &saved);
            keyboard = false;
        }
        close(master);
        if (result < 0 && !interrupted) {
            errno = error;
            perror("Console relay");
        }
        if (result < 0)
            kill(child, SIGKILL);
        int child_status;
        pid_t waited;
        do {
            waited = waitpid(child, &child_status, 0);
        } while (waited < 0 && errno == EINTR);
        if (result == 0 && waited == child && WIFEXITED(child_status))
            status = WEXITSTATUS(child_status);
    } else {
        perror("Start shell");
    }
    if (keyboard)
        tcsetattr(STDIN_FILENO, TCSANOW, &saved);
    return status;
}

int main(int argc, char **argv)
{
    (void)argv;
    if (argc != 1) {
        fputs("usage: brlterm\n", stderr);
        return 2;
    }
    if (handle_signals() < 0 || signal(SIGPIPE, SIG_IGN) == SIG_ERR) {
        perror("Signal setup");
        return EXIT_FAILURE;
    }
    int display = open(BRL_DEVICE, O_RDWR);
    if (display < 0) {
        perror(BRL_DEVICE);
        return EXIT_FAILURE;
    }
    struct brl_size size;
    struct brl_raw_mode mode = {0};
    struct brl_screen *screen = NULL;
    int status = EXIT_FAILURE;
    if (control(display, BRL_GET_SIZE, &size, sizeof size) < 0 ||
        control(display, BRL_SET_RAW, &mode, sizeof mode) < 0 ||
        control(display, BRL_TAKE_FOCUS, NULL, 0) < 0) {
        if (!interrupted)
            perror(BRL_DEVICE);
    } else if (!size.columns || size.columns > MAX_DISPLAY_COLUMNS || size.rows != 1) {
        fputs("Unsupported braille display size\n", stderr);
    } else if (!(screen = brl_screen_create(TERM_ROWS, TERM_COLUMNS))) {
        perror("Create console screen");
    } else {
        struct view view = {.width = size.columns, .follows_cursor = true};
        status = read_console(display, screen, &view);
        if (status < 0) {
            perror("Keyboard setup");
            status = EXIT_FAILURE;
        }
    }
    brl_screen_destroy(screen);
    close(display);
    return interrupted ? 128 + interrupted : status;
}
