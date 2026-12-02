#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/ioctl.h>
#include <sys/wait.h>
#include <termios.h>
#include <unistd.h>
#include <unix.h>

static int write_all(int fd, const char *data, size_t count)
{
    while (count > 0) {
        ssize_t written = write(fd, data, count);
        if (written < 0 && errno == EINTR)
            continue;
        if (written <= 0)
            return -1;
        data += written;
        count -= (size_t)written;
    }
    return 0;
}

static int relay(int master, int log_fd)
{
    struct pollfd fds[] = {
        {master, POLLIN, 0},
        {STDIN_FILENO, POLLIN, 0},
    };
    char buffer[4096];

    for (;;) {
        if (poll(fds, 2, -1) < 0) {
            if (errno == EINTR)
                continue;
            return -1;
        }

        if (fds[0].revents) {
            ssize_t count = read(master, buffer, sizeof buffer);
            if (count == 0 || (count < 0 && errno == EIO))
                return 0;
            if (count < 0 && errno == EINTR)
                continue;
            if (count < 0 || write_all(log_fd, buffer, (size_t)count) < 0)
                return -1;
        }

        if (fds[1].revents) {
            ssize_t count = read(STDIN_FILENO, buffer, sizeof buffer);
            if (count == 0) {
                fds[1].fd = -1;
                continue;
            }
            if (count < 0 && errno == EINTR)
                continue;
            if (count < 0 || write_all(master, buffer, (size_t)count) < 0)
                return -1;
        }
    }
}

int main(int argc, char **argv)
{
    if (argc != 2) {
        fprintf(stderr, "usage: brlterm LOG\n");
        return 2;
    }
    int log_fd = open(argv[1], O_WRONLY | O_CREAT | O_TRUNC, 0600);
    if (log_fd < 0) {
        perror(argv[1]);
        return 1;
    }

    int master, slave;
    if (openpty(&master, &slave, NULL, NULL, NULL) < 0) {
        perror("openpty");
        return 1;
    }

    struct termios attrs;
    if (tcgetattr(slave, &attrs) < 0) {
        perror("tcgetattr");
        return 1;
    }
    attrs.c_lflag &= ~(ECHO | ECHONL);
    if (tcsetattr(slave, TCSANOW, &attrs) < 0) {
        perror("tcsetattr");
        return 1;
    }

    struct winsize size = {.ws_row = 37, .ws_col = 91};
    if (ioctl(slave, TIOCSWINSZ, &size) < 0) {
        perror("TIOCSWINSZ");
        return 1;
    }

    pid_t child = fork();
    if (child < 0) {
        perror("fork");
        return 1;
    }
    if (child == 0) {
        close(master);
        close(log_fd);
        if (login_tty(slave) < 0 ||
            setenv("PS1", "", 1) < 0 || setenv("PS2", "", 1) < 0) {
            perror("shell setup");
            _exit(1);
        }
        execl("/bin/sh", "sh", "-i", (char *)NULL);
        perror("/bin/sh");
        _exit(127);
    }

    close(slave);
    int result = relay(master, log_fd);
    if (result < 0) {
        perror("relay");
        kill(child, SIGKILL);
    }
    close(master);
    close(log_fd);

    int status;
    pid_t waited;
    do {
        waited = waitpid(child, &status, 0);
    } while (waited < 0 && errno == EINTR);
    return result == 0 && waited == child && WIFEXITED(status)
        ? WEXITSTATUS(status) : 1;
}
