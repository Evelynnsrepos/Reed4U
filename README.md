# Read4U

A screen reader with a natural AI voice, including your own. Press a key to hear the highlighted
text, pipe anything into `r4u` from your shell, have a PDF read to you, or turn a book into an
audiobook. English and German. Runs on your computer, offline once the voices are downloaded.
Linux first (niri, Noctalia, MRTHN-SHL, fish), Windows too (not yet tested on a real Windows PC).

- **Hotkey reading:** highlight text anywhere, press Mod+Shift+R (Win+Shift+R on Windows). Press
  again to stop.
- **Natural voices:** Kokoro for fast everyday reading; VoxCPM2, Chatterbox or Qwen3-TTS for
  audiobook quality. Compare them by ear with `r4u bench`.
- **Your voice:** clone a voice from a short recording with a guided page (`r4u setup`), in English
  or German. Only clone voices with the speaker's consent.
- **German:** detected automatically, with German abbreviations, ordinals and numbers. Needs a studio
  voice; Kokoro speaks English only.
- **Reads like a narrator:** pauses follow the punctuation, paragraphs and headings; chapters get a
  lead-in, their title, a breath and a tail.
- **Audiobooks:** [Tympanicz](https://github.com/Evelynnsrepos/tympanicz-manager) uses Read4U to
  turn EPUBs and PDFs from Audiobookshelf into chaptered audiobooks.

## Install

### NixOS (flake)

```nix
# flake.nix
inputs.read4u.url = "github:Evelynnsrepos/Reed4U/stable";

# a Home Manager user: puts r4u on PATH, with fish completions
imports = [ inputs.read4u.homeManagerModules.default ];
```

niri binds:

```kdl
Mod+Shift+R { spawn "r4u" "sel"; }
Mod+Alt+R   { spawn "r4u" "clip"; }
```

The first run downloads the Python packages (torch, Kokoro) into `~/.cache/read4u` and the voice
model from Hugging Face, several GB in all, so run `r4u "Hello"` once in a terminal before using
the keys. Studio voices are extras: `READ4U_EXTRA=voxcpm r4u ...` (set it in your session to keep it).

### Flatpak

```sh
uv run --no-project --with packaging python flatpak/flatpak_sources.py
flatpak-builder --user --install --force-clean build-dir flatpak/io.github.evelynnsrepos.Read4U.yml
flatpak run io.github.evelynnsrepos.Read4U sel
```

On NixOS, get the tools with `nix shell nixpkgs#flatpak-builder nixpkgs#appstream`, put
`SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt` in front of the first command, and if the build stops
at `rofiles-fuse`, add `--disable-rofiles-fuse`.

The Flatpak has only the default voice (Kokoro, English) and runs on the CPU; cloning and German need
a native install. It works on Wayland, not X11. Its settings live in
`~/.var/app/io.github.evelynnsrepos.Read4U`, apart from a native install. The manifest builds offline,
as Flathub requires; it is not on Flathub yet.

For an AMD graphics card there is a second build, branch `rocm`, with the studio voice (VoxCPM2) on
the GPU. It is about 6 GB bigger, so it is build-it-yourself only:

```sh
uv run --no-project --with packaging python flatpak/flatpak_sources.py --rocm
flatpak-builder --user --install --force-clean build-dir flatpak/io.github.evelynnsrepos.Read4U.rocm.yml
flatpak run io.github.evelynnsrepos.Read4U//rocm sel
```

### Windows

```powershell
winget install astral-sh.uv
uv tool install --python 3.12 git+https://github.com/Evelynnsrepos/Reed4U
r4u tray --autostart   # start at login
r4u tray               # start now
```

The tray icon brings the hotkeys: **Win+Shift+R** reads the highlighted text (press again to stop),
**Win+Ctrl+Shift+R** reads the clipboard. Its menu has pause, stop and the voice setup. To get the
highlighted text, Read4U presses Ctrl+C for you and then puts your clipboard text back (an image on
the clipboard is replaced). Studio voices: `uv tool install --python 3.12
"read4u[voxcpm] @ git+https://github.com/Evelynnsrepos/Reed4U"`.

### Any other Linux

```sh
uv tool install --python 3.12 git+https://github.com/Evelynnsrepos/Reed4U
```

Needs `wl-clipboard` (Wayland) or `xclip` (X11) and PortAudio. Bind `r4u sel` to a key in your
desktop.

## Use

```sh
r4u "Hello there"          # read text
git log -5 | r4u           # read piped output
r4u book.pdf --pages 3-10  # read a PDF (or .txt / .md)
r4u sel                    # read the highlighted text; run again to stop (bind this to a key)
r4u clip                   # same for the clipboard
r4u stop | pause | resume | status | quit
r4u look                   # hover to read: point at text anywhere, click to hear it
r4u use                    # list voices; `r4u use NAME` switches the hotkey voice now
r4u use NAME --studio      # the audiobook voice (add --lang de for German)
r4u device cpu             # voices on the processor (gpu, or auto): keeps the graphics card free
r4u setup                  # the settings window: clone a voice, choose who reads what
r4u bench chapter.pdf      # every voice reads the same passage; WAVs in ./read4u-bench to compare
```

The first `r4u` starts a small background daemon that keeps the voice loaded, so later calls
return at once. It listens on 127.0.0.1 only and checks a random token kept in
`~/.local/state/read4u/daemon.json` (readable by you only).

## Hover to read

`r4u look` puts a small glass bubble in the corner of the screen. Point at any text and it flows
around that paragraph; click to hear it, Shift+click to hear everything from there on, Esc or a
right click to close. It reads the text from a screenshot (`grim` + `tesseract`), so it works in
every app, PDFs, images and games included. It needs Quickshell (`qs`) and a Wayland compositor
with layer-shell (niri, Hyprland, Sway, KDE); the NixOS flake brings grim and tesseract. Bind it:

```kdl
Mod+Shift+T { spawn "r4u" "look"; }
```

## Voices

`r4u setup` walks you through cloning a voice: name it, read a short text aloud (English or German)
or choose a clip, save, listen. It also sets which voice reads on the hotkey (`live`) and which reads
audiobooks (`studio`), per language. Cloning needs a studio engine: `READ4U_EXTRA=voxcpm r4u setup`.
Then use the same `READ4U_EXTRA` for normal reading. The page is served on 127.0.0.1 only; clips stay
in `~/.config/read4u/voices`.

Switch in the moment without opening the page: `r4u use`, `r4u device`, scrolling over the
MRTHN-SHL chip, or the Windows tray menu (Hotkey voice, Voices run on). `device = "cpu"` keeps the
graphics card free for games; `"gpu"` forces it; `"auto"` (default) uses it when there is one.

Settings are in `~/.config/read4u/config.toml` (`%APPDATA%\read4u` on Windows); there is an example in
`read4u/config.py`.

| Engine | Extra | Clones | Notes |
| --- | --- | --- | --- |
| `kokoro` | (default) | no | 82M, Apache 2.0, fast on CPU, English |
| `voxcpm` | `voxcpm` | yes, + transcript for best match | VoxCPM2, Apache 2.0, 48 kHz, German, ~8 GB VRAM |
| `chatterbox` | `chatterbox` | yes, ~10 s clip | MIT; `variant = "turbo"`, `"nano"` (CPU) or `"multilingual"` |
| `qwen` | `qwen` | yes, ~3 s + transcript | Qwen3-TTS 1.7B, Apache 2.0, German |

German text is read by the `[lang.de]` voices (VoxCPM2 by default; without it the English voice
reads it). chatterbox and qwen can't be installed together (they pin different transformers).

On a CPU the studio voices are slow (VoxCPM2 takes about 7 minutes per minute of audio): fine for
audiobooks overnight, too slow for the hotkey. A GPU makes them faster.

### GPU (AMD, Linux)

`READ4U_EXTRA="voxcpm rocm"` runs VoxCPM2 on an AMD card through ROCm (about 17 GB on disk). RX 6000
cards are set up automatically. It can't be combined with `chatterbox`.

On an RX 6750 XT, once warm, VoxCPM2 needed 3.7 minutes per minute of audio in English and German, with
Read4U limited to half a CPU core. That limit was the bottleneck: the CPU feeds the GPU, so give it more
for more speed. It used 5.6 GB of VRAM; close games first, or the desktop can run out of it.

## Shells and desktops

- **fish:** completions come with the Home Manager module (`shell/r4u.fish`).
- **PowerShell:** add `Import-Module C:\path\to\Reed4U\shell\Read4U.psm1` to `$PROFILE` for tab
  completion and `Get-Content notes.md | Out-Read4U`.
- **Noctalia (v5):** a bar button; click reads the selection, right click the clipboard, middle
  click stops. In `~/.config/noctalia/config.toml`:

  ```toml
  [plugins]
  enabled = ["evilynn/read4u"]   # keep your other plugins in this list

  [[plugins.source]]
  name     = "read4u"
  kind     = "path"
  location = "~/My-repos/Reed4U/noctalia"

  [widget.read4u]
  type = "evilynn/read4u:button"

  [bar.main]
  end = [..., "read4u", ...]      # put it where you like
  ```

- **MRTHN-SHL:** the `read4u` bar chip (click: selection, right click: clipboard, scroll: switch
  voice) and `mrthn-shl ipc read4u sel|clip|look|stop|pause|resume`.

## For other apps

The full contract, including per-app settings (`READ4U_APP`) and `r4u info`, is in
[docs/INTEGRATION.md](docs/INTEGRATION.md).

- `r4u synth --raw [--studio] [--lang de] [--title "Chapter 3"]`: text on stdin, 16-bit mono PCM on
  stdout (like `piper --output-raw`). It speaks once stdin is closed. Blank lines mark paragraphs;
  `--title` reads it as a chapter. With `--wav` a WAV header comes first, and the language is detected
  when `--lang` is missing.
- `r4u synth --info` prints the sample rate. Pass it the same `--studio` and `--lang` as `--raw`: the
  rate differs between voices.
- `r4u extract BOOK.pdf`: `{title, lang, chapters: [{title, sentences}]}` as JSON. Chapters come
  from the PDF outline (or parts of 10 pages); running heads and page numbers are left out; `""`
  entries mark paragraph ends.

## Develop

```sh
nix develop        # or any machine with uv
uv run pytest      # uses a silent test voice, no audio device needed
```

Branches: `feat/...` or `fix/...` → `unstable` → `stable`.

Read4U's own code is MIT licensed. The voice models have their own licenses (see the table), and PDF
reading uses PyMuPDF, which is AGPL 3.0 or commercial.
