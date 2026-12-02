#!/bin/sh
set -eu
if [ ! -x ./brlterm ]; then
    echo 'FAIL: ./brlterm is missing or cannot run' >&2
    exit 1
fi

./brlterm session.log <<'COMMANDS'
echo hello-pty; ls /
tty
python3 -c 'import os; s = os.get_terminal_size(0); print("rows={} columns={}".format(s.lines, s.columns))'
exit
COMMANDS

tr -d '\r' < session.log > session.txt
expect() {
    if ! grep -E "$1" session.txt; then
        printf 'FAIL: missing %s in the shell output\n' "$2" >&2
        cat session.txt >&2
        exit 1
    fi
}

expect '^hello-pty$' 'echo output'
expect '(^|[[:space:]])dev([[:space:]]|$)' 'dev from ls /'
expect '^/dev/[^[:space:]]+$' 'terminal path from tty'
expect '^rows=37 columns=91$' 'terminal size'
echo 'PASS: echo, ls, tty and terminal size'
