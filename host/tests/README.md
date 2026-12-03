# Display tests

Run from the worktree in Ubuntu with the QNX kit, the named guest runner, BRLTTY, stock QEMU and QEMU with BrlAPI support. Set `BRAILLE_QEMU` if the BrlAPI build is outside `~/qemu-local/bin`. Set `BRAILLE_BROWSER` to a Linux Chromium or Chrome executable if it is outside your path.

```bash
BRAILLE_BROWSER=~/.cache/qnx-browser/chrome-headless-shell-linux64/chrome-headless-shell bash host/tests/run.sh braille-console-g4
```

Replace `braille-console-g4` with a reserved test machine prefix when wiring the gate. The test uses the prefix with suffixes 1 and 2 and stops each guest after its check. The test runs without a browser window. The [Chrome for Testing downloads](https://googlechromelabs.github.io/chrome-for-testing/) include a Linux headless shell.

The guest fixture writes a 40 cell row to its second serial port. The row contains one escape byte as dot data. The test checks every cell in the independent BRLTTY row and every drawn dot in the browser. It sends pan right and a routing key in each rig and checks the bytes that return to the guest. The browser routes to cell 27 to exercise escape doubling on a key report.

[Failing output before the launchers existed](evidence/6-E/rigs-before.txt) and [passing output](evidence/6-E/rigs-after.txt).
