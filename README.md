<p align="center">
  <img src="docs/media/banner.svg" alt="READ4U: a screen reader with a natural voice, including your own" width="100%">
</p>

<p align="center">
  <a href="#04--voices"><img alt="Voices" src="https://img.shields.io/badge/VOICE-KOKORO%20%2B%20YOUR%20OWN-7FD400?style=flat-square&labelColor=050507"></a>
  <img alt="English and German" src="https://img.shields.io/badge/LANGUAGE-ENGLISH%20%2B%20GERMAN-7FD400?style=flat-square&labelColor=050507">
  <a href="#nixos"><img alt="NixOS flake and Home Manager" src="https://img.shields.io/badge/NIXOS-FLAKE%20%2B%20HM-F2F2EE?style=flat-square&labelColor=050507"></a>
  <a href="#flatpak"><img alt="Linux: Flatpak or uv" src="https://img.shields.io/badge/LINUX-FLATPAK%20%2B%20UV-F2F2EE?style=flat-square&labelColor=050507"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/LICENSE-MIT-F2F2EE?style=flat-square&labelColor=050507"></a>
  <a href="#windows"><img alt="Windows: untested" src="https://img.shields.io/badge/WINDOWS-UNTESTED-FF2A1F?style=flat-square&labelColor=050507"></a>
</p>

**READ4U** is a screen reader with a natural AI voice, including your own. Highlight text and press a
key. Point at a paragraph and click. Pipe in a log, open a PDF, turn a book into an audiobook. It runs
on your computer, and offline once the voices are downloaded.

Built for Linux first: niri, Noctalia, MRTHN-SHL, fish. It is written for Windows too, but nobody has
tried it on a real Windows PC yet.

<p align="center"><img src="docs/media/rule.svg" width="100%" alt=""></p>

## `01` // FIELD REPORT

<table>
<tr>
<td width="50%" valign="top">

**▍HOTKEY**<br>
Highlight text anywhere, press **Mod+Shift+R** (Win+Shift+R on Windows). Press again to stop.

</td>
<td width="50%" valign="top">

**▍HOVER TO READ**<br>
**Mod+Shift+T** drops a glass bubble on the screen. Point at a paragraph, click, listen. It reads from
a screenshot, so text inside images counts too.

</td>
</tr>
<tr>
<td width="50%" valign="top">

**▍YOUR VOICE**<br>
Clone a voice from a short recording, in English or German, with a guided settings window. Only clone
voices with the speaker's consent.

</td>
<td width="50%" valign="top">

**▍NATURAL VOICES**<br>
Kokoro for fast everyday reading. VoxCPM2, Chatterbox or Qwen3-TTS for audiobook quality. Compare them
by ear with `r4u bench`.

</td>
</tr>
<tr>
<td width="50%" valign="top">

**▍READS LIKE A NARRATOR**<br>
Pauses follow the punctuation, paragraphs and headings. Chapters get a lead-in, their title, a breath
and a tail.

</td>
<td width="50%" valign="top">

**▍GERMAN**<br>
Detected automatically, with German abbreviations, ordinals and numbers. It needs a studio voice,
because Kokoro here speaks English only.

</td>
</tr>
<tr>
<td width="50%" valign="top">

