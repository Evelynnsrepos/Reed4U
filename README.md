# Read4U

A screen reader with a natural AI voice. Press a hotkey to hear the highlighted text, pipe
anything into `r4u` from your shell, or have a PDF read to you. Runs fully offline.
Linux first (niri, MRTHN-SHL, fish), Windows next. Plan and roadmap: see the project plan doc.

## Use

```sh
r4u "Hello there"          # read text
git log -5 | r4u           # read piped output
r4u book.pdf --pages 3-10  # read a PDF (or .txt / .md)
r4u sel                    # read the highlighted text; run again to stop (bind this to a key)
r4u clip                   # same for the clipboard
r4u stop | pause | resume | status | quit
```

The first `r4u` starts a small background daemon (`python -m read4u.daemon`) that keeps the voice
loaded, so later calls return at once. It listens on 127.0.0.1 only and checks a random token kept
in `~/.local/state/read4u/daemon.json` (readable by you only).

### For other apps (Tympanicz)

`r4u synth --info` prints the sample rate; `r4u synth --raw` reads sentences on stdin, one per
line, and writes 16-bit mono PCM to stdout. Same contract as `piper --output-raw`.
With `--raw --wav` a WAV header comes first, so the app learns the sample rate from the same run.

`r4u extract BOOK.pdf` prints `{title, lang, chapters: [{title, sentences}]}` as JSON. Chapters come from
the PDF outline (or parts of 10 pages without one); running heads and page numbers are left out.

## Voices

`r4u setup` opens a page in your browser that walks you through cloning a voice (record or choose a
clip, save, listen) and choosing who reads what. Cloning needs a studio engine:
`READ4U_EXTRA=voxcpm r4u setup`. The page is served on 127.0.0.1 only; clips are saved in
`~/.config/read4u/voices`. Then use the same `READ4U_EXTRA` for normal reading.

Two profiles in `~/.config/read4u/config.toml`: `live` (hotkey and shell, must start fast) and
`studio` (audiobooks, best quality). Example in `read4u/config.py`.

| Engine | Extra | Clones | Notes |
| --- | --- | --- | --- |
| `kokoro` | (default) | no | 82M, Apache 2.0, fast on CPU |
| `chatterbox` | `chatterbox` | yes, ~10 s clip | MIT; `variant = "turbo"`, `"nano"` (CPU) or `"multilingual"` |
| `voxcpm` | `voxcpm` | yes, + transcript for best match | VoxCPM2, Apache 2.0, 48 kHz, German, ~8 GB VRAM |
| `qwen` | `qwen` | yes, ~3 s + transcript | Qwen3-TTS 1.7B, Apache 2.0, German |

German text is detected and read by the `[lang.de]` voices (VoxCPM2 by default, so install that extra;
without it the English voice reads it). `r4u synth` does not detect: pass `--lang de` to both `--info`
and `--raw`, because the sample rate differs between voices. Only `--raw --wav` detects (it reads all of
stdin first); `--lang` turns that off.

AMD GPU on Linux: `READ4U_EXTRA="voxcpm rocm"` runs VoxCPM2 on ROCm (about 17 GB on disk). RX 6000 cards
are set up automatically. The CPU still feeds the GPU, so a CPU limit slows it down.

Pick by ear: `READ4U_EXTRA=voxcpm r4u bench chapter.pdf` writes one WAV per voice into
`./read4u-bench` and prints how fast each ran. Run it once per extra (they can't all be installed
together: chatterbox and qwen pin different transformers versions).

## Install on NixOS (flake)

```nix
# flake.nix
inputs.read4u.url = "github:Evelynnsrepos/Reed4U/stable";

# a Home Manager user
imports = [ inputs.read4u.homeManagerModules.default ];
```

niri binds:

```kdl
Mod+Shift+R { spawn "r4u" "sel"; }
Mod+Alt+R   { spawn "r4u" "clip"; }
```

Noctalia (v5) bar button: click reads the selection (click again to stop), right click the
clipboard, middle click stops. In `~/.config/noctalia/config.toml`:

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

The first run downloads the Python packages (torch, Kokoro) into `~/.cache/read4u` and the voice
model from Hugging Face, so it takes a few minutes once.

## Install on Windows

```powershell
winget install astral-sh.uv
uv tool install --python 3.12 git+https://github.com/Evelynnsrepos/Reed4U
r4u tray --autostart   # start at login
r4u tray               # start now
```

The tray icon gives the same keys as the Linux binds: **Win+Shift+R** reads the highlighted text (press
again to stop), **Win+Ctrl+Shift+R** reads the clipboard. Its menu has pause, stop and the voice setup.
To get the highlighted text, Read4U presses Ctrl+C for you and then puts your clipboard text back
(an image on the clipboard is replaced). For studio voices: `uv tool install --python 3.12
"read4u[voxcpm] @ git+https://github.com/Evelynnsrepos/Reed4U"`.

PowerShell: add `Import-Module <path>\shell\Read4U.psm1` to `$PROFILE` for tab completion and
`Get-Content notes.md | Out-Read4U`.

## Develop

```sh
nix develop        # or any machine with uv
uv run pytest      # READ4U_ENGINE=silent / READ4U_NO_AUDIO=1 are set by the tests
```

Branches: `feat/...` or `fix/...` → `unstable` → `stable`.
