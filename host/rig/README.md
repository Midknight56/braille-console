# Rig A. Independent display

This rig uses QEMU with BrlAPI support and BRLTTY with the virtual display driver. The reader prints the 40 cells that BRLTTY receives.

Run these commands from the project folder in Ubuntu.

1. Start the display and wait for `READY`.

   ```bash
   python3 host/rig/virtual_display.py
   ```

2. In a second terminal, start the guest. The console keeps the first serial port. The display takes the second port.

   ```bash
   BRLAPI_HOST=127.0.0.1:32 scripts/run-qemu.sh --rig-a ~/qsti/qemu/output
   ```

3. Follow the guest driver steps in [Build and run](../../BUILD.md). A guest write produces a `Braille` row. The fields list the raised dots. A blank field represents a blank cell. The `Visual` row shows BRLTTY's text for the dots.
4. Type one command per line into the display terminal. Use `FwinLt`, `FwinRt`, `LnUp` or `LnDn` to move. Use `Route 3` to send the same routing command as the test.
5. Exit the guest with Ctrl+A then X. Press Ctrl+C in the display terminal to stop the reader and its BRLTTY process.

The default ports are 31754 for the reader and 4133 for BrlAPI. Both listen on `127.0.0.1`. If you change the reader's `--api-display` setting, use the same number in `BRLAPI_HOST`.

See [Display tests](../tests/README.md) to check both rigs with no windows.
