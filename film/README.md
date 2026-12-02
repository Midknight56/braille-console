# Braille film captures

Run these commands in PowerShell from the project folder.

```powershell
wsl.exe -d Ubuntu-24.04 -- bash -lc 'bash film/make.sh'
wsl.exe -d Ubuntu-24.04 -- bash -lc 'bash film/make.sh check'
```

The first command builds in a temporary Linux folder. It runs the gate on
fresh guests. It starts a fresh guest for the independent reader and another
for the browser scenes. Each shot holds a frame taken from the live terminal
and browser. The film shows the authenticated shell prompt as the sign in
completes. There is no audio track.

The second command opens all the videos and stills, checks the caption times
and reads a frame every two seconds with Tesseract. It writes its word report
to `evidence/film/word-check.txt`. The render command runs the same checks
before copying the finished bundle.

The scripts use the existing guest runner and QNX kit. The browser defaults
to the headless browser in the guest runner cache. Set `BRAILLE_BROWSER` to
use another headless browser. If the media tools are missing, the script
extracts Ubuntu packages in its temporary folder. It uses no global install.
The run here fetched 65.8 MB from the Ubuntu 24.04 package archive for
FFmpeg, Tesseract, Pyte and their dependencies.
Set `BRAILLE_FILM_TOOLS` to reuse the `usr` directory of an existing
extraction.

Join the numbered clips in order and import `evidence/film/captions.srt`.
The captions use times for the joined film. The three stills come from the
console at 5 seconds, the routing key at 18 seconds and the gate at 3 seconds.
