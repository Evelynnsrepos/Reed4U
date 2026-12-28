# Using Read4U from another app

Everything goes through the `r4u` program. Apps never read Read4U's files or talk to its daemon directly,
so they keep working when those change. This is the contract; it holds from Read4U 0.1.0 on.

## Two ways to set it up

An app offers both and remembers the choice:

- **Connect:** run `r4u` as it is. The app uses the voices and settings the person already chose
  in Read4U (`~/.config/read4u/config.toml`).
- **Just for this app:** run every `r4u` command with the environment variable `READ4U_APP=<app>`
  (letters, digits, `-` and `_`; e.g. `tympanicz`). The app then gets its own settings, voices and
  background daemon in `~/.config/read4u/apps/<app>/` (state in `~/.local/state/read4u/apps/<app>/`;
  on Windows `%APPDATA%\read4u\apps\<app>` and `%LOCALAPPDATA%\read4u\apps\<app>`), and the
  person's own setup stays untouched. `r4u --app <app> ...` does the same from a shell.
  Remove `READ4U_APP` from the environment in Connect mode, so a value inherited from elsewhere
  can't leak in.

## Commands

| Command | What it does |
| --- | --- |
| `r4u info` | JSON: `version`, `app` (empty = the shared setup), `config` (path), `device` (`auto`/`gpu`/`cpu`), `quality` (`auto`/`best`/`balanced`/`fast`), `threads` (0 = automatic), `gpu_limit` (percent, 100 = no limit), `voices` (`[{label, engine, clone, preset}]`; `preset` names the preset that a standard voice is), `builtin` (more voice labels), `presets` (the same per language: `{en: [...], de: [...]}`), `profiles` (`{en: {live, studio}, de: {...}, es: ...}`), `more` (voices of the other languages: `{es: {voices, extra}}`; `extra` is set when `READ4U_EXTRA` has to name it first), `book_presets` (`[{name, quality, voices: {en: LABEL, de: LABEL, ...}, own, always}]`; `own`: in the config file, `always`: `best` or `fast`, which can be changed but not removed), `books_paused`, `say` (`{word: spoken}`), `engines` (installed studio engines), `running` (daemon up). Fails or prints no `version` on Read4U before 0.1.0: treat that as "update Read4U". |
| `r4u use` | Lists the hotkey voices, `* ` before the current one. |
| `r4u use LABEL [--studio] [--lang de]` | Sets the hotkey (or, with `--studio`, audiobook) voice. Exit code 1 + message on stderr for an unknown voice. |
| `r4u device [auto\|gpu\|cpu]` | Lists (`* ` marks the current) or sets where voices run. |
| `r4u quality [auto\|best\|balanced\|fast]` | Lists or sets how much time voices may take. |
| `r4u threads [N]` | Prints or sets how many processor threads voices may use, 0 to 256 (0 = automatic). |
| `r4u gpu [N]` | Prints or sets how many percent of the time books may keep the graphics card busy, 10 to 100 (100 = no limit). Holds for `synth --studio`, `synth --voice` and `save`; one that is running follows from its next sentence on. Only when `r4u info` has `gpu_limit`: older versions read the word "gpu" aloud. |
| `r4u books [pause\|resume]` | Prints `paused` or `not paused`, or pauses and resumes everything that makes books on this computer: `synth --studio`, `--voice` or `--preset`, `save` and the window, in every app's setup. A running program finishes its sentence, gives the graphics card back and waits; after `resume` it loads the voice again and goes on by itself, so its caller only has to be patient. The same happens for a while when someone listens to another big voice, because most graphics cards have no room for two. `r4u books list` prints a line per book that is being made, with the time left (since 0.4.0). It stays paused after a restart, and a `synth` started meanwhile waits too. Only when `r4u info` has `books_paused`: older versions read the words aloud. |
| `r4u preset [NAME [--voice LABEL [--lang de]] [--quality Q]]` / `r4u preset NAME --remove` | Lists, makes, changes or removes a book preset: a voice per language and a quality (`auto`, `best`, `balanced`, `fast`). What you don't name stays as it was; a language without a voice gets the audiobook voice. Read them from `book_presets` in `r4u info`, and only use this when it is there. |
| `r4u setup [FILE]` | Opens the Read4U window: listening, cloning, voices, settings. A file is read right away. |
| `r4u voices` | The same window, open where a person hears every voice and chooses one. Offer it as a button in your settings. Only when `r4u info` has `presets` and its voices have `preset`: older versions read the word "voices" aloud. |
| `r4u sel` / `r4u clip` / `r4u stop` / `pause` / `resume` / `status` | Read the highlighted text / clipboard (again: stop), control playback, `status` prints `idle`, `speaking: …` or, when the last reading failed, `error: …`. |
| `r4u next` / `back` / `speed [N\|+\|-]` | Skip a sentence, go back one, print or set the reading speed (0.5 to 4). |
| `r4u follow` | One line of JSON per change until the reading ends: `{speaking, paused, current, i, n, word, speed, title, sleep, queue, key, at}`. `i` of `n` is the sentence, `word` the number of the word in `current` split at spaces (null when the voice has no word timing), `sleep` the minutes left, `end` or null, `queue` the titles waiting, `key` the file or address, `at` in a comic `[page, bubble]`, both from 0. |
| `r4u FILE\|LINK\|TEXT [--start]` | Read a PDF, EPUB, Word, HTML or text file or a web page; goes on where it stopped, `--start` starts over. |
| `r4u add FILE\|LINK\|TEXT\|sel\|clip` / `r4u queue [next\|clear]` | Read it next / print the queue, skip to the next one, empty it. |
| `r4u save FILE\|LINK\|TEXT OUT.mp3 [--voice LABEL] [--lang de] [--force]` | Save as audio (mp3, ogg, opus, flac, wav). |
| `r4u sleep [MINUTES\|end\|off]` | Print or set the sleep timer. It pauses, so `resume` goes on there. |
| `r4u pronounce [WORD [SPOKEN\|--remove]]` | List, print, set or forget how a word is said. |
| `r4u look` | Hover to read (Wayland with Quickshell): run again to close. |
| `r4u box` | Draw a box on the screen and hear the text in it (needs the same): run again to close. |
| `r4u watch` | Auto read for games (needs the same): draw a box, and new text in it is read by itself; run again to turn it off. |
| `r4u comic [FILE]` | Read a comic bubble by bubble, with moods and sound effects. Without a file: the one on the screen (needs the same). |
| `r4u synth --raw --wav [--studio\|--voice LABEL\|--preset NAME] [--lang de] [--title T] [--timing]` | Sentences on stdin (one per line, blank line = paragraph) → WAV on stdout. If it is killed or the power goes, the same call again (same text, title and voice) starts the WAV from the beginning but takes the finished sentences from the disk, so it soon is where it was. Kept for 30 days. With `--timing`, stderr also gets a line of JSON for each sentence as it is spoken: `{"at": 2.35, "text": "...", "i": 12, "n": 340, "left": 5400}`, `at` in seconds from the start of the audio, `text` as it was read (the title too), `i` of `n` how far it is and `left` about how many seconds the rest takes (null for the first few sentences; `i`, `n` and `left` are missing before 0.4.0). Other lines can stand between them. Older versions ignore `--timing`. |
| `r4u extract BOOK` | A PDF, EPUB, Word, HTML or text file as JSON: `{title, lang, chapters: [{title, sentences}]}`. The title page, copyright page, table of contents and the like are left out, and so are running heads, page numbers and repeated source addresses. With `--cover`, a PDF also has `author` and `cover` (its first page as a base64 JPEG, when that is a picture and not text), both empty if there is none. Older versions ignore `--cover`. |

Every command exits non-zero with a one-line reason on stderr when it fails. Reading (`sel`, `clip`,
`pause`, `resume`, text) starts the background daemon if it isn't running; `status`, `stop`, `next`,
`back`, `speed`, `info`, `use`, `device`, `quality`, `threads`, `gpu`, `books` and `preset` never do, so polling them is cheap.
