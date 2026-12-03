# Real displays: sources

Read on 2026-12-03. Nothing here was tested on hardware.

## Which displays speak this protocol

Source: BRLTTY Baum driver, `Drivers/Braille/Baum/braille.c`, last changed in commit e533a4e635 (2026-11-22),
https://github.com/brltty/brltty/blob/master/Drivers/Braille/Baum/braille.c

The protocol our driver sends is the one BRLTTY calls "Baum Escape" (line 2072). Its serial settings (lines 2075 and
2076):

```
  .serialBaud = 19200,
  .serialParity = SERIAL_PARITY_NONE,
```

Our driver opens the port with the same settings: `src/qnx/serial.c` lines 17 to 20 (8 data bits, no parity, one stop
bit, 19,200 baud).

Models in BRLTTY's Baum model name table (lines 900 to 953): Refreshabraille, Orbit, NLS eReader Zoomax, Conny (NBP
B2G), BrailleConnect, Brailliant, Conny, PocketVario, Pronto, SuperVario, SVario, Vario 40, VarioConnect, VarioUltra.

USB models that BRLTTY drives with the Baum Escape protocol through an FTDI USB serial chip (vendor 0x0403), from the
USB table that starts at line 2952:

```
    { /* Vario 40 (40 cells) */
      .vendor=0X0403, .product=0XFE70,
    { /* PocketVario (24 cells) */
      .vendor=0X0403, .product=0XFE71,
    { /* SuperVario 40 (40 cells) */
      .vendor=0X0403, .product=0XFE72,
```

Not the same protocol: the Orbit Reader 20 and 40 entries use `baumHid1Operations` (USB HID), not the serial Escape
protocol, so they would need a different transport.

## What QNX offers for a USB serial adapter

Source: the QNX SDP 8.0 target files on this PC, `target/qnx/x86_64/sbin/devc-serusb` (`strings` output):

```
devc-serusb: Using CDC ACM hw module
devc-serusb: Using ftdi hw module
%s: Setting FTDI baud rate to %d
devc-serusb: Using prolific hw module
%s: Device %d on bus %d unrecognized. Using CDC-ACM Class
```

Not verified: whether `devc-serusb` binds the Baum product ids (0xFE70 to 0xFE77) without extra options.
