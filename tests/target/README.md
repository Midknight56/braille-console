Run `t0_skeleton.sh MACHINE` on the Linux host. It starts a fresh guest, sends dots through the guest device and checks the independent reader. The remaining target tests belong to the feature packages.

## T7. Display faults

Build the driver with `scripts/build.sh` in Ubuntu after loading the QNX kit. From the project folder, run this with an unused machine name.

```bash
bash tests/target/t7_faults.sh MACHINE
```

The test opens the Rig B serial socket and reads all 40 cells of a known row. It sends an incomplete packet and an unknown command while a client waits for a key. It stops sending replies, then closes the socket. The device must still report its size and identity when the socket is closed.

The same client writes a different row after the peer reconnects. The test checks all 40 cells and the press and release for routing key 3. The pending read may receive the press or return a defined device error. After a device error, a fresh read must receive the press. The test stops its guest on exit.
