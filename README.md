# QNX Braille

Version 0.1.0. An application writes dot bytes to `/dev/brl0`. The driver sends a row of 40 cells to a serial braille display. The foundation test reads the row from BRLTTY's virtual display.

[Build and run](BUILD.md) · [Device design](DESIGN.md) · [Foundation tests](tests/target/t0_skeleton.sh) · [Work packages](docs/wp/)

The console reader, text tables and key event service are planned. Physical hardware has not been tested.

Apache License 2.0. See [LICENSE](LICENSE).
