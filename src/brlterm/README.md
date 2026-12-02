# Console reader

Run `brlterm` with the braille device in its default computer braille mode. The reader opens a shell in a pseudo terminal with 24 rows and 80 columns. It mirrors the shell output to the console and follows the cursor on the braille display. Type `exit` to close the shell.

Use Line Up and Line Down to review the visible rows. Use Pan Left and Pan Right to move across a wide row. Returning to the cursor row or typing on the keyboard resumes cursor tracking.

Press a routing key on the cursor row to move left or right to that cell. The reader sends arrow keys to the shell or editor. A routing key on another row leaves the cursor alone.

Full screen programs need the `xterm` terminal description. Copy `usr/share/terminfo/x/xterm` from the kit into `x/xterm` under a directory on the guest. Set `TERMINFO` to that directory before running the reader. T5 does this on the quick start image.
