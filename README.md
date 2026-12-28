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
  <a href="#install">Install</a> · <a href="#first-steps">First steps</a> · <a href="#guides">Guides</a> · <a href="#clone-a-voice">Clone a voice</a> · <a href="#themes">Themes</a> · <a href="#integrations">Integrations</a>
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

Choose your system. Windows, Debian, Ubuntu, Mint and Fedora need no terminal.

| System | What to use |
| --- | --- |
| Debian 13, Ubuntu 24.04 and 26.04, Linux Mint 22, Pop!_OS | [The .deb package](#debian-ubuntu-and-mint) |
| Fedora 44 and 45 | [The .rpm package](#fedora) |
| Arch, EndeavourOS, CachyOS, Manjaro | [The Arch package](#arch) |
| NixOS | [The flake](#nixos) |
| Any other Linux | [Flatpak](#flatpak) |
| Windows 10 and 11 | [The installer](#windows) |

All of them are for 64-bit Intel and AMD processors. The flake is also set up for ARM, which nobody has tried.

**What you get:** the packages for Debian, Ubuntu, Fedora, Arch and NixOS have everything. The Flatpak and the Windows app run
voices on the processor only, and can't [read from the screen](#point-at-text-and-hear-it).

**The first start takes a while.** On Debian, Ubuntu, Fedora, Arch and NixOS, Read4U then downloads about 3.5 GB, which take 6 GB on the
disk. A notification tells you when it begins and when it is ready. Each voice is downloaded the first time it reads. After that,
Read4U works offline.

### Debian, Ubuntu and Mint

1. Download [read4u.deb](https://github.com/Evelynnsrepos/Reed4U/releases/latest/download/read4u.deb).
2. Open the file with a double click. Your software store opens.
3. Press **Install** and type your password.
4. Open **Read4U** from your apps.

<details>
<summary>With the terminal instead</summary>
<br>

```sh
cd ~/Downloads
curl -fLO https://github.com/Evelynnsrepos/Reed4U/releases/latest/download/read4u.deb
sudo apt install ./read4u.deb
r4u setup
```

The first line goes to your downloads, the second gets the file, the third installs it with all it needs, and the last opens the window.

</details>

### Fedora

1. Download [read4u.rpm](https://github.com/Evelynnsrepos/Reed4U/releases/latest/download/read4u.rpm).
2. Open the file with a double click. Your software store opens.
3. Press **Install** and type your password.
4. Open **Read4U** from your apps.

<details>
<summary>With the terminal instead</summary>
<br>

```sh
sudo dnf install https://github.com/Evelynnsrepos/Reed4U/releases/latest/download/read4u.rpm
r4u setup
```

</details>

### Arch

Arch has no store that opens a downloaded package, so this one needs the terminal:

```sh
cd ~/Downloads
curl -fLO https://github.com/Evelynnsrepos/Reed4U/releases/latest/download/read4u.pkg.tar.zst
sudo pacman -Syu
sudo pacman -U read4u.pkg.tar.zst
r4u setup
```

The second line gets the package, the third updates your system, the fourth installs Read4U, and the last opens the window.

### NixOS

1. Add Read4U to the inputs in your `flake.nix`:

   ```nix
   inputs.read4u.url = "github:Evelynnsrepos/Reed4U/stable";
   ```

2. Import it for your Home Manager user, in a file that gets `inputs`:

   ```nix
   imports = [ inputs.read4u.homeManagerModules.default ];
   ```

3. Rebuild your system the way you always do.
4. Open **Read4U** from your apps.

Without Home Manager, add the package itself. You then have the command `r4u`, but no icon:

```nix
environment.systemPackages = [ inputs.read4u.packages.${pkgs.stdenv.hostPlatform.system}.default ];
```

### Flatpak

It works on Wayland, not on X11. It isn't on Flathub yet.

1. No Flatpak yet? [flathub.org/setup](https://flathub.org/setup) shows how to get it on your system.
2. Download [Read4U.flatpak](https://github.com/Evelynnsrepos/Reed4U/releases/latest/download/Read4U.flatpak).
3. Open the file with a double click and press **Install**.
4. Open **Read4U** from your apps.

> [!NOTE]
> Wherever this page says `r4u`, write `flatpak run io.github.evelynnsrepos.Read4U` instead. Its settings are in
> `~/.var/app/io.github.evelynnsrepos.Read4U/config/read4u`.

<details>
<summary>With the terminal, and building it yourself (also for AMD graphics cards)</summary>
<br>

```sh
cd ~/Downloads
curl -fLO https://github.com/Evelynnsrepos/Reed4U/releases/latest/download/Read4U.flatpak
flatpak install --user ./Read4U.flatpak
```

**Build it yourself**, in a copy of this repository:

```sh
uv run --no-project --with packaging python flatpak/flatpak_sources.py
flatpak-builder --user --install --force-clean build-dir flatpak/io.github.evelynnsrepos.Read4U.yml
```

On NixOS, get the tools with `nix shell nixpkgs#flatpak-builder nixpkgs#appstream`, put
`SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt` in front of the first command, and if the build stops at
`rofiles-fuse`, add `--disable-rofiles-fuse`. The manifest builds offline, as Flathub requires.

**For an AMD graphics card** there is a second build, branch `rocm`, with the studio voice (VoxCPM2) on the
card. It is about 6 GB bigger, so it is build-it-yourself only:

```sh
uv run --no-project --with packaging python flatpak/flatpak_sources.py --rocm
flatpak-builder --user --install --force-clean build-dir flatpak/io.github.evelynnsrepos.Read4U.rocm.yml
flatpak run io.github.evelynnsrepos.Read4U//rocm sel
```

</details>

### Windows

1. Download [Read4U-Setup.exe](https://github.com/Evelynnsrepos/Reed4U/releases/latest/download/Read4U-Setup.exe) and open it.
2. Windows says it doesn't know this program, because the file isn't signed. Press **More info**, then **Run anyway**.
3. Wait a few minutes. It downloads about 1 GB. Then Read4U opens.

An icon next to the clock brings the keys: **Win+Shift+R** reads the marked text, **Win+Ctrl+Shift+R** the copied text. Its menu can
pause, stop, change the voice and open the window.

To get the marked text, Read4U presses Ctrl+C for you and then puts your copied text back. A copied picture is replaced.

<details>
<summary>With the terminal instead</summary>
<br>

```powershell
winget install astral-sh.uv
uv tool install --python 3.12 "read4u[pocket] @ git+https://github.com/Evelynnsrepos/Reed4U"
r4u tray --autostart   # start at login
r4u tray               # start now
```

For voice cloning, write `read4u[pocket,voxcpm]` in the second line. This way of installing needs [Git](https://git-scm.com/).

</details>

### Update or remove Read4U

**Update:** install the newer version the same way, over the old one. Your voices and settings stay. On NixOS, run
`nix flake update read4u` in the folder of your `flake.nix` and rebuild. What is new: [Releases](https://github.com/Evelynnsrepos/Reed4U/releases/latest).

**Remove:** use your software store, or one of these commands:

| System | Command |
| --- | --- |
| Debian, Ubuntu, Mint | `sudo apt remove read4u` |
| Fedora | `sudo dnf remove read4u` |
| Arch | `sudo pacman -Rs read4u` |
| Flatpak | `flatpak uninstall io.github.evelynnsrepos.Read4U` |

These folders stay. Delete them yourself if you want the space back: `~/.cache/read4u` (the programs), `~/.cache/huggingface` (the
voices, and models of other AI programs) and `~/.config/read4u` (your settings **and your own voices**).

## First steps

1. Open **Read4U** from your apps.
2. Press **Open a book or file** and choose something, or put text into the box and press **Read it to me**.
3. The first time, wait until the voice is downloaded. Then it reads, and shows the sentence it is at.

At the top are three parts:

- **Listen:** books, files, marked text, links, comics, and saving as MP3.
- **Voices:** hear every voice, choose who reads, clone a voice.
- **Settings:** speed, text size, letters for dyslexia, words to say differently, quality, colors.

Most parts have a **Read this to me** button that reads the part itself to you.

In a terminal, `r4u setup` opens the same window, and `r4u "Hello there"` reads something at once. Nearly everything in the window also
has a command, so each guide below shows both.

## Guides

| I want to… | |
| --- | --- |
| hear text I marked, with one key | [Read marked text with a key](#read-marked-text-with-a-key) |
| hear a book, a document or a web page | [Read a book, file or web page](#read-a-book-file-or-web-page) |
| make an MP3 or an audiobook | [Save a book as audio](#save-a-book-as-audio) |
| another voice | [Choose a voice](#choose-a-voice) |
| the voice to be faster, deeper or less whispery | [Change how a voice sounds](#change-how-a-voice-sounds) |
| my own voice | [Clone a voice](#clone-a-voice) |
| to know which voice engine is right for me | [Choose the engine](#choose-the-engine) |
| Read4U to be faster, or to leave my graphics card alone | [Speed, quality and the graphics card](#speed-quality-and-the-graphics-card) |
| a name or word said right | [Say a word right](#say-a-word-right) |
| Spanish, Japanese or another language | [Other languages](#other-languages) |
| to point at text on the screen | [Point at text and hear it](#point-at-text-and-hear-it) |
| game dialogue read by itself | [Auto read in games](#auto-read-in-games) |
| comics or manga | [Read comics and manga](#read-comics-and-manga) |
| larger text, letters for dyslexia, other colors | [Make it easier to see](#make-it-easier-to-see) |
| Read4U's voices in Orca | [Use it with Orca](#use-it-with-orca) |

### Read marked text with a key

Mark text in any app, press the key, and Read4U reads it. Press the key again to stop. On Windows the key is there already:
**Win+Shift+R**. On Linux you add it once. Its command is:

```sh
r4u sel
```

With the Flatpak it is `flatpak run io.github.evelynnsrepos.Read4U sel`.

**GNOME (Ubuntu, Fedora, Debian)**
1. Open **Settings**, then **Keyboard**, then **View and Customize Shortcuts**, then **Custom Shortcuts**.
2. Press **Add Shortcut**. Write `Read4U` as the name and `r4u sel` as the command.
3. Press **Set Shortcut**, then the keys you want, for example **Super+Shift+R**. Press **Add**.

**KDE Plasma**
1. Open **System Settings**, then **Keyboard**, then **Shortcuts**.
2. Press **Add New**, choose **Command or Script**, and write `r4u sel`.
3. Choose the new entry, add your keys there, and press **Apply**.

**Cinnamon (Linux Mint)**
1. Open **Keyboard** in the system settings, then **Shortcuts**, then **Custom Shortcuts**.
2. Press **Add custom shortcut**. Write `Read4U` as the name and `r4u sel` as the command, and press **Add**.
3. Double-click **unassigned** below and press your keys.

**niri**, in `~/.config/niri/config.kdl`, inside `binds { }`:

```kdl
Mod+Shift+R { spawn "r4u" "sel"; }    // marked text
Mod+Alt+R   { spawn "r4u" "clip"; }   // copied text
Mod+Shift+T { spawn "r4u" "look"; }   // point at text
Mod+Alt+T   { spawn "r4u" "box"; }    // draw a box around text
Mod+Alt+G   { spawn "r4u" "watch"; }  // auto read in games
Mod+Alt+C   { spawn "r4u" "comic"; }  // the comic on the screen
```

**Hyprland**, in `~/.config/hypr/hyprland.lua`:

```lua
hl.bind("SUPER + SHIFT + R", hl.dsp.exec_cmd("r4u sel"))
```

With an older `hyprland.conf`, write `bind = SUPER SHIFT, R, exec, r4u sel`.

**Sway**, in `~/.config/sway/config`:

```
bindsym $mod+Shift+r exec r4u sel
```

**No key?** Mark the text, open Read4U and press **Read the marked text**. Or right-click the Read4U icon and choose **Read the
marked text, or stop**. For text you copied, there is **Read the copied text**, or `r4u clip`.

**While it reads,** the keys for play, pause, next and previous on your keyboard or headset work too. Next and previous move by a
sentence. When Read4U is quiet, those keys belong to your music again.

### Read a book, file or web page

**In the window**
1. Open **Listen** and press **Open a book or file**. PDF, EPUB, Word (`.docx`), HTML, text files and comics work.
2. For a web page, copy its address, put it into the text box and press **Read it to me**. You hear the article, without menus and ads.
3. Use the big buttons: **Pause**, **Stop**, **Say it again**, **Skip ahead**, **Slower**, **Faster**.
4. Want to fall asleep to it? Choose a time at **Stop by itself**.

Open the same file again later, and Read4U goes on where you stopped. **Read it from the start** begins again. You can also
right-click a file in your file manager and open it with Read4U.

**In the terminal**

```sh
r4u book.epub                # read it, or go on where you stopped
r4u book.epub --start        # from the beginning
r4u book.pdf --pages 3-10    # only these pages
r4u https://example.com      # the article on a web page
git log -5 | r4u             # what another command prints
r4u add next.pdf             # read this one after the current one
r4u queue                    # what is waiting ("next" goes on with it, "clear" empties it)
r4u pause                    # also: resume, stop, next, back
r4u speed 1.5                # also: r4u speed + and r4u speed -
r4u sleep 30                 # stop in 30 minutes ("end": after the chapter, "off": never)
```

**Good to know**
- **Scanned PDFs** work too. Read4U recognises the text, which takes about a second per page, once. The Flatpak and the Windows app can't do that.
- **Leave things out:** under **Settings**, **Reading**, you can skip citations like [12], web addresses and everything in brackets.
- Copy-protected (DRM) books can't be read. A web page is fetched from its site. Nothing else leaves your computer.
- Read4U remembers only the file's path and a sentence number, in `~/.local/state/read4u/places.json`.

### Save a book as audio

**In the window**
1. Open **Listen** and go down to **Save as audio**.
2. Put in text, or choose a file.
3. Choose a **Voice**, or keep **The voice for saved books**. **Play** lets you hear it first. For a whole book, a Kokoro or Pocket voice is
   much faster than a VoxCPM2 voice.
4. Press **Save as MP3**. The file goes to the folder **Read4U** in your music folder.

**Stop for now** keeps what is done, and so does a power cut. The book then stands under **Not finished yet**, where **Go on** finishes it.
**Pause all books** stops every book for a while, also the ones other apps make, and gives your graphics card back.

**In the terminal**

```sh
r4u save book.epub book.mp3                             # also .ogg, .opus, .flac and .wav
r4u save book.epub book.mp3 --voice kokoro:af_heart     # with this voice
r4u save book.epub book.mp3 --preset fast               # with a preset
r4u books pause                                         # pause all books; r4u books resume goes on
```

After Ctrl+C or a power cut, the same command goes on where it stopped.

**Presets** keep a voice per language and a quality under one name. **best** and **fast** are always there. Make your own under
**Settings**, **Book presets**, or like this:

```sh
r4u preset quick --voice kokoro:af_heart --quality fast
r4u preset quick --voice pocket:juergen --lang de          # its German voice
r4u preset                                                 # list them
r4u preset quick --remove
```

[Tympanicz](https://github.com/Evelynnsrepos/tympanicz-manager) uses Read4U to turn EPUBs and PDFs into audiobooks with chapters.

### Choose a voice

Read4U keeps two voices for each language: one **for reading** to you right away, and one **for books** that you save as audio.

**In the window**
1. Open **Voices**.
2. Choose the **Language** of the texts.
3. Press **Play** next to a voice. It says its name. For your own text, open **Hear them say something else**.
4. Press **For reading**, **For books** or both. The next thing you read uses it.

The list has three groups. **Voices for everything** start right away. **Voices for saved books** sound the most natural but are too slow
to read to you live. They appear once you [added voice cloning](#clone-a-voice). **Your voices** are the ones you cloned.

**In the terminal**

```sh
r4u use                                # list the voices; * marks the one that reads to you
r4u use kokoro:bf_emma                 # change it
r4u use kokoro:af_heart --studio       # the voice for books
r4u use pocket:juergen --lang de       # the voice for German
r4u "How do I sound?"                  # listen
```

**German:** Kokoro has no German voice, so a Pocket voice reads German. English words in a German text ("Das Meeting war nice") stay
with the same speaker. The first whole English phrase takes a moment, because Pocket TTS loads its English.

### Change how a voice sounds

1. Open **Voices** and press **Adjust** next to a voice.
2. Move **Speed**, **Pitch**, **Pauses between sentences** or **Volume**. Some voices have more. Each change saves itself.
3. Press **Play** to hear it.
4. **Advanced: show everything** shows all that this voice has. **Back to normal** undoes your changes.

A voice whispers too much? Kokoro voices have **Mix with another voice**: choose a clear one there.

Without the window, write it into the [settings file](#the-settings-file), then run `r4u quit` so that the next read uses it:

```toml
[tune."kokoro:af_nicole"]
speed = 1.1           # 0.5 to 2
pitch = -1            # -6 to 6, below 0 is deeper
pause = 1.5           # 0 to 3, how long the pauses are
volume = 1.2          # 0.3 to 3
mix_with = "af_heart" # Kokoro only
mix = 0.5             # 0 to 1, how much of the other voice
```

### Clone a voice

Read4U can read in your own voice, in English and German. Your recordings stay on your computer.

> [!IMPORTANT]
> Only clone a voice when the person agreed to it.

There are two ways: a [short recording](#from-a-short-recording) of 10 to 20 seconds, which takes a few minutes, or [long
recordings](#from-long-recordings-the-closest-match), which come closest.

#### Get voice cloning, once

It needs another part, the engine VoxCPM2. It is about 5 GB, or 17 GB with an AMD graphics card on Linux. Not sure if VoxCPM2 is the
right one? See [Choose the engine](#choose-the-engine).

**In the window**
1. Open **Voices** and go to **Clone a voice**.
2. Press **Get voice cloning**. You can leave the window open and do something else.
3. When it says **It is ready**, go on below.

**In the terminal** (Debian, Ubuntu, Fedora, Arch, NixOS)

```sh
mkdir -p ~/.config/read4u
echo "voxcpm" >> ~/.config/read4u/extras        # AMD graphics card: "voxcpm rocm"
r4u info                                        # downloads it now, and prints your setup
```

#### From a short recording

**In the window**
1. Open **Voices** and go to **Clone a voice**.
2. Give the voice a **name** and choose the **language** you will read in. If there is a field **Engine**, keep **VoxCPM2 (best match)**. Press **Next**.
3. Go to a quiet room and sit close to the microphone. Press **Start recording** and read the text on the screen aloud. Then press
   **Stop recording**.
   - Reading it is hard? **Say the text to me** reads it to you first.
   - You have a recording already? Press **Choose an audio file**. It has to be 3 to 60 seconds long, and 10 to 20 work best. Then write down
     what is said in it, word for word. That makes a closer match.
4. Listen to your recording. Read4U tells you if it is too quiet or too loud. Press **Next**.
5. Tick the box that it is your voice or the person agreed, and press **Save and listen**. The first time, the voice model is downloaded.
6. Choose where you want to hear it: **When I save a book as audio**, **For everything**, or **Not yet**. A cloned voice is slow on most
   computers, so books are a good start.

You find your voice under **Your voices**. **Delete** there removes it and its recording.

**In the terminal**
1. Make a WAV file of 10 to 20 seconds. This records from your microphone (PipeWire) until you press Ctrl+C:

   ```sh
   mkdir -p ~/.config/read4u
   pw-record --rate 48000 --channels 1 ~/.config/read4u/me.wav
   ```

   You have a recording already? This turns it into the right format:

   ```sh
   ffmpeg -i recording.m4a -ac 1 -ar 48000 ~/.config/read4u/me.wav
   ```

2. Open the settings file `~/.config/read4u/config.toml` in an editor and add this at the end. `me` is the name of the voice:

   ```toml
   [voices.me]
   engine = "voxcpm"
   ref = "~/.config/read4u/me.wav"
   ref_text = "What I say in the recording, word for word."
   ```

3. Listen to it, then choose it:

   ```sh
   r4u save "This is my own voice." test.wav --voice me
   r4u use me --studio              # for books
   r4u use me --studio --lang de    # for German books
   r4u use me                       # to read to you
   ```

#### From long recordings: the closest match

Someone reads a script aloud, up to an hour, in German and English. Read4U finds each line in the recordings and clones from the clearest
ones. The result is one voice for both languages.

1. In the window, open **Voices** and go to **The closest match, from long recordings**. It is there once you have voice cloning.
2. Press **Open the script and the instructions**. Print it, or send it to the person who reads. It also says how to record: a phone in a
   quiet room is good enough. The first four parts of a language already help a lot.
3. Give the voice a name, choose **all recordings at once**, tick the box and press **Learn this voice**.
4. Wait. The first time, about 2 GB are downloaded. With a graphics card of 10 GB or more, Read4U then also trains on the recordings, which
   can take an hour or longer. It can't read to you meanwhile. You can close the window.

This one has no command. Everything about the voice is in `~/.config/read4u/voices/NAME` and goes when you delete the voice.

### Choose the engine

An engine is the AI that speaks. **You don't have to choose one:** Kokoro and Pocket TTS come with Read4U, and **Get voice cloning** adds
VoxCPM2. The other two are for trying things out.

| Engine | Good for | Languages | Clones | On the processor |
| --- | --- | --- | --- | --- |
| **Kokoro** (`kokoro`) | Reading to you, fast books | Eight, not German | No | Fast |
| **Pocket TTS** (`pocket`) | German, English, fast books | German and English | Yes, with a free Hugging Face account | Fast |
| **VoxCPM2** (`voxcpm`) | The most natural books, the best clones | German and English | Yes | About 7 minutes for a minute of audio |
| **Chatterbox** (`chatterbox`) | Trying another cloning engine | English, or many with `multilingual` | Yes, from about 10 seconds | Not measured |
| **Qwen3-TTS** (`qwen`) | Trying another cloning engine | German and English | Yes, needs the exact words of the clip | Not measured |

The licenses: Kokoro, VoxCPM2 and Qwen3-TTS are Apache 2.0, Chatterbox and the code of Pocket TTS are MIT.

**Which one for me?**
- Read to me right now: **Kokoro**. For German: **Pocket TTS**.
- A book that sounds as good as possible: **VoxCPM2**, best with a graphics card of 8 GB or more. It used 5.6 GB in our test.
- A whole book tonight on a computer without a graphics card: **Kokoro** or **Pocket TTS**.
- My own voice: **VoxCPM2**. My own voice, read to me live: **Pocket TTS**.

**In the window**
- You choose the engine **by choosing a voice**. Under **Voices**, the group **Voices for everything** has Kokoro and Pocket TTS, and **Voices for
  saved books** has VoxCPM2.
- **For a clone**, the first step has a field **Engine**. It only shows when more than one engine on your computer can clone.

**In the terminal,** the word before the colon is the engine:

```sh
r4u use kokoro:bf_emma
r4u use pocket:juergen --lang de
r4u use "voxcpm:a calm, warm woman" --studio
```

For a voice of your own, `engine` in the settings file chooses it. Each engine wants something else there:

```toml
[voices.me-voxcpm]
engine = "voxcpm"
ref = "~/.config/read4u/me.wav"
ref_text = "The words in the clip."     # makes a closer match

[voices.me-pocket]
engine = "pocket"
ref = "~/.config/read4u/me.wav"
lang = "en"                             # or "de"

[voices.me-chatterbox]
engine = "chatterbox"
ref = "~/.config/read4u/me.wav"
variant = "turbo"                       # English. "nano": for the processor. "multilingual": add lang = "de"

[voices.me-qwen]
engine = "qwen"
ref = "~/.config/read4u/me.wav"
ref_text = "The words in the clip."     # needed
lang = "English"                        # or "German"
```

**Add an engine** (Debian, Ubuntu, Fedora, Arch, NixOS). The file `~/.config/read4u/extras` names what Read4U adds to itself. `voxcpm` can
stand there together with `qwen`:

```sh
echo "qwen" >> ~/.config/read4u/extras
r4u info                                  # downloads it now
```

Chatterbox fits neither with Pocket TTS nor with Qwen. While `chatterbox` is in that file, Pocket TTS and with it the fast German voice are
off. It also needs Git. To take an engine out, delete its name from the file.

<details>
<summary>Clone with Pocket TTS</summary>
<br>

Its makers want you to accept their terms first:

1. Make a free account on [huggingface.co](https://huggingface.co/join).
2. Open [kyutai/pocket-tts](https://huggingface.co/kyutai/pocket-tts) and accept the terms.
3. Log in on your computer. On Debian, Ubuntu, Fedora, Arch and NixOS:

   ```sh
   ~/.cache/read4u/venv/bin/hf auth login
   ```

4. Open Read4U again. **Pocket TTS (fast)** is now a choice at **Engine** when you clone a voice.

</details>

**Compare them by ear.** This reads the same passage with each voice, shows how long each took, and puts WAV files into the folder `read4u-bench`:

```sh
r4u bench chapter.pdf --voices kokoro:af_heart,pocket:anna,me
```

An **RTF** below 1 is fast enough to read to you live.

### Speed, quality and the graphics card

**In the window,** open **Settings** and go to **Quality and computer**:
- **Reading stops and starts, or takes long to begin?** Set **Quality** to **Fastest**.
- **You want to use the computer while a book is made?** Set **Graphics card for saved books** to **Half**.
- **You need the whole graphics card for a game?** Under **Voices**, **Who reads what**, set **Voices run on** to **Processor**. Or tick **Pause all books** under **Listen**.

**In the terminal**

| Command | In the settings file | What it does |
| --- | --- | --- |
| `r4u quality auto` | `quality = "auto"` | Balanced for reading to you, best for books. The default |
| `r4u quality fast` | `quality = "fast"` | One level for everything: `best`, `balanced` or `fast`. VoxCPM2 takes 10, 7 or 5 steps; Pocket TTS uses its large, small or small 8-bit model. Kokoro is always fast |
| `r4u gpu 50` | `gpu_limit = 50` | Books use the graphics card half of the time and take about twice as long. 10 to 100. A book that is being made follows from its next sentence on |
| `r4u device cpu` | `device = "cpu"` | Voices run on the processor. `gpu` forces the graphics card, `auto` uses it when there is one. Pocket TTS always runs on the processor |
| `r4u threads 4` | `threads = 4` | At most this many processor threads. 0, the default, lets the voice decide. Pocket TTS always uses two |

A voice can have its own `quality` or `steps` in its `[voices.NAME]` table.

**How fast is VoxCPM2?**

| On | Time per minute of audio |
| --- | --- |
| Processor | about 7 minutes |
| RX 6750 XT, with Read4U limited to half a processor core | 3.7 minutes |

That limit was the bottleneck, because the processor feeds the graphics card. Neither is fast enough to read to you live.

**NVIDIA:** the packages for Debian, Ubuntu, Fedora, Arch and NixOS use the card by themselves, if its driver is installed. Nobody has tried that yet.

**AMD:** the same packages can use it on Linux. **Get voice cloning** chooses the right download when your card has 8 GB or more. In the
terminal, put `voxcpm rocm` into the `extras` file (about 17 GB on the disk). RX 6000 cards are set up automatically. It doesn't work
together with `chatterbox`. Close games first, or the desktop can run out of graphics memory. If Read4U still uses the processor, your user may not
be allowed to use the card: run `sudo usermod -aG render,video $USER`, then restart the computer.

### Say a word right

**In the window**
1. Open **Settings** and go to **Say it right**.
2. Write the **Word** and how to **Say it like**, the way it sounds. Small letters fit any spelling of the word.
3. Press **Add**, then **Try**.

**In the terminal**

```sh
r4u pronounce niri neary       # say "niri" like "neary"
r4u pronounce                  # list your words
r4u pronounce niri --remove
```

It counts for reading and for books.

### Other languages

Read4U notices the language by itself. A very short text may be taken for English.

- **English, German, Spanish, French, Italian, Portuguese (Brazil), Hindi:** work right away.
- **Japanese and Chinese:** open **Voices**, **Who reads what**, **More languages**, and press **Get Japanese** or **Get Chinese** (about 1 GB each).
  In the terminal, add `ja` or `zh` to `~/.config/read4u/extras`.

**Choose the voice of a language:** pick the language at the top of **Voices**, or run `r4u use kokoro:em_alex --lang es`. The
codes are `en`, `de`, `es`, `fr`, `it`, `pt`, `hi`, `ja` and `zh`.

### Point at text and hear it

This reads text anywhere on the screen, also in pictures and in apps where you can't mark anything.

**What it needs:** Linux with **niri, Hyprland or Sway**, one of our packages (not the Flatpak), and Quickshell.
**GNOME and KDE can't do it**, because they don't let Read4U take the picture of the screen that it reads from. It is built for niri and little tried on the others.

| System | Get Quickshell |
| --- | --- |
| Fedora | `sudo dnf install quickshell` |
| Arch | `sudo pacman -S quickshell` |
| NixOS | Add `pkgs.quickshell` to your packages |
| Debian 13, Ubuntu | Not in their package lists yet. See [quickshell.org](https://quickshell.org) |

**Point at a paragraph**
1. Press your key for `r4u look`, or press **Point at text on the screen** under **Listen** and bring the text to the front.
2. Point at any text. A glass bubble flows around the paragraph.
3. **Click** to hear it, or **Shift+click** to hear everything from there on.
4. **Space** pauses, the **arrow keys** skip, and **Esc** stops. A right click closes the glass but lets it read on.

**Draw a box around text:** drag with the mouse in the same view. Or use `r4u box` (**Draw a box around text** in the window), which starts
right away and closes once it has read it.

A screen full of text takes a few seconds to recognise. In games and videos, expect some stray scraps.

### Auto read in games

Needs the same as [pointing at text](#point-at-text-and-hear-it).

1. In the game, press your key for `r4u watch`. Or press **Auto read in a game** in the window and go to your game within 4 seconds.
2. Draw a box where the game shows its text, such as the dialogue. A tight box works best.
3. Play on. Every new text in the box is read by itself, and clicking ahead goes straight to the new line.
4. The same key turns it off.

Each text is read once, even if it flickers, moves or comes back. Only after it was gone for two minutes is it read again. A change in
the numbers alone, such as a timer or your money, is not read. To hear something again, draw a box around it with `r4u box`.

On niri it rests while another window is in front, and ends when the game is
closed. Elsewhere, turn it off yourself.

### Read comics and manga

**A file, in the window**
1. Open **Listen** and press **Read a comic or manga**.
2. Choose a CBZ, CBR, CB7 or PDF file, or a picture. The page shows in the window, with a frame around the bubble being read.

**The comic on your screen:** press **Read the comic on the screen**. It reads the page you see. This needs the same as [pointing at
text](#point-at-text-and-hear-it).

**In the terminal:** `r4u comic FILE` reads a file or a folder of pictures, and `r4u comic` the one on the screen.

- Read4U goes panel by panel and finds out by itself whether it is a manga, which goes from right to left. When it guesses wrong, choose
  the side under **Settings**, **Comics and manga**.
- Big letters are read louder, whispers softer, questions and shouts in another tone. Sounds like BOOM, KNOCK KNOCK or SPLASH are
  played, twelve kinds in all. You can switch both off in the same place.
- It still mixes up a letter now and then, most of all in hand lettering. Panels that overlap can end up in the wrong order.
- `r4u save comic.cbz comic.mp3` saves the words only, without moods and sounds.
- The first comic downloads 45 MB. A page takes one or two seconds, once.

The bubbles are found by [comic-text-and-bubble-detector](https://huggingface.co/ogkalu/comic-text-and-bubble-detector) and
read by [PP-OCRv6](https://huggingface.co/PaddlePaddle/PP-OCRv6_small_rec_onnx), both Apache 2.0.

### Make it easier to see

Open **Settings**. Each of these saves itself.

- **Text size** and **Letters** count for the window and for the strip with the sentence being read. **OpenDyslexic** is made for dyslexia. It comes with the
  NixOS flake and the Debian and Ubuntu package. On Fedora and Arch, install the font yourself.
- **Show the sentence at the bottom of the screen** adds a strip when you read with a key. Click it to pause, right-click to stop. It
  needs Wayland and Quickshell. In the terminal: `r4u caption on` or `r4u caption off`.
- **Darken everything but the line being read** is for pointing at text.
- **Theme** changes the colors, see [Themes](#themes).

Single words are marked for English Kokoro voices. The other voices don't say when each word comes, so there you see the sentence.

### Use it with Orca

Orca, Firefox and other programs speak through Speech Dispatcher. Read4U can be one of its voices. This needs Speech Dispatcher 0.12 or
newer, and doesn't work with the Flatpak.

1. In the window, open **Settings**, **Keys and other apps**, and tick **Give Read4U's voices to the Orca screen reader**. Or run `r4u orca on`.
2. Log out and in again.
3. In Orca's preferences, open **Voice** and choose **read4u** as the speech synthesizer.

`spd-say -o read4u Hello` tries it without Orca, and `r4u orca off` takes it out again.

Speed and volume come from Orca, and words you taught Read4U count here too. The first words after a login take several seconds. Pitch
settings have no effect. A studio voice is too slow for this, so use Kokoro. If your `speechd.conf` lists modules with `AddModule`, add
`AddModule "read4u" "sd_read4u" ""` there.

## When something doesn't work

| Problem | Try this |
| --- | --- |
| Nothing happens after the first start | It is still downloading. Run `r4u setup` in a terminal to see what goes wrong |
| No sound | Is the right output chosen in your sound settings? On Arch, install `pipewire-alsa` |
| "No text is marked" | Mark the text again and leave the mouse there. Some apps don't tell others what is marked: copy the text and use `r4u clip` |
| The key does nothing | Try the command in a terminal. If your desktop can't find `r4u`, write the whole path, which `command -v r4u` shows |
| Reading stops and starts | Choose a Kokoro or Pocket voice, or **Quality**: **Fastest** |
| The voice doesn't work on the graphics card | `r4u device cpu`, or **Voices run on**: **Processor** |
| "Get voice cloning" fails | Check the internet connection and the free space (5 GB, or 17 GB for AMD, and 2 GB more) |
| A command seems stuck | `r4u quit` stops Read4U in the background. The next command starts it again |

Still stuck? [Open an issue](https://github.com/Evelynnsrepos/Reed4U/issues) with your system, what you did, and what `r4u info` prints.

## All commands

<details>
<summary>Show the list</summary>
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
| `r4u books list` | Every book that is being made, how far it is and how long it still takes |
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

The first `r4u` starts a small background program that keeps the voice loaded, so later calls return at once.
It listens on 127.0.0.1 only and checks a random token kept in `~/.local/state/read4u/daemon.json` (readable
by you only). The window is on 127.0.0.1 only as well. It opens as its own window with Chromium, Chrome, Brave, Vivaldi or Edge,
otherwise as a browser tab.

## The settings file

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

Audiobooks and other apps that use `r4u synth` always get normal speed, except for a voice you adjusted yourself.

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
  from the PDF outline (its lower levels too where a chapter would be over an hour; without one, parts of 10 pages); title page, copyright page, contents, running heads, page numbers,
  footnotes and repeated web addresses are left out; `""`
  entries mark paragraph ends.

</details>

## Contributing

```sh
nix develop        # or any machine with uv
uv run pytest      # uses a silent test voice, no audio device needed
```

Work on a `feat/...` or `fix/...` branch. It goes into `unstable` first, then into `stable`.

## License

Read4U's own code is [MIT licensed](LICENSE). The voice models have their own licenses (see
[the engine table](#choose-the-engine)), and PDF reading uses PyMuPDF, which is AGPL 3.0 or commercial.
