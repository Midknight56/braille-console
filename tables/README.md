# Text tables

The converter is in `src/core/tables.c`. Each cell is one byte. The low bit is dot 1. The high bit is dot 8.

The computer table uses the North American Braille Computer Code for printable ASCII. Its Latin 1 extension covers U+00A0 through U+00FF. [Reference table](https://brltty.app/doc/Manual-BRLTTY/English/BRLTTY-14.html)

The English table uses uncontracted Unified English Braille for printable ASCII. It marks capitals and runs of digits. Commas and periods can continue a number. A lowercase letter from a through j gets a grade 1 sign after a number. Uppercase runs can open capitals mode. A lowercase letter immediately after such a run closes it. [English braille rulebook](https://iceb.org/publications/ueb/)

Both tables use the question mark cell for characters outside their range. The converter rejects invalid UTF8. It can measure the result before writing. A short buffer stays unchanged.

The 200 test rows cover every printable ASCII character, common messages, number and capital signs, Latin 1 and replacement cells. Expected computer cells come from the published table. Expected English cells were checked against the grade 1 reference table and adjusted for the rules for text that is entirely in grade 1.
