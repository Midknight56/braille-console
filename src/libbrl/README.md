# Application library

Include `libbrl.h` and link `libbrl.a`. Call `brl_show_text(text, length)` with the number of UTF8 bytes to display.

The call waits for focus, writes one text row and releases focus. It returns zero on success or an error number. A failed write still releases focus. The device chooses the text table.
