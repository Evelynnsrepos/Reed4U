<p align="center">
  <img src="docs/media/banner.svg" alt="Read4U: High-quality, on-device screen reader with all the features you could need. No subscription." width="100%">
</p>

<p align="center">
  <b>High-quality, on-device screen reader with all the features you could need. No subscription.</b>
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-7C3AED?style=flat"></a>
  <a href="#install"><img alt="Linux and Windows (Windows untested)" src="https://img.shields.io/badge/Linux%20%7C%20Windows%20(untested)-4330A6?style=flat"></a>
  <img alt="Python 3.11 and 3.12" src="https://img.shields.io/badge/Python-3.11%20%7C%203.12-0D9488?style=flat">
</p>

<p align="center">
  <a href="#install">Install</a> · <a href="#quick-start">Quick start</a> · <a href="#voices-and-cloning">Voices</a> · <a href="#themes">Themes</a> · <a href="#integrations">Integrations</a>
</p>

Read4U reads to you in a natural AI voice, including your own. Highlight text and press a key. Point at a
paragraph and click. Pipe in a log, open a PDF, an ebook or a web page, or save it as an MP3. Once the voices are
downloaded, Read4U works offline.

It is built for Linux first: niri, Noctalia, MRTHN-SHL and fish. It is written for Windows too, but nobody
has tried it on a real Windows PC yet.

## Features

<table>
<tr>
<td width="50%" valign="top">

⌨️ **One key**<br>Highlight text anywhere and press **Mod+Shift+R** (Win+Shift+R on Windows). Press it again to stop.

</td>
<td width="50%" valign="top">

🔍 **Hover to read**<br>**Mod+Shift+T**, point at a paragraph, click, and follow the highlighted words. Text inside images counts too.

</td>
</tr>
<tr>
<td width="50%" valign="top">

🎙️ **Your own voice**<br>Clone a voice from a short recording, in English or German, with a guided settings window.

</td>
<td width="50%" valign="top">

🔊 **Natural voices**<br>Kokoro for fast everyday reading; VoxCPM2, Chatterbox or Qwen3-TTS for audiobook quality.

</td>
</tr>
<tr>
<td width="50%" valign="top">

📖 **Reads like a narrator**<br>Pauses follow punctuation, paragraphs and headings. Chapters get a lead-in, their title, a breath and a tail.

</td>
<td width="50%" valign="top">

🌍 **Nine languages**<br>English, German, Spanish, French, Italian, Portuguese, Hindi, Japanese and Chinese, noticed automatically. German needs a studio voice.

</td>
</tr>
<tr>
<td width="50%" valign="top">