**▍AUDIOBOOKS**<br>
[Tympanicz](https://github.com/Evelynnsrepos/tympanicz-manager) uses Read4U to turn EPUBs and PDFs from
Audiobookshelf into chaptered audiobooks.

</td>
<td width="50%" valign="top">

**▍SWITCH ON THE FLY**<br>
Change the voice with `r4u use`. Move it off the graphics card with `r4u device cpu` before a game.

</td>
</tr>
</table>

<p align="center"><img src="docs/media/rule.svg" width="100%" alt=""></p>

## `02` // DEPLOY

| System | Route | Voices |
| --- | --- | --- |
| [NixOS](#nixos) | flake + Home Manager | all |
| [Flatpak](#flatpak) | build it yourself | Kokoro on the CPU; VoxCPM2 in the AMD build |
| [Windows](#windows) | uv | all, untested |
| [Any other Linux](#any-other-linux) | uv | all |

### NixOS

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
Mod+Shift+T { spawn "r4u" "look"; }
```

Hover to read also needs Quickshell on niri's own PATH: add `pkgs.quickshell` to your packages.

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
**Win+Ctrl+Shift+R** reads the clipboard. Its menu has pause and stop, switches the hotkey voice and
where voices run, and opens the settings window. To get the highlighted text, Read4U
presses Ctrl+C for you and then puts your clipboard text back (an image on
the clipboard is replaced). Studio voices: `uv tool install --python 3.12
"read4u[voxcpm] @ git+https://github.com/Evelynnsrepos/Reed4U"`.

### Any other Linux

```sh
uv tool install --python 3.12 git+https://github.com/Evelynnsrepos/Reed4U
```

Needs `wl-clipboard` (Wayland) or `xclip` (X11) and PortAudio. Bind `r4u sel` to a key in your
desktop.

<p align="center"><img src="docs/media/rule.svg" width="100%" alt=""></p>

## `03` // OPERATE

| Command | What it does |
| --- | --- |
| `r4u "Hello there"` | Read text |
| `git log -5 \| r4u` | Read piped output |
| `r4u book.pdf --pages 3-10` | Read a PDF (or `.txt`, `.md`) |
| `r4u sel` | Read the highlighted text; again: stop. Bind this one to a key |
| `r4u clip` | The same for the clipboard |
| `r4u look` | Hover to read; again: close |
| `r4u stop`, `pause`, `resume`, `status`, `quit` | Control playback and the daemon |
| `r4u use [NAME]` | List the voices, or switch the hotkey voice now |
| `r4u use NAME --studio` | Switch the audiobook voice (`--lang de` for German) |
| `r4u device [auto\|gpu\|cpu]` | Where voices run |
| `r4u theme [NAME]` | List the themes, or switch the look |
| `r4u setup` | The settings window: clone a voice, choose who reads what |
| `r4u bench chapter.pdf` | Every voice reads the same passage; WAVs in `./read4u-bench` |
| `r4u info` | What is set up, as JSON |
| `r4u --app NAME ...` | Any command, with that app's own settings and voices |

The first `r4u` starts a small background daemon that keeps the voice loaded, so later calls
return at once. It listens on 127.0.0.1 only and checks a random token kept in
`~/.local/state/read4u/daemon.json` (readable by you only).

### Hover to read

Point at any text and the bubble flows around that paragraph. **Click** reads it, **Shift+click** reads
everything from there on, **Esc** or a right click closes it.

It reads the text from a screenshot (`grim` and `tesseract`), so it works in every app, PDFs and images
included. A screen full of text takes a few seconds to recognise. Games and videos work less reliably:
expect the dialogue line and some stray scraps.

It needs Quickshell (`qs`) and a Wayland compositor with layer-shell (niri, Hyprland, Sway, KDE). It is
built for niri, the only one where it knows which monitor you're on. The NixOS flake brings grim and
tesseract.

### Themes

One theme for the settings window and the hover-to-read glass. Pick it under **Look** in the settings
window, or with `r4u theme NAME`:

| Theme | Look |
| --- | --- |
| `material` | Material You, light or dark with your system (the default) |
| `marathon` | Flat black, one loud color, square corners |
| `follow-mrthn` | MRTHN-SHL's live colors. Needs `"appTheme": true` in its config |
| `follow-noctalia` | Noctalia's live colors. Needs its GTK 4 template switched on |
| `custom` | Your own, from `~/.config/read4u/theme.toml` |

An open settings window picks up a shell's new colors within 5 seconds, the glass the next time it opens.
If there is nothing to follow, you get `marathon` or `material`.

```toml
# ~/.config/read4u/theme.toml: every key is optional, missing ones come from material
radius = 6            # corners, 0 to 40
font = "Inter"
upper = false         # headings and buttons in capitals

[dark]                # colors as #rrggbb
bg = "#101014"        # window
card = "#18181F"      # panels and the glass
text = "#F2F2EE"
dim = "#A3A39C"       # secondary text
line = "#3A3A44"      # borders
accent = "#FF8800"
on = "#101014"        # text on the accent color
bad = "#FF5A4F"       # errors

# [light] takes the same keys. Without it, the theme is always dark.
```

<p align="center"><img src="docs/media/rule.svg" width="100%" alt=""></p>

## `04` // VOICES

| Engine | Extra | Clones | Notes |
| --- | --- | --- | --- |
| `kokoro` | (default) | no | 82M, Apache 2.0, fast on CPU, English |
| `voxcpm` | `voxcpm` | yes, + transcript for best match | VoxCPM2, Apache 2.0, 48 kHz, German, ~8 GB VRAM |
| `chatterbox` | `chatterbox` | yes, ~10 s clip | MIT; `variant = "turbo"`, `"nano"` (CPU) or `"multilingual"` |
| `qwen` | `qwen` | yes, ~3 s + transcript | Qwen3-TTS 1.7B, Apache 2.0, German |

German text is read by the `[lang.de]` voices (VoxCPM2 by default; without it the English voice
reads it). chatterbox and qwen can't be installed together (they pin different transformers).

### Clone and choose

`r4u setup` opens the settings window (its own window with Chromium, Chrome, Brave, Vivaldi or Edge,
otherwise a browser tab). Name a voice, read a short text aloud or choose a clip, save, listen. There
you also pick which voice reads on the hotkey (`live`) and which reads audiobooks (`studio`), per
language. It is served on 127.0.0.1 only, and clips stay in `~/.config/read4u/voices`.

Cloning needs a studio engine: `READ4U_EXTRA=voxcpm r4u setup`. Then use the same `READ4U_EXTRA` for
normal reading.

### Switch in the moment

Use `r4u use` and `r4u device`, or the Windows tray menu. `cpu` keeps the graphics card free for games,
`gpu` forces it, and `auto` (the default) uses it when there is one.

Settings are in `~/.config/read4u/config.toml` (`%APPDATA%\read4u` on Windows); there is an example in
`read4u/config.py`.

### GPU numbers

| VoxCPM2 on | Time per minute of audio | Good for |
| --- | --- | --- |
| CPU | about 7 min | audiobooks overnight |
| RX 6750 XT, Read4U limited to half a CPU core | 3.7 min | audiobooks |

That CPU limit was the bottleneck: the CPU feeds the GPU, so give it more for more speed. Neither is
fast enough for the hotkey; that is Kokoro's job.

**AMD, Linux:** `READ4U_EXTRA="voxcpm rocm"` runs VoxCPM2 through ROCm (about 17 GB on disk). RX 6000
cards are set up automatically. It can't be combined with `chatterbox`. It used 5.6 GB of VRAM; close
games first, or the desktop can run out of it.

<p align="center"><img src="docs/media/rule.svg" width="100%" alt=""></p>

## `05` // LINKS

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

- **MRTHN-SHL:** the `read4u` bar chip (click: selection, right click: clipboard) and
  `mrthn-shl ipc read4u sel|clip|stop|pause|resume`. Waiting in MRTHN-SHL PR 11.
- **Tympanicz:** choose Read4U as the audiobook voice.

### For other apps

An app can share your Read4U setup or keep one of its own: with `READ4U_APP=NAME` (or `r4u --app NAME`)
it gets its own settings, voices and daemon in `~/.config/read4u/apps/NAME`, and yours stays untouched.
The full contract is in [docs/INTEGRATION.md](docs/INTEGRATION.md).

- `r4u synth --raw [--studio] [--lang de] [--title "Chapter 3"]`: text on stdin, 16-bit mono PCM on
  stdout (like `piper --output-raw`). It speaks once stdin is closed. Blank lines mark paragraphs;
  `--title` reads it as a chapter. With `--wav` a WAV header comes first, and the language is detected
  when `--lang` is missing.
- `r4u synth --info` prints the sample rate. Pass it the same `--studio` and `--lang` as `--raw`: the
  rate differs between voices.
- `r4u extract BOOK.pdf`: `{title, lang, chapters: [{title, sentences}]}` as JSON. Chapters come
  from the PDF outline (or parts of 10 pages); running heads and page numbers are left out; `""`
  entries mark paragraph ends.

<p align="center"><img src="docs/media/rule.svg" width="100%" alt=""></p>

## `06` // BUILD FROM SOURCE

```sh
nix develop        # or any machine with uv
uv run pytest      # uses a silent test voice, no audio device needed
```

Branches: `feat/...` or `fix/...` → `unstable` → `stable`.

## Credits

Read4U's own code is MIT licensed. The voice models have their own licenses (see the table), and PDF
reading uses PyMuPDF, which is AGPL 3.0 or commercial.

<sub>Visual inspiration: Bungie's *Marathon*. Unofficial fan project, not affiliated with or endorsed by Bungie. The banner uses no Bungie or Marathon logos, fonts or assets; it is original.</sub>
