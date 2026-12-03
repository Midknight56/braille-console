# T11 and T14 deadline runs

These runs measure our driver's path on QEMU. The requirement commit was
`009c01d99991542a758c90f4418781f7e4268e8c`. Each run log starts with the
run time and guest count before boot. The test prints its requirement before
measuring. The table counts active guests during each measurement window.

T11 lists raised priority results. Its run log also keeps default priority
results and the pulse checks. T14 times are estimates from the writer to all
40 cells. Its run log keeps the clock bounds. The 99th percentile is taken
at rank 99% rounded up after sorting all recorded times.

| Test | Run | Start UTC | Guests at start | Guests at end | Replies | Median ms | 99th percentile ms | Worst ms | Requirement | Result |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| T11 | 1 | 2026-12-03T10:28:50Z | 14 | 11 | 1000/1000 | 43.995 | 51.964 | 68.795 | Raised priority 99th percentile under 100 ms, every press answered | PASS |
| T11 | 2 | 2026-12-03T10:34:11Z | 11 | 12 | 1000/1000 | 47.290 | 67.943 | 76.023 | Raised priority 99th percentile under 100 ms, every press answered | PASS |
| T11 | 3 | 2026-12-03T10:40:01Z | 12 | 11 | 1000/1000 | 43.986 | 48.080 | 55.939 | Raised priority 99th percentile under 100 ms, every press answered | PASS |
| T11 | Range |  | 11 to 14 | 11 to 12 | 1000/1000 to 1000/1000 | 43.986 to 47.290 | 48.080 to 67.943 | 55.939 to 76.023 |  | 3 PASS |
| T14 | 1 | 2026-12-03T10:45:13Z | 14 | 12 | 200/200 | 6.215 | 12.686 | 303.491 | 99th percentile alarm to all 40 cells under 100 ms, and every alarm shown | PASS |
| T14 | 2 | 2026-12-03T10:46:57Z | 11 | 12 | 200/200 | 6.063 | 11.264 | 23.423 | 99th percentile alarm to all 40 cells under 100 ms, and every alarm shown | PASS |
| T14 | 3 | 2026-12-03T10:48:37Z | 10 | 10 | 200/200 | 5.878 | 11.370 | 50.426 | 99th percentile alarm to all 40 cells under 100 ms, and every alarm shown | PASS |
| T14 | Range |  | 10 to 14 | 10 to 12 | 200/200 to 200/200 | 5.878 to 6.215 | 11.264 to 12.686 | 23.423 to 303.491 |  | 3 PASS |