🎧 **Books and pages**<br>EPUB, PDF (scans too), Word and web links. Go on where you stopped, queue the next one, or save it as MP3. [Tympanicz](https://github.com/Evelynnsrepos/tympanicz-manager) uses Read4U to turn EPUBs and PDFs from Audiobookshelf into chaptered audiobooks.

</td>
<td width="50%" valign="top">

⚡ **In control**<br>Faster, slower, back a sentence, or your media keys. Change the voice with `r4u use`, free the graphics card with `r4u device cpu`.

</td>
</tr>
<tr>
<td colspan="2" valign="top">

💥 **Comics and manga**<br>Finds the speech bubbles and reads them in the right order, from the right for manga. Shouting sounds different from whispering, and KABOOM goes boom.

</td>
</tr>
</table>

## Install

| System | How | Voices |
| --- | --- | --- |
| Windows | [Download the installer](https://github.com/Evelynnsrepos/Reed4U/releases/latest/download/Read4U-Setup.exe) | All, on the CPU |
| Linux with Flatpak | [Download the app](https://github.com/Evelynnsrepos/Reed4U/releases/latest/download/Read4U.flatpak) | All, on the CPU |
| [NixOS](#nixos) | Flake and Home Manager | All |
| [Flatpak, built yourself](#flatpak) | flatpak-builder | The same; VoxCPM2 on the GPU in the AMD build |
| [Windows, by hand](#windows) | uv | All |
| [Any other Linux](#any-other-linux) | uv | All |

**Without a terminal:** download the file for your system and open it with a double click. On Linux your software store
opens it, for example GNOME Software or KDE Discover. The Windows installer isn't signed, so Windows warns once: choose
**More info**, then **Run anyway**. It downloads about 1 GB while installing. What is new: [Releases](https://github.com/Evelynnsrepos/Reed4U/releases/latest).

### NixOS

```nix
# flake.nix
inputs.read4u.url = "github:Evelynnsrepos/Reed4U/stable";

# a Home Manager user: puts r4u on PATH, with fish completions
imports = [ inputs.read4u.homeManagerModules.default ];
```

Then add the keys to niri:

```kdl
Mod+Shift+R { spawn "r4u" "sel"; }
Mod+Alt+R   { spawn "r4u" "clip"; }
Mod+Shift+T { spawn "r4u" "look"; }
Mod+Alt+T   { spawn "r4u" "box"; }
Mod+Alt+G   { spawn "r4u" "watch"; }
Mod+Alt+C   { spawn "r4u" "comic"; }
```

Hover to read also needs Quickshell on niri's own PATH: add `pkgs.quickshell` to your packages.

The first run downloads the Python packages (torch, Kokoro) into `~/.cache/read4u` and the voice model from
Hugging Face, several GB in all. A notification tells you when it is ready. Voice cloning, Japanese and Chinese are
extras: add them under **Voices** in the window (kept in `~/.config/read4u/extras`), or with `READ4U_EXTRA=voxcpm`.

### Flatpak

```sh
uv run --no-project --with packaging python flatpak/flatpak_sources.py
flatpak-builder --user --install --force-clean build-dir flatpak/io.github.evelynnsrepos.Read4U.yml
flatpak run io.github.evelynnsrepos.Read4U sel
```

The Flatpak has the two fast voices (Kokoro for English, Pocket TTS for German) and runs on the CPU. The window can
add voice cloning. It works on Wayland, not X11. It is not on Flathub yet.

<details>
<summary>Building on NixOS, the AMD build, and where settings live</summary>
<br>

**On NixOS**, get the tools with `nix shell nixpkgs#flatpak-builder nixpkgs#appstream`, put
`SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt` in front of the first command, and if the build stops at
`rofiles-fuse`, add `--disable-rofiles-fuse`.

**For an AMD graphics card** there is a second build, branch `rocm`, with the studio voice (VoxCPM2) on the
GPU. It is about 6 GB bigger, so it is build-it-yourself only:

```sh
uv run --no-project --with packaging python flatpak/flatpak_sources.py --rocm
flatpak-builder --user --install --force-clean build-dir flatpak/io.github.evelynnsrepos.Read4U.rocm.yml
flatpak run io.github.evelynnsrepos.Read4U//rocm sel
```

**Settings** live in `~/.var/app/io.github.evelynnsrepos.Read4U`, apart from a native install. The manifest
builds offline, as Flathub requires.

</details>

### Windows

```powershell
winget install astral-sh.uv
uv tool install --python 3.12 "read4u[pocket] @ git+https://github.com/Evelynnsrepos/Reed4U"
r4u tray --autostart   # start at login
r4u tray               # start now
```

The tray icon brings the hotkeys: **Win+Shift+R** reads the highlighted text (press again to stop),
**Win+Ctrl+Shift+R** reads the clipboard. Its menu has pause and stop, switches the hotkey voice and
where voices run, and opens the settings window. To get the highlighted text, Read4U
presses Ctrl+C for you and then puts your clipboard text back (an image on
the clipboard is replaced). Studio voices: `uv tool install --python 3.12
"read4u[pocket,voxcpm] @ git+https://github.com/Evelynnsrepos/Reed4U"`.

### Any other Linux

```sh
uv tool install --python 3.12 "read4u[pocket] @ git+https://github.com/Evelynnsrepos/Reed4U"
```

Needs `wl-clipboard` (Wayland) or `xclip` (X11) and PortAudio. Bind `r4u sel` to a key in your desktop.

## Quick start

**No terminal needed.** Open **Read4U** from your apps. The window has three parts:

- **Listen:** open a book or file, read marked or copied text, or paste a link. Big buttons pause, repeat and skip.
- **Voices:** clone your voice in three steps and choose who reads. **Adjust** changes how one voice sounds: a
  few settings in simple mode, all that voice has in advanced mode. If cloning needs a big download, a button gets it.
- **Settings:** speed, text size, letters for dyslexia, colors and more.

Every part has a **Read this to me** button. You can also right-click a PDF, EPUB or Word file and open it with
Read4U, or right-click the Read4U icon to read marked text.

For the terminal:

```sh
r4u "Hello there"              # read text
git log -5 | r4u               # read what a command prints
r4u book.epub                  # read a book (PDF, EPUB, Word) or a link; goes on where you stopped
r4u sel                        # read the highlighted text; again: stop
r4u setup                      # the Read4U window
```

<details>
<summary>All commands</summary>
<br>

| Command | What it does |
| --- | --- |
| `r4u "Hello there"` | Read text |
| `git log -5 \| r4u` | Read piped output |
| `r4u book.epub` | Read a PDF, EPUB, Word, HTML or text file; goes on where you stopped (`--start`: from the beginning) |
| `r4u book.pdf --pages 3-10` | Only these pages of a PDF |
| `r4u https://...` | Read the article on a web page |
| `r4u add FILE\|LINK\|TEXT\|sel\|clip` | Read it after what is being read now |
| `r4u queue [next\|clear]` | What is waiting; go on with the next one; empty it |
| `r4u save book.epub book.mp3` | Save as audio with the audiobook voice (also ogg, opus, flac, wav) |
| `r4u sel` | Read the highlighted text; again: stop. Bind this one to a key |
| `r4u clip` | The same for the clipboard |
| `r4u look` | Hover to read; again: close |
| `r4u box` | Draw a box on the screen and hear the text in it; again: close |
| `r4u watch` | Auto read for games: draw a box, new text in it is read by itself; again: off |
| `r4u comic FILE` | Read a comic or manga bubble by bubble |
| `r4u comic` | The same for the comic on the screen |
| `r4u caption [on\|off]` | Show the sentence being read now, or always (never) with the hotkey. "Getting ready…" shows either way until the voice starts |
| `r4u follow` | What is being read, as a line of JSON each time it changes |
| `r4u stop`, `pause`, `resume`, `status`, `quit` | Control playback and the daemon |
| `r4u next`, `r4u back` | Skip a sentence, or hear the last one again |
| `r4u speed [1.5\|+\|-]` | Reading speed, 0.5 to 4 |
| `r4u sleep [30\|end\|off]` | Stop after 30 minutes, or at the end of the chapter; `r4u resume` goes on there |
| `r4u pronounce WORD SPOKEN` | Say a word your way (`--remove` forgets it, no word lists them) |
| `r4u orca [on\|off]` | Offer Read4U's voices to Orca (Linux) |
| `r4u use [NAME]` | List the voices, or switch the hotkey voice now |
| `r4u use NAME --studio` | Switch the audiobook voice (`--lang de` for German) |
| `r4u device [auto\|gpu\|cpu]` | Where voices run |
| `r4u quality [auto\|best\|balanced\|fast]` | How much time voices may take |
| `r4u gpu [N]` | Percent of the graphics card that books may use: `r4u gpu 50` keeps the PC usable meanwhile |
| `r4u books [pause\|resume]` | Pause everything that makes books, also for apps like Tympanicz, and free the graphics card; go on later |
| `r4u preset [NAME ...]` | List or make book presets: `r4u preset quick --voice kokoro:af_heart --quality fast`, then `r4u save book.pdf book.mp3 --preset quick`. `best` and `fast` are always there |
| `r4u threads [N]` | Processor threads for the voices (0: automatic) |
| `r4u theme [NAME]` | List the themes, or switch the look |
| `r4u setup [FILE]` | The Read4U window: listen, clone a voice, settings. A file is read right away |
| `r4u voices` | The same window, open where you hear every voice and choose one |
| `r4u bench chapter.pdf [--quality best,fast]` | Every voice reads the same passage, timed; WAVs in `./read4u-bench` |
| `r4u info` | What is set up, as JSON |
| `r4u --app NAME ...` | Any command, with that app's own settings and voices |

</details>

The first `r4u` starts a small background daemon that keeps the voice loaded, so later calls return at once.
It listens on 127.0.0.1 only and checks a random token kept in `~/.local/state/read4u/daemon.json` (readable
by you only).

**Media keys** work while Read4U reads: play/pause, stop, and next/previous to move by a sentence. So do
headset buttons and your shell's media widget. When it is quiet, the keys belong to your music again.
Audiobooks and other apps that use `r4u synth` always get normal speed, except for a voice you
adjusted yourself.

## Books, documents and web pages

`r4u FILE` reads PDF, EPUB, Word (`.docx`), HTML and text files, and `r4u LINK` the article on a web page without
its menus and ads. Start the same file again and it goes on where you stopped. Read4U keeps only the file's path
and a sentence number for that, in `~/.local/state/read4u/places.json`.

- **Scanned PDFs** are recognised with `tesseract`, page by page. That takes a second or so per page, once: the
  text is kept in `~/.cache/read4u/ocr`.
- **Leave things out:** under **Reading** in `r4u setup` you can skip citations like [12], web addresses and
  everything in brackets.
- **Save as audio:** `r4u save notes.docx notes.mp3`, or the same in `r4u setup`. Stop whenever you like, or turn the
  computer off: every finished sentence is kept in `~/.local/state/read4u/unfinished` until the book is done. The
  window lists what is not finished; in a terminal, the same command goes on.
- Copy-protected (DRM) books can't be read. A web page is fetched from its site; nothing else leaves your
  computer.

## Comics and manga

Press **Read a comic or manga** in the Read4U window and choose a file: CBZ, CBR, CB7, PDF or a picture. The page shows in
the window, with a frame around the bubble that is being read. For a comic in your browser or another app, press
**Read the comic on the screen**, or **Mod+Alt+C** (`r4u comic`): it reads the page you see, and closes at the end. That
needs the same as [hover to read](#hover-to-read).

- **The order** goes panel by panel. Read4U finds out by itself whether it is a manga, which goes from right to left. When it
  guesses wrong, choose the side under **Comics and manga** in the settings.
- **Moods:** big letters are read louder, whispers softer, questions and shouts in another tone, narrator boxes
  calmer. **Sound effects** like BOOM, KNOCK KNOCK or SPLASH are played, twelve kinds in all. Both can be switched off there too.
- It still mixes up a letter now and then, most of all in hand lettering. Panels that
  overlap can end up in the wrong order.
- `r4u save comic.cbz` saves the words only, without moods and sounds.
- The first comic downloads 45 MB. After that nothing leaves your computer. A page takes one or two seconds, once.

The bubbles are found by [comic-text-and-bubble-detector](https://huggingface.co/ogkalu/comic-text-and-bubble-detector) and
read by [PP-OCRv6](https://huggingface.co/PaddlePaddle/PP-OCRv6_small_rec_onnx), both Apache 2.0.

## Hover to read

Run `r4u look`, or press its key, and a glass bubble appears on every monitor. Point at any text and it flows around that
paragraph. **Click** reads it, **Shift+click** reads everything from there on, and the sentence and word being
read are marked. **Space** pauses, the **arrow keys** skip, **Esc** stops and closes, and a right click closes the
glass but lets it read on.

To choose yourself, **drag** a box around the text, like a screenshot of an area, and it reads what is in the box.
`r4u box` (**Mod+Alt+T**) starts with that, without waiting for the whole screen, and closes once it has read it.

It reads the text from a screenshot (`grim` and `tesseract`), so it works in every app, PDFs and images
included. A screen full of text takes a few seconds to recognise. Games and videos work less reliably: expect
the dialogue line and some stray scraps.

### Auto read in games

Run `r4u watch` (**Mod+Alt+G**) in the game and draw a box where it shows its text, such as the dialogue. From
then on every new text in that box is read by itself while you play on: nothing lies over the game, and clicking
ahead goes straight to the new line. Each text is read once, even if it
flickers, moves or comes back; only after it was gone for two minutes is it read again. A change in the numbers alone,
such as a timer or your money, is not read. To hear something again, draw a box around it with `r4u box`. The same key
turns it off.

- A tight box works best: it is faster, and patterns next to the text are not mistaken for letters.
- On niri it rests while another window is in front on the same monitor, and ends when the game is closed. Elsewhere, turn it off yourself.

It needs Quickshell (`qs`) and a Wayland compositor with layer-shell (niri, Hyprland, Sway, KDE). It is built
for niri. The NixOS flake brings grim and tesseract.

### Following along

With the hotkey, a strip at the bottom of the screen shows the sentence being read. Click it to pause, right
click to stop. In `r4u setup`, under **Reading**, you choose its text size and font (OpenDyslexic comes with the
Nix flake), switch it off, or turn on the focus mode, which darkens everything but the line being read.

Single words are marked for English Kokoro voices. The other voices don't report their timing, so there you see
the sentence.

## With Orca and other screen readers

`r4u orca on` adds Read4U to the voices of Speech Dispatcher (0.12 or newer), which Orca, Firefox and others speak
through. Log out and in, then choose **read4u** in Orca's preferences under **Voice**, or try
`spd-say -o read4u Hello`. `r4u orca off` takes it out again.

Speed and volume come from the screen reader, words you taught Read4U to say count here too. The first words after
a login take several seconds, because the voice loads only when something uses it. Pitch settings have no effect, and
a studio voice is too slow for this: use Kokoro. If your `speechd.conf` lists modules with `AddModule`, add
`AddModule "read4u" "sd_read4u" ""` there.

## Voices and cloning

Open **Read4U** and go to **Voices**. Name a voice, read a short text aloud or choose a clip, save, listen.
Under **Choose your voice** you can play every preset voice with one click and choose the ones you like: **For reading** (right away) and **For books** (saved as audio).
There you also pick which voice reads on the hotkey (`live`) and which reads audiobooks (`studio`), per
language.

> [!IMPORTANT]
> Only clone a voice with the speaker's consent.

**The closest match** comes from long recordings: open the script there, let someone read it (up to an hour, German and
English, a phone will do), and choose the files. Read4U finds each line in them and clones from the clearest ones. With a
graphics card of 10 GB or more it also trains VoxCPM2 on all of them, which takes a while. The result is one voice for
both languages. Everything about it stays in `~/.config/read4u/voices/NAME` and goes when you delete the voice.

**For reading, as a fast copy**, next to a slow cloned voice under **Choose your voice**, makes a second voice from the same
clips with Pocket TTS. It reads along on the processor, and the slow voice stays for books. It is less close than the slow
one. The first time, the window asks for a free Hugging Face account, because the cloning part of Pocket TTS is only
handed out there.

Cloning needs a studio engine: press **Get voice cloning** there (about 5 GB, or 17 GB for an AMD graphics card on
NixOS), or start with `READ4U_EXTRA=voxcpm`. Clips stay on your computer, in `~/.config/read4u/voices`, and the settings window is served on
127.0.0.1 only. It opens as its own window with Chromium, Chrome, Brave, Vivaldi or Edge, otherwise as a
browser tab.

<details>
<summary>Compare the voice engines</summary>
<br>

| Engine | Extra | Clones | Notes |
| --- | --- | --- | --- |
| `kokoro` | (default) | no | 82M, Apache 2.0, fast on CPU, every language but German |
| `pocket` | `pocket` | yes, with a free Hugging Face login | Kyutai Pocket TTS, 100M, fast on CPU, German |
| `voxcpm` | `voxcpm` | yes, + transcript for best match | VoxCPM2, Apache 2.0, 48 kHz, German, ~8 GB VRAM |
| `chatterbox` | `chatterbox` | yes, ~10 s clip | MIT; `variant = "turbo"`, `"nano"` (CPU) or `"multilingual"` |
| `qwen` | `qwen` | yes, ~3 s + transcript | Qwen3-TTS 1.7B, Apache 2.0, German |

chatterbox can't be installed together with qwen or pocket (they pin different transformers and numpy versions). To compare them by ear,
run `r4u bench chapter.pdf`.

</details>

German text is read by the `[lang.de]` voices, because Kokoro has no German voice: Pocket TTS on the
hotkey and VoxCPM2 for audiobooks by default. On the hotkey, the English voice steps in if neither is installed.
English inside German ("Das Meeting war nice, let's go") stays with the same speaker. If one English word still sounds
German, add it under **Say it right**. The first whole English phrase takes a moment, because Pocket TTS loads its English.

**Other languages** are noticed by themselves and read by a Kokoro voice of that language: Spanish, French, Italian,
Portuguese (Brazil) and Hindi work right away. Japanese and Chinese need an extra, with a button there too. Pick other voices under **More languages** in `r4u setup`, or with
`r4u use kokoro:em_alex --lang es`. A very short text may be taken for English.

**A name or word comes out wrong?** Write it the way it sounds, under **Say it right** in `r4u setup` or with
`r4u pronounce niri neary`. It counts for reading and for audiobooks.

Switch at any time with `r4u use` and `r4u device`, or in the Windows tray menu. `cpu` keeps the graphics card
free for games, `gpu` forces it, and `auto` (the default) uses it when there is one. Settings are in
`~/.config/read4u/config.toml` (`%APPDATA%\read4u` on Windows); there is an example in `read4u/config.py`.

## Themes

One theme for the settings window and the hover-to-read glass. Pick it under **Look** in the settings
window, or with `r4u theme NAME`:

| Theme | Look |
| --- | --- |
| `system` | The colors of your desktop, from GTK or Qt (KDE, qt6ct). On Windows: Material You, light or dark with the system (the default) |
| `material` | Material You, light or dark with your system |
| `marathon` | Flat black, one loud color, square corners |
| `follow-mrthn` | MRTHN-SHL's live colors. Needs `"appTheme": true` in its config |
| `follow-noctalia` | Noctalia's live colors. Needs its GTK 4 template switched on |
| `custom` | Your own, from `~/.config/read4u/theme.toml` |

An open settings window picks up new colors of your desktop or shell within 5 seconds, the glass the next time it opens.
If there is nothing to follow, you get `marathon` or `material`.

<details>
<summary>Make your own: an example <code>theme.toml</code></summary>
<br>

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

</details>

## Integrations

- **[MRTHN-SHL](https://github.com/Evelynnsrepos/MRTHN-SHL):** the READ chip in the bar. Click reads the
  selection, right click the clipboard, and scrolling switches the voice. It has its own Read4U settings page
  and `mrthn-shl ipc read4u sel|clip|look|stop|pause|resume`.
- **Noctalia (v5):** a bar button. Click reads the selection, right click the clipboard, middle click stops.
- **[Tympanicz](https://github.com/Evelynnsrepos/tympanicz-manager):** choose Read4U as the audiobook voice.
- **fish:** completions come with the Home Manager module (`shell/r4u.fish`).
- **PowerShell:** add `Import-Module C:\path\to\Reed4U\shell\Read4U.psm1` to `$PROFILE` for tab completion
  and `Get-Content notes.md | Out-Read4U`.

<details>
<summary>Set up the Noctalia button</summary>
<br>

In `~/.config/noctalia/config.toml`:

```toml
[plugins]
enabled = ["evilynn/read4u"]   # keep your other plugins in this list

[[plugins.source]]
name     = "read4u"
kind     = "path"
location = "~/My-repos/Reed4U/noctalia"   # where you cloned this repository

[widget.read4u]
type = "evilynn/read4u:button"

[bar.main]
end = [..., "read4u", ...]      # put it where you like
```

</details>

### For other apps

An app can share your Read4U setup or keep one of its own: with `READ4U_APP=NAME` (or `r4u --app NAME`) it
gets its own settings, voices and daemon in `~/.config/read4u/apps/NAME`, and yours stays untouched. The full
contract is in [docs/INTEGRATION.md](docs/INTEGRATION.md).

<details>
<summary>Speech and PDF text for scripts</summary>
<br>

- `r4u synth --raw [--studio] [--lang de] [--title "Chapter 3"]`: text on stdin, 16-bit mono PCM on
  stdout (like `piper --output-raw`). It speaks once stdin is closed. Blank lines mark paragraphs;
  `--title` reads it as a chapter. With `--wav` a WAV header comes first, and the language is detected
  when `--lang` is missing.
- `r4u synth --info` prints the sample rate. Pass it the same `--studio` and `--lang` as `--raw`: the
  rate differs between voices.
- `r4u extract BOOK` (PDF, EPUB, Word...): `{title, lang, chapters: [{title, sentences}]}` as JSON. `--cover` adds a PDF's author and cover. Chapters come
  from the PDF outline (or parts of 10 pages); title page, copyright page, contents, running heads, page numbers,
  footnotes and repeated web addresses are left out; `""`
  entries mark paragraph ends.

</details>

## Speed

Everything here is a setting: under **Speed** in the settings window, or in `config.toml`.

| Setting | What it does |
| --- | --- |
| `quality = "auto"` | Hotkey `balanced`, audiobooks `best`. The default |
| `quality = "best"`, `"balanced"`, `"fast"` | One level for everything: VoxCPM2 takes 10, 7 or 5 steps; Pocket TTS uses its large, small or small 8-bit model. Kokoro is always fast |
| `threads = 4` | At most this many processor threads. 0, the default, lets the voice decide. Pocket TTS always uses two |
| `gpu_limit = 50` | Books use the graphics card half of the time and take about twice as long. 10 to 100; a book that is being made follows from its next sentence on. Reading aloud always uses all of it |
| `studio = "kokoro:af_heart"` | A fast voice for books too (**For books** in the window, or `r4u use kokoro:af_heart --studio`) |
| `device = "cpu"` | Keeps the graphics card free. Pocket TTS always runs on the processor |

A voice can have its own `quality` or `steps` in its `[voices.NAME]` table. To hear and time the levels on your
computer, run `r4u bench --voices pocket-de --lang de --quality best,balanced,fast "Ein Satz."`: an RTF below 1 is fast enough
for the hotkey.

## GPU

| VoxCPM2 on | Time per minute of audio | Good for |
| --- | --- | --- |
| CPU | about 7 min | audiobooks overnight |
| RX 6750 XT, Read4U limited to half a CPU core | 3.7 min | audiobooks |

That CPU limit was the bottleneck: the CPU feeds the GPU, so give it more for more speed. Neither is
fast enough for the hotkey; that is what Kokoro and Pocket TTS are for.

**AMD, Linux:** `READ4U_EXTRA="voxcpm rocm"` runs VoxCPM2 through ROCm (about 17 GB on disk). RX 6000
cards are set up automatically. It can't be combined with `chatterbox`. It used 5.6 GB of VRAM; close
games first, or the desktop can run out of it.

## Contributing

```sh
nix develop        # or any machine with uv
uv run pytest      # uses a silent test voice, no audio device needed
```

Work on a `feat/...` or `fix/...` branch. It goes into `unstable` first, then into `stable`.

## License

Read4U's own code is [MIT licensed](LICENSE). The voice models have their own licenses (see
[the engine table](#voices-and-cloning)), and PDF reading uses PyMuPDF, which is AGPL 3.0 or commercial.
