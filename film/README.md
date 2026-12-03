# Braille film captures

Run these commands in PowerShell from the project folder.

```powershell
wsl.exe -d Ubuntu-24.04 -- bash -lc 'bash film/make.sh'
wsl.exe -d Ubuntu-24.04 -- bash -lc 'bash film/make.sh check'
```

The first command builds in a temporary Linux folder. It boots three clean
guests. A hidden browser records the display while the guest runs. Asciinema
records the terminal output and its timing. The renderer uses the original
text and aligns it with the browser frames on the host clock. The browser
guest is named `qnx` before recording. The film shows its full `uname -a` reply.

Clip 1 opens on the live terminal and display. Clip 3 records the independent
reader on a second guest as the browser shows the same row from the first
guest. Clip 5 stops and restarts the bridge while the browser stays open.
Clip 6 loads the display policy on a fresh guest. An owner app writes
`service ready`. A second app runs with the default type and gets `EPERM`
when it tries to write. The row stays visible through the refusal.

The clips are silent. Join them in number order. The captions appear in the
picture and are also available in `evidence/film/captions.srt`.
The stills show the console at 5 seconds, the routing key at 18 seconds and
the refused write at 8 seconds.

Each live clip has a source file in `evidence/film/`. It points to the terminal
recording and the browser frames in `evidence/film/raw/`. The browser frame
list stores the time of every capture and reuses identical images.

The second command runs eight tests and checks the live sources for all six
clips. It checks that the console prompt opens within the first second and
that the refusal is visible for at least three seconds with the same browser
row. It reads back the videos and stills and checks the caption times.
Tesseract reads a video frame every two seconds to scan for blocked words.
The report is in `evidence/film/word-check.txt`.

The scripts use the existing guest runner and QNX kit. The browser runs
without a window. It defaults to the browser in the guest runner cache.
Set `BRAILLE_BROWSER` to use a different browser. The media tools come from
the command search path. If Python needs the image or terminal libraries,
the build command downloads the Ubuntu packages into its temporary folder.
