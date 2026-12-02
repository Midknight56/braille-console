# Rig B. Browser display

This rig uses stock QEMU and Python 3. The bridge connects to the second serial port and serves the display on the same computer.

1. Start the guest from the project folder in Ubuntu.

   ```bash
   scripts/run-qemu.sh ~/qsti/qemu/output
   ```

2. Start the bridge in another terminal.

   ```bash
   python3 host/brl-view/bridge.py
   ```

3. Open `http://127.0.0.1:8765/` in a browser. Wait for **Serial port connected**. Follow the guest driver steps in [Build and run](../../BUILD.md). A guest write updates the 40 cells.
4. Click or use Tab and Enter to select a cell or a display key. Selecting a cell sends its routing key. Each action sends a press followed by a release.
5. Press Ctrl+C in the bridge terminal to stop it. Exit the guest with Ctrl+A then X.

The bridge uses port 5556 for the serial connection and port 8765 for the page. Change them with `--serial-port` and `--http-port`. Use the address printed after `OPEN`.

See [Display tests](../tests/README.md) to check the page and keys without a browser window.
