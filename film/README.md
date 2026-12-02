# Braille film captures

Run these commands in PowerShell from the project folder.

```powershell
wsl.exe -d Ubuntu-24.04 -- bash -lc 'bash film/make.sh'
wsl.exe -d Ubuntu-24.04 -- bash -lc 'bash film/make.sh check'
```

The first command builds in a temporary Linux folder. It boots two clean
guests. A hidden browser records the display while the guest runs. Asciinema
records the terminal output and its timing. The renderer uses the original
text and aligns it with the browser frames on the host clock. The browser
guest is named `qnx` before recording. The film shows its full `uname -a` reply.

Clips 1 through 5 are live. Clip 3 records the independent reader on a second
guest as the browser shows the same row from the first guest. Clip 5 stops and
restarts the bridge while the browser stays open. Clip 6 is a card from the
verified [gate table](../evidence/gate/gate-2026-12-02.md).

The clips are silent. Join them in number order. The captions appear in the
picture and are also available in `evidence/film/captions.srt`.
The stills show the console at 5 seconds, the routing key at 18 seconds and
the gate at 3 seconds.

Each live clip has a source file in `evidence/film/`. It points to the terminal
recording and the browser frames in `evidence/film/raw/`. The browser frame
list stores the time of every capture and reuses identical images.

The second command runs four tests, reads back the videos and stills, checks
the caption times, and scans the terminal recordings and video for blocked
words. It reads a video frame every two seconds with Tesseract and saves the
report to `evidence/film/word-check.txt`.

The scripts use the existing guest runner and QNX kit. The browser runs
without a window. It defaults to the browser in the guest runner cache.
Set `BRAILLE_BROWSER` to use a different browser. The media tools come from
the command search path. If Python needs the image or terminal libraries,
the build command downloads the Ubuntu packages into its temporary folder.
