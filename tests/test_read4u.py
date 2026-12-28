import json
import os
import shutil
import subprocess
import sys
import threading
import time
import weakref

import pytest

from read4u import daemon
from read4u.cli import request
from read4u.textprep import sentences


def test_sentences_split_and_clean():
    text = "Hello there. This is \x1b[1mbold\x1b[0m text!\nSecond para, e.g. this one.\n\nAnd a hyphen-\nated word."
    assert sentences(text) == [
        "Hello there.", "This is bold text!",
        "Second para, for example this one.", "And a hyphenated word.",
    ]


def test_long_sentence_is_cut_at_commas():
    parts = sentences(", ".join(["word " * 20] * 10))
    assert len(parts) > 1 and all(len(p) <= 400 for p in parts)


def test_markdown_marks_dropped():
    assert sentences("# Title\n\n**Bold** and `code`.") == ["Title", "Bold and code."]


@pytest.fixture
def running_daemon(tmp_path, monkeypatch):
    env = {**os.environ, "XDG_STATE_HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path),
           "READ4U_ENGINE": "silent", "READ4U_NO_AUDIO": "1"}
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    proc = subprocess.Popen([sys.executable, "-m", "read4u.daemon"], env=env)
    for _ in range(50):
        if daemon.state_file().exists():
            break
        time.sleep(0.1)
    yield
    request("quit")
    proc.wait(timeout=5)


def test_daemon_say_status_stop(running_daemon):
    assert oct(daemon.state_file().stat().st_mode & 0o777) == "0o600"
    assert request("say", text="One two three four five. " * 20)["sentences"] == 20
    time.sleep(0.3)
    st = request("status")
    assert st["speaking"] and st["current"].startswith("One two")
    request("stop")
    time.sleep(0.3)
    assert request("status")["speaking"] is False


def test_the_daemon_lets_go_of_an_apps_pipe(tmp_path):
    """An app reads stderr through a pipe that closes with the command: a daemon that kept it died in the middle of
    reporting an error, and `status` said "speaking" for good."""
    env = {**os.environ, "XDG_STATE_HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path),
           "READ4U_ENGINE": "silent", "READ4U_NO_AUDIO": "1"}
    r4u = [sys.executable, "-c", "from read4u.cli import main; main()"]
    try:  # the pipe only ends when nobody holds it any more
        subprocess.run([*r4u, "One two three."], env=env, stderr=subprocess.PIPE, check=True, timeout=15)
    finally:
        subprocess.run([*r4u, "quit"], env=env)


def test_long_text_is_not_taken_for_a_file_name(running_daemon):
    from read4u import cli
    cli.main(["A sentence that goes on. " * 100])
    assert cli.request("status")["speaking"]


def test_daemon_rejects_bad_token(running_daemon):
    import socket
    port = json.loads(daemon.state_file().read_text())["port"]
    with socket.create_connection(("127.0.0.1", port)) as s:
        s.sendall(b'{"cmd": "say", "text": "hi", "token": "nope"}\n')
        assert json.loads(s.makefile().readline())["error"] == "bad token"


def test_config_profiles(tmp_path, monkeypatch):
    from read4u import config
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setitem(config.DEFAULT, "quality", "best")
    assert config.voice("live") == {"engine": "kokoro"}
    assert config.voice("studio") == {"engine": "kokoro"}  # falls back to live
    (tmp_path / "read4u").mkdir()
    (tmp_path / "read4u" / "config.toml").write_text(
        'studio = "vox"\n[voices.vox]\nengine = "voxcpm"\nref = "~/me.wav"\n')
    assert config.voice("studio") == {"engine": "voxcpm", "ref": "~/me.wav"}
    with pytest.raises(SystemExit):
        config.voice("nope")
    assert config.voice("kokoro:bf_emma") == {"engine": "kokoro", "voice": "bf_emma"}
    assert config.voice("voxcpm:a calm, warm narrator") == {"engine": "voxcpm", "style": "a calm, warm narrator"}


def test_bench_writes_wavs(tmp_path):
    import wave
    env = {**os.environ, "READ4U_ENGINE": "silent", "XDG_CONFIG_HOME": str(tmp_path)}
    out = subprocess.run([sys.executable, "-m", "read4u.cli", "bench", "--out", str(tmp_path / "b")],
                         env=env, capture_output=True, text=True).stdout
    assert "RTF" in out
    with wave.open(str(tmp_path / "b" / "kokoro.wav")) as w:
        assert w.getframerate() == 24000 and w.getnframes() > 0
    subprocess.run([sys.executable, "-m", "read4u.cli", "bench", "--voices", "kokoro:bf_emma;voxcpm:calm, warm",
                    "--out", str(tmp_path / "c")], env=env, check=True)
    assert sorted(p.name for p in (tmp_path / "c").iterdir()) == ["kokoro_bf_emma.wav", "voxcpm_calm_warm.wav"]


def test_synth_raw_outputs_pcm():
    env = {**os.environ, "READ4U_ENGINE": "silent", "XDG_CONFIG_HOME": "/nonexistent"}
    run = lambda *a, **kw: subprocess.run([sys.executable, "-m", "read4u.cli", "synth", *a], env=env,
                                          capture_output=True, **kw)
    assert run("--info").stdout.strip() == b"24000"
    out = run("--raw", input=b"two words\none\n").stdout
    assert len(out) == (3 * 720 + int(0.8 * 24000)) * 2  # 3 words x 30 ms at 24 kHz, a paragraph pause; 2 bytes each


def test_german_detection_and_cleanup():
    from read4u.textprep import language
    de = "Am 3. Oktober ging er z.B. mit dem Hund spazieren. Das ist nicht weit, d.h. ca. zwei Kilometer."
    assert language(de) == "de" and language("The dog is not far from the house.") == "en"
    assert sentences(de) == ["Am 3. Oktober ging er zum Beispiel mit dem Hund spazieren.",
                             "Das ist nicht weit, das heißt circa zwei Kilometer."]
    assert sentences("Wir sind auf Mallorca. Das steht auf S. 12 und nicht im ABS. Gut.") == [
        "Wir sind auf Mallorca.", "Das steht auf Seite 12 und nicht im ABS.", "Gut."]
    assert sentences("It was built in 1990. Then it was sold.") == ["It was built in 1990.", "Then it was sold."]


def test_german_text_routes_to_german_voice(tmp_path, monkeypatch):
    from read4u import config
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setitem(config.DEFAULT, "quality", "best")
    monkeypatch.setitem(config.DEFAULT["lang"], "de", {"live": "voxcpm", "studio": "voxcpm"})
    assert config.voice("live", lang="de")["engine"] == "voxcpm"
    assert config.voice("live", lang="en") == {"engine": "kokoro"}
    (tmp_path / "read4u").mkdir()
    (tmp_path / "read4u" / "config.toml").write_text(
        '[voices.me-de]\nengine = "qwen"\nlang = "German"\n[lang.de]\nstudio = "me-de"\n')
    assert config.voice("studio", lang="de") == {"engine": "qwen", "lang": "German"}
    assert config.voice("live", lang="de")["engine"] == "voxcpm"  # only studio was overridden


def test_german_falls_back_when_its_engine_is_missing(tmp_path, monkeypatch):
    from read4u import daemon, engines
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))

    def load(name, **_):
        if name in ("voxcpm", "pocket"):
            raise ImportError(name)
        return name
    monkeypatch.setattr(engines, "load", load)
    assert daemon.Speaker().engine("de") == "kokoro"


@pytest.fixture
def setup_page(tmp_path, monkeypatch):
    import threading
    import urllib.request
    from read4u import ui
    for var in ("XDG_CONFIG_HOME", "XDG_STATE_HOME"):
        monkeypatch.setenv(var, str(tmp_path))
    monkeypatch.setenv("READ4U_ENGINE", "silent")
    server, token = ui.make_server()
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def call(path, body=None, token=token):
        req = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}{path}",
                                     json.dumps(body).encode() if body is not None else None, {"X-Token": token})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()
    yield call, tmp_path / "read4u"
    server.shutdown()


def _clip(seconds):
    import base64
    import numpy as np
    from read4u.engines import wav_bytes
    return base64.b64encode(wav_bytes(np.zeros(int(8000 * seconds), np.float32), 8000)).decode()


def test_setup_page_clones_and_assigns_a_voice(setup_page):
    from read4u import config
    call, home = setup_page
    home.mkdir()
    (home / "config.toml").write_text('# my notes\nlive = "kokoro"  # fast\n\n[voices.kokoro]\nengine = "kokoro"\n')
    voice = {"name": "../My Voice!", "engine": "voxcpm", "lang": "en", "text": 'Say "hi".', "wav": _clip(4)}
    assert json.loads(call("/api/voice", voice)[1]) == {"label": "my-voice"}
    clip = home / "voices" / "my-voice.wav"
    assert clip.stat().st_mode & 0o777 == 0o600
    assert config.voice("my-voice") == {"engine": "voxcpm", "ref": str(clip), "ref_text": 'Say "hi".'}
    assert call("/api/voice", voice)[0] == 400  # never overwrites a recording

    chosen = {"en": {"studio": "my-voice", "live": "kokoro:bf_emma"}, "de": {"studio": "my-voice"}}
    assert call("/api/profiles", {"profiles": chosen})[0] == 200
    assert config.voice("studio")["ref"] == config.voice("studio", lang="de")["ref"] == str(clip)
    assert config.voice("live") == {"engine": "kokoro", "voice": "bf_emma", "quality": "balanced"}
    text = (home / "config.toml").read_text()
    assert "# my notes" in text and "# fast" in text

    status, wav = call("/api/preview", {"label": "my-voice", "lang": "en", "text": "Hello there."})
    assert status == 200 and wav[:4] == b"RIFF"

    assert call("/api/delete", {"label": "my-voice"})[0] == 400 and clip.exists()  # still in use
    call("/api/profiles", {"profiles": {"en": {"studio": "kokoro"}, "de": {"studio": "voxcpm"}}})
    assert call("/api/delete", {"label": "my-voice"})[0] == 200 and not clip.exists()


def test_setup_page_refuses_bad_requests(setup_page):
    call, home = setup_page
    ok = {"name": "me", "engine": "voxcpm", "lang": "en", "text": "", "wav": _clip(4)}
    assert call("/api/state", token="wrong")[0] == 403
    assert call("/api/voice", {**ok, "wav": _clip(1)})[0] == 400
    assert call("/api/voice", {**ok, "wav": "bm90IGF1ZGlv"})[0] == 400
    assert call("/api/voice", {**ok, "engine": "qwen"})[0] == 400  # needs the words
    assert call("/api/profiles", {"profiles": {"en": {"live": "nobody"}}})[0] == 400
    assert not home.exists()


def test_deleting_a_voice_keeps_the_users_own_file(setup_page, tmp_path):
    call, home = setup_page
    own = tmp_path / "own.wav"
    own.write_bytes(b"x")
    home.mkdir()
    (home / "config.toml").write_text(f'[voices.mine]\nengine = "voxcpm"\nref = "{own}"\n')
    assert call("/api/delete", {"label": "mine"})[0] == 200
    assert own.exists()


def _make_pdf(path, pages, toc=None):
    import pymupdf
    doc = pymupdf.open()
    for i, body in enumerate(pages, 1):
        page = doc.new_page()
        page.insert_text((72, 40), "My Book - running head")
        page.insert_text((72, 100), body)
        page.insert_text((300, 800), str(i))
    if toc:
        doc.set_toc(toc)
    doc.save(path)


def test_extract_pdf_chapters_from_outline(tmp_path):
    pdf = tmp_path / "book.pdf"
    _make_pdf(pdf, ["Intro text here.", "Chapter one starts. It goes on.", "More of chapter one.",
                    "Chapter two begins now."], toc=[[1, "One", 2], [1, "Two", 4]])
    out = subprocess.run([sys.executable, "-m", "read4u.cli", "extract", str(pdf)],
                         capture_output=True, text=True, check=True).stdout
    book = json.loads(out)
    assert [c["title"] for c in book["chapters"]] == ["Start", "One", "Two"]
    assert book["chapters"][1]["sentences"] == ["Chapter one starts.", "It goes on.", "", "More of chapter one."]
    assert "running head" not in out and book["lang"] == "en"


def test_chapters_below_a_title_that_spans_the_book(monkeypatch):
    from read4u import sources
    outline = [[1, "Cover", 1], [1, "THE NOVEL", 2], [2, "Part One", 2], [3, "Dawn", 3], [3, "Noon", 5], [2, "Part Two", 7],
               [3, "Dusk", 8], [1, "Afterword", 9], [2, "Thanks", 10]]
    names = lambda size: [t for t, _ in sources._openings(outline, ["x" * size] * 10)]
    assert names(1000) == ["Cover", "THE NOVEL", "Afterword"]
    assert names(10000) == ["Cover", "THE NOVEL", "Part One", "Part Two", "Afterword"]
    assert names(20000) == ["Cover", "THE NOVEL", "Part One", "Dawn", "Noon", "Part Two", "Afterword"]
    assert sources._openings([], ["x"]) == []


def _novel(path, outline):
    """A PDF like those from book sites: title, copyright and contents pages, running heads, and its source on every page."""
    import pymupdf
    doc = pymupdf.open()
    def page(*lines):
        p = doc.new_page()
        for i, line in enumerate(lines):
            p.insert_text((72, 60 + 30 * i), line)
    page("THE LAMP", "A Novel", "E. Hale", "BookSite.com")
    page("Copyright © 2019 E. Hale", "All rights reserved.", "ISBN 978-3-16-148410-0")
    page("Contents", *(f"{n} ........ {p}" for n, p in (("Arrival", 1), ("The Cover", 7), ("Departure", 13))))
    page("For my mother")
    for i in range(18):
        name = ("Arrival", "The Cover", "Departure")[i // 6]
        head = name if i % 6 == 0 else "The Lamp" if i % 2 else name.upper()
        page(head, *(["2"] if i == 6 else []), f"Page text {'abcdefghijklmnopqr'[i]} is here.", str(i + 1), "BookSite.com")
    if outline:
        doc.set_toc([[1, "Title Page", 1], [1, "Copyright", 2], [1, "Contents", 3], [1, "Dedication", 4],
                     [1, "Arrival", 5], [1, "The Cover", 11], [1, "Departure", 17]])
    doc.set_metadata({"title": "The Lamp"})
    doc.save(path)


@pytest.mark.parametrize("outline", [True, False])
def test_a_book_without_what_nobody_wants_read(tmp_path, outline):
    from read4u import sources
    _novel(tmp_path / "b.pdf", outline)
    chapters = sources.book(str(tmp_path / "b.pdf"))[1]
    if outline:
        assert [c["title"] for c in chapters] == ["Dedication", "Arrival", "The Cover", "Departure"]
    lines = [l for c in chapters for l in c["text"].splitlines() if l]
    want = ["For my mother"]
    for i in range(18):
        want += {0: ["Arrival"], 6: ["The Cover", "2"], 12: ["Departure"]}.get(i, [])  # the headings stay
        want += [f"Page text {'abcdefghijklmnopqr'[i]} is here."]
    assert lines == want
    assert "All rights" in sources.read_file(str(tmp_path / "b.pdf"), "2")  # asked for by number


def test_what_is_front_matter():
    from read4u.booktext import is_front, strip_running_heads
    assert is_front("Eins\nZwei", "Inhaltsverzeichnis") and is_front("x", "Title  Page") and is_front("The Lamp\nE. Hale", "", "The Lamp")
    assert is_front("Arrival\nThe Cover\nHome\nDeparture", names=["Arrival", "The Cover", "Home", "Departure"])
    story = "She opened the lamp and looked. " * 300
    for title in ("Cover", "Copyright", "Contents", "The Lamp", "Introduction", "Prologue"):
        assert not is_front(story, title, "The Lamp")
    assert not is_front("The lamp was lit. She went on.", "", "The Lamp") and not is_front("For my mother", "Dedication", "The Lamp")
    assert strip_running_heads([f"Chapter {i}\nIt was day {w}." for i, w in enumerate("abcd", 1)])[2] == "Chapter 3\nIt was day c."
    assert strip_running_heads([f"Page {i} of 9\nIt was day {w}." for i, w in enumerate("abcd", 1)])[2] == "It was day c."


def test_extract_pdf_cover(tmp_path):
    import base64
    import pymupdf
    pdf = tmp_path / "book.pdf"
    _make_pdf(pdf, ["Just text. " * 8, "More text."])
    def extract(*args):
        return json.loads(subprocess.run([sys.executable, "-m", "read4u.cli", "extract", str(pdf), *args],
                                         capture_output=True, text=True, check=True).stdout)
    assert "cover" not in extract() and extract("--cover")["cover"] == ""  # a page of text is no cover
    with pymupdf.open(pdf) as doc:
        page = doc.new_page(0)
        page.draw_rect(page.rect, fill=(0.2, 0.1, 0.4))
        doc.set_metadata({"author": " E. Hale "})
        doc.saveIncr()
    book = extract("--cover")
    assert book["author"] == "E. Hale" and base64.b64decode(book["cover"]).startswith(b"\xff\xd8")


def test_synth_wav_header(tmp_path):
    import io
    import wave
    (tmp_path / "read4u").mkdir()
    (tmp_path / "read4u" / "config.toml").write_text('[lang.de]\nlive = "nobody"\n')  # fails if German is picked
    env = {**os.environ, "READ4U_ENGINE": "silent", "XDG_CONFIG_HOME": str(tmp_path)}
    run = lambda text, *a: subprocess.run([sys.executable, "-m", "read4u.cli", "synth", "--raw", *a], env=env,
                                          input=text.encode(), capture_output=True)
    out = run("two words\n", "--wav").stdout
    assert out[:4] == b"RIFF" and len(out) == 44 + (2 * 720 + int(0.8 * 24000)) * 2
    with wave.open(io.BytesIO(out)) as w:
        assert w.getframerate() == 24000
    german = "Das ist nicht weit.\n"
    assert run(german, "--wav").returncode != 0  # detected
    assert run(german, "--wav", "--lang", "en").returncode == run(german).returncode == 0  # not detected


def test_tray_is_windows_only():
    r = subprocess.run([sys.executable, "-m", "read4u.cli", "tray"], capture_output=True, text=True)
    assert r.returncode != 0 and "for Windows" in r.stderr
    from read4u import win  # imports everywhere; the Win32 calls only run on Windows
    assert [cmd for _, _, cmd in win.HOTKEYS] == ["sel", "clip"]


def test_narrator_pauses():
    from read4u.textprep import COMMA, HEADING, PARAGRAPH, script
    got = script("Chapter One: Arrival\nIt was cold. Was it?\nThen the\nwind came...\n\nNext day.", "en")
    assert got == [("Chapter One: Arrival", HEADING), ("It was cold.", .35), ("Was it?", .4),
                   ("Then the wind came...", PARAGRAPH), ("Next day.", PARAGRAPH)]
    assert script("a, " * 200 + "end.", "en")[0][1] == COMMA


def test_synth_chapter_title_timing():
    env = {**os.environ, "READ4U_ENGINE": "silent", "XDG_CONFIG_HOME": "/nonexistent"}
    synth = lambda *a: len(subprocess.run([sys.executable, "-m", "read4u.cli", "synth", "--raw", "--lang", "en", *a],
                                          env=env, input=b"Chapter Three\nHe left.\n", capture_output=True).stdout)
    # the text's own first line is the title: it is not read twice, and lead-in, breath and tail are added
    from read4u.cli import AFTER_TITLE, LEAD_IN, TAIL
    assert synth("--title", "Chapter three") - synth() == 2 * (sum(int(24000 * t) for t in (LEAD_IN, AFTER_TITLE, TAIL)) - int(24000 * 1.2))


def test_synth_says_when_each_sentence_starts():
    env = {**os.environ, "READ4U_ENGINE": "silent", "XDG_CONFIG_HOME": "/nonexistent"}
    run = lambda *a: subprocess.run([sys.executable, "-m", "read4u.cli", "synth", "--raw", "--lang", "en", "--title", "One", *a],
                                    env=env, input=b"He left.\nShe stayed, for \xe2\x80\x9cnow\xe2\x80\x9d.\n", capture_output=True)
    plain, timed = run(), run("--timing")
    lines = [json.loads(line) for line in timed.stderr.decode().splitlines() if line.startswith("{")]
    assert plain.stdout == timed.stdout and b'"at"' not in plain.stderr
    assert [line["text"] for line in lines] == ["One", "He left.", "She stayed, for \u201cnow\u201d."]
    from read4u.cli import AFTER_TITLE, LEAD_IN, TAIL
    assert lines[0]["at"] == LEAD_IN and lines[1]["at"] > LEAD_IN + AFTER_TITLE
    assert lines[1]["at"] < lines[2]["at"] < len(timed.stdout) / 48000 - TAIL


def test_padded_decode_keeps_the_exact_output():
    import torch
    from read4u.engines import _padded
    seen = []

    def decode(z):
        seen.append(z.shape[-1])
        return z.repeat_interleave(4, -1)
    for n in (1, 100, 128, 129):
        z = torch.rand(1, 2, n)
        assert torch.equal(_padded(decode)(z), z.repeat_interleave(4, -1))
    assert seen == [128, 128, 128, 256]


def test_switch_voice_and_device_in_the_moment(tmp_path):
    env = {**os.environ, "XDG_CONFIG_HOME": str(tmp_path), "XDG_STATE_HOME": str(tmp_path / "state")}
    r4u = lambda *a: subprocess.run([sys.executable, "-m", "read4u.cli", *a], env=env, capture_output=True, text=True)
    assert "* auto" in r4u("device").stdout
    assert r4u("device", "cpu").returncode == 0 and "* cpu" in r4u("device").stdout
    assert r4u("device", "warp").returncode != 0
    assert r4u("use", "kokoro:bf_emma").returncode == 0
    assert "* kokoro:bf_emma" in r4u("use").stdout
    assert r4u("use", "nobody").returncode != 0
    assert r4u("threads").stdout == "0\n" and r4u("quality", "fast").returncode == 0
    assert r4u("threads", "4").returncode == 0 and r4u("threads").stdout == "4\n"
    assert r4u("threads", "many").returncode != 0 and json.loads(r4u("info").stdout)["quality"] == "fast"
    from read4u import config
    text = (tmp_path / "read4u" / "config.toml").read_text()
    assert 'device = "cpu"' in text and 'live = "kokoro:bf_emma"' in text
    assert config.voice("live", config.load() | {"device": "cpu"})["device"] == "cpu"


def test_look_groups_ocr_words_into_paragraphs():
    from read4u import look
    head = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
    rows = [
        "5\t1\t1\t1\t1\t1\t10\t20\t50\t12\t95\tThe",
        "5\t1\t1\t1\t1\t2\t65\t20\t80\t12\t96\tquick",
        "5\t1\t1\t1\t1\t3\t150\t20\t40\t12\t90\tcon-",
        "5\t1\t1\t1\t2\t1\t10\t36\t90\t12\t93\ttinued",
        "4\t1\t1\t1\t2\t0\t10\t36\t90\t12\t-1\t",
        "5\t1\t2\t1\t1\t1\t300\t5\t12\t12\t91\t@",  # an icon
        "5\t1\t3\t1\t1\t1\t10\t80\t60\t14\t20\tnoise",  # too unsure
        "5\t1\t4\t1\t1\t1\t10\t100\t70\t14\t88\tHallo \"Welt\"",
    ]
    found = look.paragraphs("\n".join([head] + rows))
    assert found[1].pop("words") == [[10, 100, 70, 14, 'Hallo "Welt"', 1]] and len(found[0].pop("words")) == 4
    assert found == [
        {"x": 10, "y": 20, "w": 180, "h": 28, "text": "The quick continued"},
        {"x": 10, "y": 100, "w": 70, "h": 14, "text": 'Hallo "Welt"'},
    ]


def test_look_keeps_menus_columns_and_paragraphs_apart():
    from read4u import look
    head = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"

    def line(n, x, y, *words):  # all in one tesseract paragraph; letters 10 wide, words 20 high; None: a wide gap
        out = []
        for w in words:
            if w is None:
                x += 100
                continue
            out.append(f"5\t1\t1\t1\t{n}\t1\t{x}\t{y}\t{10 * len(w)}\t20\t95\t{w}")
            x += 10 * len(w) + 10
        return out
    texts = lambda box=None: [p["text"] for p in look.paragraphs("\n".join([head, *rows]), box)]
    rows = line(1, 0, 0, "Home") + line(2, 0, 56, "Downloads") + line(3, 0, 112, "Help")
    assert texts() == ["Home", "Downloads", "Help"]
    rows = line(1, 0, 0, "left", "words", None, "right", "words") + line(2, 0, 28, "go", "on", "here", None, "too", "go", "on")
    assert texts() == ["left words go on here", "right words too go on"]
    rows = (line(1, 0, 0, "Someone") + line(2, 0, 28, "wrote", "a", "message", "that", "wraps", "around")
            + line(3, 0, 56, "here.") + line(4, 0, 84, "Another", "paragraph", "starts", "on", "this", "line"))
    assert texts() == ["Someone", "wrote a message that wraps around here.", "Another paragraph starts on this line"]
    assert texts([0, 20, 160, 35]) == ["wrote a message"]  # a drawn box: only what is in it


@pytest.mark.skipif(not shutil.which("tesseract"), reason="needs tesseract")
def test_look_reads_only_the_drawn_box(tmp_path):
    import pymupdf
    from read4u import look
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=300)
    for x, y, text in ((40, 60, "Leave this out"), (40, 150, "Read this line"), (340, 150, "Not this one")):
        page.insert_text((x, y), text, fontsize=20)
    shot = str(tmp_path / "shot.png")
    page.get_pixmap(dpi=144).save(shot)
    found = look.ocr(shot, [60, 250, 500, 80])
    assert [p["text"] for p in found] == ["Read this line"]
    assert abs(found[0]["x"] - 80) < 10 and abs(found[0]["words"][0][1] - found[0]["y"]) < 10  # places on the whole screen
    assert look.ocr(shot, [700, 450, 300, 100]) == []


def test_watch_reads_what_is_new_in_a_game():
    from read4u.watch import News
    news, clock = News(), iter(range(1000))

    def look(*texts, times=1):
        paras = [{"x": 0, "y": 50 * i, "w": 200, "h": 30, "text": t} for i, t in enumerate(texts)]
        got = [news.look(paras, next(clock)) for _ in range(times)]
        return [t for texts, _ in got for t in texts], all(wait for texts, wait in got if texts)
    line = "Oh, how wonderful. This is my dress, exactly as I wanted it."
    assert look("Prudence", "Oh, how won", times=2)[0] == []  # still being typed
    assert look("Prudence", line, times=3) == (["Prudence", line], True)
    assert look("Prudence", line.replace("dress", "dres5"), times=3)[0] == []  # misread
    second = "Could you make it blue?"
    assert look("Prudence", second, times=3) == ([second], False)  # clicked ahead: don't finish the old line
    assert look("Prudence", second + " And with a big bow.", times=3) == (["And with a big bow."], True)
    assert look("ea", "amas", times=5)[0] == []  # scraps of the picture
    assert look("Harold", "No.", times=3)[0] == ["No.", "Harold"]
    assert look("Prudence", second, times=3)[0] == []  # back again: heard
    # a timer, a misread label, and a line that is cut in two or joined with another now and then
    got = [t for n in range(20) for t in look(f"Time left {n}:{n + 10}", "SKlP" if n % 7 > 3 else "SKIP",
                                              *([line] if n % 6 > 2 else line.split(", exactly")), times=3)[0]]
    assert got == ["Time left 0:10", "SKIP"]
    assert look("Prudence " + second, times=3)[0] == []
    look(times=130)
    assert look("Prudence", second, times=3)[0] == [second, "Prudence"]  # long gone, so it is worth hearing again


def test_an_app_can_have_its_own_setup(tmp_path):
    env = {**os.environ, "XDG_CONFIG_HOME": str(tmp_path), "XDG_STATE_HOME": str(tmp_path / "state")}
    env.pop("READ4U_APP", None)
    r4u = lambda *a, **e: subprocess.run([sys.executable, "-m", "read4u.cli", *a], env={**env, **e},
                                         capture_output=True, text=True)
    assert r4u("--app", "tympanicz", "device", "cpu").returncode == 0
    assert r4u("use", "kokoro:bf_emma", READ4U_APP="tympanicz").returncode == 0
    assert not (tmp_path / "read4u" / "config.toml").exists()  # yours stays untouched
    own = (tmp_path / "read4u" / "apps" / "tympanicz" / "config.toml").read_text()
    assert 'device = "cpu"' in own and "bf_emma" in own
    info = json.loads(r4u("--app", "tympanicz", "info").stdout)
    assert info["app"] == "tympanicz" and info["device"] == "cpu" and info["running"] is False
    assert json.loads(r4u("info").stdout)["device"] == "auto"
    assert json.loads(r4u("info", READ4U_APP="../../etc").stdout)["app"] == "etc"  # no escaping the folder


def test_themes_resolve_safely(tmp_path, monkeypatch):
    from read4u import themes
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("READ4U_APP", raising=False)
    assert themes.resolve("marathon")["radius"] == 0 and themes.resolve("nonsense")["name"] == "material"
    assert themes.resolve("follow-noctalia")["dark"] == themes.THEMES["material"]["dark"]  # nothing to follow yet
    gtk = tmp_path / "mrthn-shl" / "theme" / "gtk4.css"
    gtk.parent.mkdir(parents=True)
    gtk.write_text("@define-color window_bg_color #070A0E;\n@define-color accent_bg_color #2078DF;\n"
                   "@define-color card_bg_color @window_bg_color;\n@define-color window_fg_color #F2F2EE;\n")
    t = themes.resolve("follow-mrthn")
    assert (t["dark"]["bg"], t["dark"]["accent"], t["dark"]["text"]) == ("#070A0E", "#2078DF", "#F2F2EE")
    assert t["dark"]["card"] == "#070A0E"  # another name instead of a color
    (tmp_path / "read4u").mkdir()
    (tmp_path / "read4u" / "theme.toml").write_text(
        'radius = 6\nfont = "Inter"\n[dark]\naccent = "#FF8800"\nbg = "red; } body { x"\n')
    t = themes.resolve("custom")
    assert t["dark"]["accent"] == "#FF8800" and t["dark"]["bg"] == themes.THEMES["material"]["dark"]["bg"]
    assert t["radius"] == 6 and t["font"] == "Inter" and t["light"] == t["dark"]


def test_theme_follows_the_desktop(tmp_path, monkeypatch):
    from read4u import themes
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "niri")
    monkeypatch.delenv("QT_QPA_PLATFORMTHEME", raising=False)
    monkeypatch.setattr(themes.sys, "platform", "linux")
    settings = {}
    monkeypatch.setattr(themes, "_setting", lambda key: settings.get(key, ""))
    assert themes.resolve()["name"] == "system"  # the default
    assert themes.resolve("system")["light"] == themes.THEMES["material"]["light"]  # nothing to follow
    settings.update({"gtk-theme": "Adwaita", "accent-color": "green"})
    t = themes.resolve("system")
    assert t["dark"]["accent"] == t["light"]["accent"] == "#3A944A" and t["light"]["bg"] == "#FAFAFB"

    def write(name, text):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(text)
    scheme = "[Colors:Window]\nBackgroundNormal=239,240,241\nForegroundNormal=35,38,41\n[Colors:Selection]\nBackgroundNormal=61,174,233\n[Colors:Header][Inactive]\nBackgroundNormal=1,2,3\n"
    write("kdeglobals", scheme)
    write("qt6ct/qt6ct.conf", f"[Appearance]\ncustom_palette=true\ncolor_scheme_path={tmp_path}/my.conf\n")
    write("my.conf", "[ColorScheme]\n#a comment\nactive_colors=" + ", ".join(["#ff112233"] * 12 + ["#ffaabbcc"] * 2) + "\n")
    # two shells left their colors: the one imported last wins, as in GTK
    write("shell/new.css", "/* @define-color accent_bg_color #111111; */ @define-color accent_bg_color #7FD400;\n"
          "@define-color window_bg_color #050507;\n@define-color card_bg_color @window_bg_color;\n:root { --window-fg-color: #F2F2EE; }")
    write("gtk-4.0/old.css", "@define-color accent_bg_color #ed98c2;\n@define-color window_bg_color #29141e;")
    write("gtk-4.0/gtk.css", f'@import url("old.css");\n@import url("file://{tmp_path}/shell/new.css");\n@import "gtk.css";')
    t = themes.resolve("system")
    assert t["light"] == t["dark"] and set(t["dark"]) == set(themes.KEYS) and all(themes.HEX.fullmatch(c) for c in t["dark"].values())
    assert [t["dark"][k] for k in ("bg", "card", "text", "accent", "on")] == ["#050507", "#050507", "#F2F2EE", "#7FD400", "#000000"]
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    assert [themes.resolve("system")["dark"][k] for k in ("bg", "text", "accent")] == ["#EFF0F1", "#232629", "#3DAEE9"]
    monkeypatch.setenv("QT_QPA_PLATFORMTHEME", "qt6ct")
    assert [themes.resolve("system")["dark"][k] for k in ("bg", "accent")] == ["#112233", "#aabbcc"]
    monkeypatch.setattr(themes.sys, "platform", "win32")
    assert themes.resolve("system")["light"] == themes.THEMES["material"]["light"]  # light or dark with Windows


def test_stretch_changes_the_tempo_not_the_pitch():
    import numpy as np
    from read4u.engines import stretch
    rate = 24000
    t = np.arange(rate * 2) / rate
    tone = (np.sin(2 * np.pi * 180 * t) * .5).astype(np.float32)
    for speed in (.5, .8, 1.7, 3):
        out = stretch(tone, speed, rate)
        assert abs(len(out) - len(tone) / speed) < 2
        mid = out[len(out) // 4:-len(out) // 4]
        peak = np.argmax(np.abs(np.fft.rfft(mid * np.hanning(len(mid))))) * rate / len(mid)
        assert abs(peak - 180) < 3
        assert .3 < np.sqrt(np.mean(mid ** 2)) < .4  # no holes, no doubling (a 0.5 sine has 0.354)
    assert len(stretch(tone[:100], 2, rate)) == 100


def test_a_voice_can_be_adjusted():
    import numpy as np
    from read4u import engines

    class Tone(engines.SilentEngine):
        def synth(self, sentence):
            self.words = [(1.0, 4)]
            return (np.sin(2 * np.pi * 180 * np.arange(self.rate * 2) / self.rate) * .5).astype(np.float32)

    def said(**tune):
        engine = Tone()
        engine.tune = tune
        audio, words = engines.speak(engine, "One two")
        mid = audio[len(audio) // 4:-len(audio) // 4]
        hz = np.argmax(np.abs(np.fft.rfft(mid * np.hanning(len(mid))))) * engine.rate / len(mid)
        return len(audio) / engine.rate, hz, np.abs(mid).max(), words[0][0]
    loud = said()[2]
    for tune, expected in [({}, (2, 180, loud, 1)), ({"pitch": 6}, (2, 254.6, loud, 1)), ({"pitch": -5}, (2, 134.8, loud, 1)),
                           ({"speed": .8, "pitch": 2}, (2.5, 202, loud, 1.25)), ({"volume": .5}, (2, 180, loud / 2, 1)),
                           ({"volume": 3}, (2, 180, loud * 3, 1))]:
        assert said(**tune) == pytest.approx(expected, rel=.02), tune


def test_voices_are_equally_loud_and_never_distort():
    import numpy as np
    from read4u import engines
    wave = np.sin(np.arange(24000) / 20).astype(np.float32)
    assert np.abs(engines.even(wave * .02)).max() == pytest.approx(np.abs(engines.even(wave * .9)).max(), rel=.01)
    click = wave * .02
    click[100] = .9
    assert np.abs(engines.even(click)).max() <= .701
    assert not engines.even(np.zeros(50, np.float32)).any() and len(engines.even(np.zeros(0, np.float32))) == 0
    low, high = (np.sin(2 * np.pi * hz * np.arange(24000) / 24000).astype(np.float32) for hz in (60, 9000))
    assert np.abs(engines.tone(low, 24000, 6, -12)).max() == pytest.approx(1.95, rel=.05)
    assert np.abs(engines.tone(high, 24000, 6, -12)).max() == pytest.approx(.28, rel=.05)


def test_settings_only_some_voices_have(setup_page):
    from read4u import config, engines
    call, home = setup_page
    tune = lambda label, **t: call("/api/tune", {"label": label, "tune": t})[0]
    assert tune("kokoro:af_nicole", mix_with="af_bella", mix=.5) == 200
    assert config.voice("kokoro:af_nicole")["tune"] == {"mix_with": "af_bella", "mix": .5}
    assert tune("kokoro:af_nicole", mix_with="../x") == tune("kokoro:af_nicole", temp=.5) == 400
    assert tune("voxcpm", steps=12, seed=7) == 200
    assert "exaggeration" in config.settings("chatterbox:multilingual", config.load())
    assert "exaggeration" not in config.settings("chatterbox:turbo", config.load())
    assert call("/api/reading", {"advanced": True})[0] == 200 and json.loads(call("/api/state")[1])["advanced"]

    class Pipe:
        def load_voice(self, name):
            return {"af_nicole": 1.0, "af_bella": 3.0}[name]
    engine = object.__new__(engines.KokoroEngine)
    engine.pipe, engine.voice = Pipe(), "af_nicole"
    assert engine.mixed() == "af_nicole"
    engine.tune = {"mix_with": "af_bella", "mix": .25}
    assert engine.mixed() == 1.5


def test_adjusting_a_voice_in_the_window(setup_page, monkeypatch):
    from read4u import cli, config, daemon, ui
    call, home = setup_page
    length = lambda label="kokoro:bf_emma", text="One two. Three four.": len(call("/api/preview", {"label": label, "lang": "en", "text": text})[1])
    before = length()
    assert call("/api/tune", {"label": "kokoro:bf_emma", "tune": {"speed": 1, "pitch": -2, "pause": 3, "volume": 1}})[0] == 200
    assert config.voice("kokoro:bf_emma")["tune"] == {"pitch": -2, "pause": 3}
    assert "tune" not in config.voice("kokoro:bf_isabella")
    assert json.loads(call("/api/state")[1])["tune"] == {"kokoro:bf_emma": {"pitch": -2, "pause": 3}}
    assert length() > before
    assert call("/api/preview", {"label": "kokoro:bf_emma", "lang": "en", "text": ""})[1][:4] == b"RIFF"  # not the recording
    for bad in ({"pitch": 7}, {"pitch": True}, {"reverb": 1}, {"speed": "fast"}):
        assert call("/api/tune", {"label": "kokoro:bf_emma", "tune": bad})[0] == 400
    assert call("/api/tune", {"label": "nobody", "tune": {}})[0] == 400

    # the standard voice is one of the presets, and a loaded voice changes without loading again
    monkeypatch.setenv("READ4U_NO_AUDIO", "1")
    speaker = daemon.Speaker()
    engine = speaker.engine("en")
    call("/api/tune", {"label": "kokoro:af_heart", "tune": {"pause": 2}})
    speaker.retune()
    assert speaker.engine("en") is engine and engine.tune == {"pause": 2}
    call("/api/tune", {"label": "kokoro:af_heart", "tune": {"pause": 1}})
    speaker.retune()
    assert engine.tune == {}
    call("/api/tune", {"label": "kokoro:bf_emma", "tune": {}})
    assert config.load()["tune"] == {} and length() == before

    config.path().write_text('[tune.kokoro]\npitch = 1\n[tune."kokoro:af_heart"]\npitch = 99\nvolume = "loud"\nspeed = 1.5\n')
    assert config.voice("live")["tune"] == {"speed": 1.5}  # written by hand, with mistakes


def _wait(check, seconds=5):
    end = time.time() + seconds
    while time.time() < end:
        if check(request("status")):
            return True
        time.sleep(0.02)
    return False


def test_skip_back_pause_and_speed(running_daemon):
    long = " ".join(f"Number {i} " + "word " * 40 + "ends." for i in range(6))  # about 1.7 s each
    request("say", text=long, title="Notes")
    assert request("status")["title"] == "Notes"
    request("next")
    request("next")
    assert _wait(lambda s: s["i"] == 2 and s["current"].startswith("Number 2"))
    request("back")
    assert _wait(lambda s: s["i"] == 1 and s["current"].startswith("Number 1"))
    request("pause")
    assert request("status")["paused"]
    request("next")  # moves, and stays paused
    assert request("status")["paused"] and request("status")["i"] == 2
    time.sleep(2.2)
    assert request("status")["i"] == 2
    request("resume")
    assert not request("status")["paused"]
    request("speed", speed=9)
    assert request("status")["speed"] == 4 and request("status")["i"] == 2
    for _ in range(9):
        request("next")
    assert _wait(lambda s: not s["speaking"] and s["current"] == "")
    request("back")  # nothing to skip: harmless
    assert not request("status")["speaking"]


def test_speed_command_is_kept(tmp_path):
    env = {**os.environ, "XDG_CONFIG_HOME": str(tmp_path), "XDG_STATE_HOME": str(tmp_path / "state")}
    r4u = lambda *a: subprocess.run([sys.executable, "-m", "read4u.cli", "speed", *a], env=env, capture_output=True, text=True)
    assert r4u().stdout == "1\n"
    assert r4u("1.5").returncode == r4u("+").returncode == 0 and r4u().stdout == "1.6\n"
    assert r4u("99").returncode == 0 and r4u().stdout == "4\n"
    assert r4u("fast").returncode != 0
    assert not (tmp_path / "state").exists()  # does not start the daemon


def test_reading_a_pdf_leaves_out_running_heads(tmp_path):
    from read4u import sources
    pdf = tmp_path / "book.pdf"
    _make_pdf(pdf, ["First page text.", "Second page text.", "Third page text.", "Fourth page text."])
    text = sources.read_file(str(pdf))
    assert "running head" not in text and sentences(text) == [f"{n} page text." for n in ("First", "Second", "Third", "Fourth")]
    assert sentences(sources.read_file(str(pdf), "2-3")) == ["Second page text.", "Third page text."]
    assert sentences(sources.read_file(str(pdf), "4")) == ["Fourth page text."]


@pytest.mark.skipif(not __import__("shutil").which("dbus-run-session"), reason="needs dbus")
def test_media_keys(tmp_path):
    import shutil
    script = '''
import time, subprocess, sys
from read4u import cli
call = lambda *a: subprocess.run(["dbus-send", "--session", "--print-reply", "--dest=org.mpris.MediaPlayer2.read4u",
    "/org/mpris/MediaPlayer2", *a], capture_output=True, text=True).stdout
get = lambda p: call("org.freedesktop.DBus.Properties.Get", "string:org.mpris.MediaPlayer2.Player", "string:" + p)
cli.request("status")
cli.request("say", text=("word " * 60 + "end. ") * 5, title="Notes")
for _ in range(50):
    if "Playing" in get("PlaybackStatus"): break
    time.sleep(.1)
assert "Notes" in get("Metadata")
call("org.mpris.MediaPlayer2.Player.PlayPause")
assert cli.request("status")["paused"] and "Paused" in get("PlaybackStatus")
call("org.mpris.MediaPlayer2.Player.Next")
assert cli.request("status")["i"] == 1
call("org.mpris.MediaPlayer2.Player.Stop")
assert not cli.request("status")["speaking"]
cli.request("quit")
print("fine")
'''
    env = {**os.environ, "XDG_STATE_HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path),
           "READ4U_ENGINE": "silent", "READ4U_NO_AUDIO": "1"}
    r = subprocess.run(["dbus-run-session", "--", sys.executable, "-c", script], env=env, capture_output=True, text=True, timeout=30)
    assert r.stdout.endswith("fine\n"), r.stdout + r.stderr


def test_watch_goes_on_while_another_monitor_is_used(tmp_path, monkeypatch):
    from read4u.watch import _windows
    windows = [{"id": 1, "is_focused": False}, {"id": 2, "is_focused": True}, {"id": 3, "is_focused": False}]
    spaces = [{"is_active": True, "active_window_id": 1}, {"is_active": True, "active_window_id": 2},
              {"is_active": False, "active_window_id": 3}]
    niri = tmp_path / "niri"
    niri.write_text(f"#!/bin/sh\n[ $3 = windows ] && echo '{json.dumps(windows)}' || echo '{json.dumps(spaces)}'\n")
    niri.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=os.pathsep)
    assert _windows() == (2, {1: True, 2: True, 3: False})


def test_look_finds_spoken_words_on_the_screen():
    from read4u import look
    para = lambda n, *words: {"words": [[10 * i, 20 * line, 8, 12, w, line] for i, (w, line) in enumerate(words)]}
    paras = [para(0, ("See", 1), ("e.g.", 1), ("con-", 1), ("tinued", 2), ("text.", 2), ("Bye.", 2)), para(1, ("Next", 1), ("one.", 1))]
    got = look.locate(["See for example continued text.", "Bye.", "Next one."], paras)
    assert [s["para"] for s in got] == [0, 0, 1]
    assert [len(s["words"]) for s in got] == [5, 1, 2]
    assert got[0]["words"][0] == [0, 20, 8, 12] and got[0]["words"][4] == [40, 40, 8, 12]
    assert got[0]["lines"] == [[0, 20, 28, 12], [30, 40, 18, 12]]
    assert got[2]["lines"] == [[0, 20, 18, 12]]
    assert look.locate(["Extra."], [{"words": []}]) == []


def test_follow_reports_each_word(running_daemon):
    from read4u.cli import follow
    request("say", text="one two three four five six seven eight nine ten " * 4 + "end.")
    seen = [s["word"] for s in follow() if s.get("speaking") and s["word"] is not None]
    assert seen == sorted(seen) and len(set(seen)) > 8 and seen[-1] == 40


def test_reading_settings_are_checked(setup_page):
    from read4u import config
    call, home = setup_page
    assert call("/api/reading", {"speed": 1.5, "caption": False, "font": "OpenDyslexic", "text_size": 30})[0] == 200
    cfg = config.load()
    assert (cfg["speed"], cfg["caption"], cfg["font"], cfg["text_size"]) == (1.5, False, "OpenDyslexic", 30)
    for bad in ({"speed": 9}, {"speed": True}, {"font": "x; }"}, {"live": "nobody"}, {"text_size": 500}):
        assert call("/api/reading", bad)[0] == 400
    assert json.loads(call("/api/state")[1])["font"] == "OpenDyslexic"


def _make_epub(path, drm=False):
    import zipfile
    page = lambda body: f"<html><head><title>x</title><style>p{{}}</style></head><body>{body}</body></html>"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("META-INF/container.xml", '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="OEBPS/book.opf"/></rootfiles></container>')
        items = "".join(f'<item id="c{i}" href="text/c%20{i}.xhtml" media-type="application/xhtml+xml"/>' for i in (1, 2, 3))
        z.writestr("OEBPS/book.opf", '<package xmlns="http://www.idpf.org/2007/opf"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                   f'<dc:title>Two Tales</dc:title></metadata><manifest>{items}<item id="nav" href="nav.xhtml" properties="nav" '
                   'media-type="application/xhtml+xml"/></manifest><spine><itemref idref="nav"/>'
                   '<itemref idref="c1"/><itemref idref="c2"/><itemref idref="c3"/></spine></package>')
        z.writestr("OEBPS/nav.xhtml", page('<nav><a href="text/c%201.xhtml#top">The <b>First</b></a><a href="text/c%203.xhtml">The Second</a></nav>'))
        z.writestr("OEBPS/text/c 1.xhtml", page('<h1>The First</h1><p>It be<em>gan</em>.<sup>1</sup></p><script>no()</script><p>Then <br/>more.</p>'))
        z.writestr("OEBPS/text/c 2.xhtml", page("<p>It went on.</p>"))
        z.writestr("OEBPS/text/c 3.xhtml", page("<h1>The Second</h1><p>The end &amp; all.</p>"))
        if drm:
            z.writestr("META-INF/rights.xml", "<rights/>")


def test_epub_without_front_matter(tmp_path):
    import zipfile
    from read4u import sources
    files = {"title": "<h1>Two Tales</h1><p>E. Hale</p>", "rights": "<p>© 2019 E. Hale</p><p>All rights reserved.</p>",
             "toc": "<p>The First</p><p>The Second</p>", "one": "<h1>The First</h1><p>It began.</p><p>www.booksite.com</p>",
             "two": "<h1>The Second</h1><p>The end.</p><p>www.booksite.com</p>"}
    names = {"title": "Title Page", "toc": "Contents", "one": "The First", "two": "The Second"}
    with zipfile.ZipFile(tmp_path / "b.epub", "w") as z:
        z.writestr("META-INF/container.xml", '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="b.opf"/></rootfiles></container>')
        z.writestr("b.opf", '<package xmlns="http://www.idpf.org/2007/opf"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Two Tales</dc:title></metadata><manifest>'
                   + "".join(f'<item id="{f}" href="{f}.xhtml" media-type="application/xhtml+xml"/>' for f in files)
                   + '<item id="nav" href="nav.xhtml" properties="nav"/></manifest><spine>' + "".join(f'<itemref idref="{f}"/>' for f in files) + "</spine></package>")
        z.writestr("nav.xhtml", "<nav>" + "".join(f'<a href="{f}.xhtml">{n}</a>' for f, n in names.items()) + "</nav>")
        for f, body in files.items():
            z.writestr(f"{f}.xhtml", f"<html><body>{body}</body></html>")
    assert sources.book(str(tmp_path / "b.epub"))[1] == [{"title": "The First", "text": "The First\n\nIt began."},
                                                        {"title": "The Second", "text": "The Second\n\nThe end."}]


def test_epub_chapters(tmp_path):
    from read4u import sources
    _make_epub(tmp_path / "b.epub")
    title, chapters = sources.book(str(tmp_path / "b.epub"))
    assert title == "Two Tales" and [c["title"] for c in chapters] == ["The First", "The Second"]
    assert sentences(chapters[0]["text"]) == ["The First", "It began.", "Then more.", "It went on."]
    assert sentences(chapters[1]["text"]) == ["The Second", "The end & all."]
    _make_epub(tmp_path / "locked.epub", drm=True)
    with pytest.raises(SystemExit, match="DRM"):
        sources.book(str(tmp_path / "locked.epub"))
    (tmp_path / "bad.epub").write_text("nope")
    with pytest.raises(SystemExit):
        sources.book(str(tmp_path / "bad.epub"))


def test_word_file(tmp_path):
    import zipfile
    from read4u import sources
    p = lambda text, style="": f'<w:p><w:pPr>{style and f"""<w:pStyle w:val="{style}"/>"""}</w:pPr><w:r><w:t>{text[:3]}</w:t></w:r><w:r><w:t>{text[3:]}</w:t></w:r></w:p>'
    with zipfile.ZipFile(tmp_path / "a.docx", "w") as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
                   + p("Before it.") + p("Teil Eins", "berschrift1") + p("Hello there.") + p("Bye.") + "</w:body></w:document>")
    title, chapters = sources.book(str(tmp_path / "a.docx"))
    assert title == "a" and [c["title"] for c in chapters] == ["Start", "Teil Eins"]
    assert sentences(chapters[1]["text"]) == ["Hello there.", "Bye."]
    (tmp_path / "x.bin").write_bytes(b"\0\1\2")
    with pytest.raises(SystemExit, match="can't read .bin"):
        sources.book(str(tmp_path / "x.bin"))


def test_web_page_without_its_menus(tmp_path):
    import http.server
    import threading
    from read4u import sources
    body = " ".join(["The lamp had burned for forty years and nobody thought it would ever stop."] * 6)
    page = (f"<html><head><title>The Lamp</title></head><body><nav><a href='/'>Home</a><a href='/x'>Subscribe now</a></nav>"
            f"<article><h1>The Lamp</h1><p>{body}</p><p>{body}</p></article><footer>Cookie settings</footer></body></html>").encode()

    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200 if self.path == "/a" else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(page)

        def log_message(self, *_):
            pass
    server = http.server.HTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    os.environ["no_proxy"] = "127.0.0.1"
    title, [chapter] = sources.book(base + "/a")
    assert title == "The Lamp" and "forty years" in chapter["text"]
    assert "Subscribe" not in chapter["text"] and "Cookie" not in chapter["text"]
    with pytest.raises(SystemExit, match="can't open"):
        sources.book(base + "/missing")
    server.shutdown()


@pytest.mark.skipif(not __import__("shutil").which("tesseract"), reason="needs tesseract")
def test_scanned_pdf(tmp_path, monkeypatch):
    import pymupdf
    from read4u import documents, sources
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    plain, scan = pymupdf.open(), pymupdf.open()
    for text in ("The first page was scanned.", "The second page as well."):
        plain.new_page().insert_text((72, 100), text, fontsize=20)
        scan.new_page().insert_image(plain[-1].rect, pixmap=plain[-1].get_pixmap(dpi=150))
    scan.save(tmp_path / "scan.pdf")
    want = ["The first page was scanned.", "The second page as well."]
    assert sentences(sources.read_file(str(tmp_path / "scan.pdf"))) == want
    monkeypatch.setattr(documents.subprocess, "run", None)  # the second time it is known
    assert sentences(sources.read_file(str(tmp_path / "scan.pdf"))) == want
    assert sentences(sources.read_file(str(tmp_path / "scan.pdf"), "2")) == want[1:]
    with pytest.raises(SystemExit, match="2 pages"):
        sources.read_file(str(tmp_path / "scan.pdf"), "7")


def test_leaving_things_out():
    text = ("It works [12], as shown (Smith, 2020; Lee et al., 2021, p. 4). See https://example.org/a(b)?q=x. "
            "The rest (all of it) stays (in May 2020 too) [3, 5-7].")
    assert sentences(text, "en")[-2:] == ["See https://example.org/a(b)?q=x.",
                                      "The rest (all of it) stays (in May 2020 too) [3, 5-7]."]
    assert " ".join(sentences(text, "en", ("citations", "urls"))) == "It works, as shown. See. The rest (all of it) stays (in May 2020 too)."
    assert " ".join(sentences(text, "en", ("urls", "brackets"))) == "It works, as shown. See. The rest stays."


def test_goes_on_where_it_stopped(running_daemon, tmp_path):
    from read4u import cli
    book = tmp_path / "notes.txt"
    lines = [f"Line number {i} " + "word " * 30 + "end." for i in range(20)]
    book.write_text("\n\n".join(lines))
    say = lambda **kw: request("say", **cli.source(str(book)), **kw)
    assert say()["from"] == 0
    for _ in range(7):
        request("next")
    assert _wait(lambda s: s["i"] == 7 and s["title"] == "notes")
    time.sleep(.3)
    request("stop")
    assert say()["from"] == 7
    request("stop")
    book.write_text("\n\n".join(["Something new.", "And more."] + lines))
    assert say()["from"] == 9  # the same sentence, now further down
    request("stop")
    assert say(start_over=True)["from"] == 0
    for _ in range(25):
        request("next")
    assert not request("status")["speaking"] and say()["from"] == 0  # read to the end: starts over
    kept = tmp_path / "read4u" / "places.json"
    assert kept.stat().st_mode & 0o777 == 0o600 and "Line number" not in kept.read_text()


def test_queue(running_daemon):
    request("say", text="First one. " + "word " * 100)
    assert request("say", text="Second one. " * 3, queue=True)["queued"] == 1
    assert request("say", text="Third.", title="The Third", queue=True)["queued"] == 2
    assert request("status")["queue"] == ["Second one.", "The Third"]
    request("queue", what="next")
    assert request("status")["current"].startswith("Second") and request("status")["queue"] == ["The Third"]
    assert _wait(lambda s: s["title"] == "The Third") and _wait(lambda s: not s["speaking"])
    assert "queued" not in request("say", text="word " * 100, queue=True)  # nothing was being read
    request("say", text="Later.", queue=True)
    request("stop")
    assert request("status")["queue"] == [] and not request("status")["speaking"]


def test_save_as_audio(tmp_path):
    import soundfile
    env = {**os.environ, "READ4U_ENGINE": "silent", "XDG_CONFIG_HOME": str(tmp_path), "XDG_STATE_HOME": str(tmp_path)}
    r4u = lambda *a: subprocess.run([sys.executable, "-m", "read4u.cli", "save", *a], env=env, capture_output=True, text=True)
    _make_epub(tmp_path / "b.epub")
    for kind in ("mp3", "ogg", "opus", "flac", "wav"):
        out = tmp_path / f"b.{kind}"
        assert r4u(str(tmp_path / "b.epub"), str(out)).returncode == 0
        assert 10 < soundfile.info(str(out)).duration < 14  # two chapters: 2 x (0.75 + 1.6 + 2) of silence and more
    assert soundfile.SoundFile(str(tmp_path / "b.mp3")).title == "Two Tales"
    assert "already there" in r4u("Hello.", str(tmp_path / "b.mp3")).stderr
    assert r4u("Hello.", str(tmp_path / "b.mp3"), "--force").returncode == 0
    assert r4u("Hello.", str(tmp_path / "b.doc")).returncode != 0
    assert r4u("Hello.", str(tmp_path / "c.mp3"), "--voice", "nobody").returncode != 0
    assert not list(tmp_path.glob("*.part")) and not list(tmp_path.glob(".*.part")) and not (tmp_path / "c.mp3").exists()


def test_setup_page_saves_audio(setup_page, tmp_path, monkeypatch):
    import base64
    from pathlib import Path
    from read4u import ui
    call, _ = setup_page
    monkeypatch.setattr(ui, "music", lambda: tmp_path / "Music")

    def save(**req):
        status, body = call("/api/save", req)
        for _ in range(100):
            job = json.loads(call("/api/job")[1])
            if not job.get("running"):
                break
            time.sleep(.05)
        return status, job
    data = base64.b64encode(b"Hello there.").decode()
    status, job = save(name="../../My notes.txt", data=data)
    assert status == 200 and "error" not in job and Path(job["path"]) == tmp_path / "Music" / "Read4U" / "My notes.mp3"
    assert Path(job["path"]).stat().st_size > 100
    assert save(name="My notes.txt", data=data)[1]["path"].endswith("My notes (2).mp3")
    assert save(text="Hi: you/there!")[1]["path"].endswith("Hi youthere.mp3")
    assert save(name="a.exe", data=data)[0] == save(text=" ")[0] == save(text="Hi.", voice="nobody")[0] == 400


def _killed_after_some(cmd, env, folder, **kw):
    proc = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
    for _ in range(600):
        if len(list(folder.glob("read4u/unfinished/*/*.flac"))) > 20:
            break
        time.sleep(.05)
    assert proc.poll() is None
    proc.kill()  # like a power cut: nothing gets to clean up
    proc.wait()
    return len(list(folder.glob("read4u/unfinished/*/*.flac")))


def test_a_book_goes_on_after_a_power_cut(tmp_path):
    env = {**os.environ, "READ4U_ENGINE": "silent", "XDG_CONFIG_HOME": str(tmp_path), "XDG_STATE_HOME": str(tmp_path)}
    r4u = [sys.executable, "-m", "read4u.cli"]
    text = tmp_path / "long.txt"
    text.write_text(" ".join(f"This is sentence number {i} of the book." for i in range(1000)))
    save = [*r4u, "save", str(text), str(tmp_path / "a.wav")]
    done = _killed_after_some(save, env, tmp_path)
    first = next(tmp_path.glob("read4u/unfinished/*/0-*.flac"))
    first.write_bytes(first.read_bytes()[:20])  # a damaged one is made again
    assert not (tmp_path / "a.wav").exists()
    again = subprocess.run(save, env=env, capture_output=True, text=True)
    assert again.returncode == 0 and f"Going on: {done} sentences" in again.stderr
    assert not list(tmp_path.glob("read4u/unfinished/*"))
    whole = tmp_path / "b.wav"
    assert subprocess.run([*save[:-1], str(whole)], env=env).returncode == 0
    assert whole.read_bytes() == (tmp_path / "a.wav").read_bytes()

    synth = [*r4u, "synth", "--raw", "--wav", "--title", "One"]  # what Tympanicz calls for a chapter
    with open(text) as f:
        assert _killed_after_some(synth, env, tmp_path, stdin=f) > 20
    with open(text) as f:
        got = subprocess.run(synth, env=env, stdin=f, capture_output=True).stdout
    with open(text) as f:
        assert got == subprocess.run(synth, env=env, stdin=f, capture_output=True).stdout and len(got) > 1e5
    assert not list(tmp_path.glob("read4u/unfinished/*"))


def test_kept_sentences_are_only_used_when_they_fit(tmp_path, monkeypatch):
    from read4u import engines, unfinished
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    engine, said = engines.SilentEngine(), []
    synth = engine.synth
    engine.synth = lambda s: said.append(s) or synth(s)
    voice, lines = {"engine": "silent"}, [("Hello niri.", 1.0)]
    book = unfinished.Book.of(voice, lines)
    book.say(engine, 0, "Hello niri.")
    assert unfinished.Book.of({**voice, "device": "cpu"}, lines).folder == book.folder
    assert unfinished.Book.of({**voice, "tune": {"speed": 1.2}}, lines).folder != book.folder
    book.say(engine, 0, "Hello niri.")
    assert said == ["Hello niri."]
    (tmp_path / "read4u" / "config.toml").write_text('[say]\nniri = "neary"\n')
    book.say(engine, 0, "Hello niri.")
    assert said == ["Hello niri.", "Hello neary."]
    os.utime(book.folder, (0, 0))  # a chapter nobody came back for
    unfinished.Book.of(voice, [("New.", 1.0)])
    assert not book.folder.exists()


def test_setup_page_stops_and_goes_on(setup_page, tmp_path, monkeypatch):
    from read4u import engines, ui
    call, _ = setup_page
    monkeypatch.setattr(ui, "music", lambda: tmp_path / "Music")
    synth, said = engines.SilentEngine.synth, []
    monkeypatch.setattr(engines.SilentEngine, "synth", lambda self, s: time.sleep(.02) or said.append(s) or synth(self, s))

    alive, load = weakref.WeakSet(), engines.load
    monkeypatch.setattr(engines, "load", lambda *a, **kw: (e := load(*a, **kw), alive.add(e))[0])
    freed, free = [], engines.free
    monkeypatch.setattr(engines, "free", lambda: free() or freed.append(len(alive)))

    def job(until=lambda j: not j["running"]):
        for _ in range(500):
            if until(j := json.loads(call("/api/job")[1])):
                return j
            time.sleep(.02)
        raise AssertionError(j)
    unfinished = lambda: json.loads(call("/api/unfinished")[1])["unfinished"]
    text = " ".join(f"This is sentence number {i} of the book." for i in range(60))
    assert call("/api/save", {"text": text})[0] == 200
    job(lambda j: j["done"] > 5)
    assert unfinished() == []  # it is being made right now
    call("/api/save", {"stop": True})
    assert job()["stopped"] and freed == [0]  # the graphics card is free again
    assert not list((tmp_path / "Music" / "Read4U").iterdir())
    [book] = unfinished()
    assert 5 < book["done"] < 60 == book["total"] and book["title"].startswith("This is sentence")
    assert call("/api/save", {"go_on": book["id"]})[0] == 200
    end = job()
    assert "stopped" not in end and "error" not in end and os.path.getsize(end["path"]) > 100
    assert unfinished() == [] and len(said) == 60  # none was spoken twice

    call("/api/save", {"text": text})
    call("/api/save", {"stop": True})
    job()
    [book] = unfinished()
    assert call("/api/save", {"remove": "../" + book["id"]})[0] == 400
    assert call("/api/save", {"remove": book["id"]})[0] == 200 and unfinished() == []


def test_flatpak_saves_without_a_music_folder(tmp_path, monkeypatch):
    from read4u import parts, ui
    monkeypatch.setattr(ui.shutil, "which", lambda name: None)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    assert ui.music() == tmp_path / "Music"
    monkeypatch.setattr(parts, "FLATPAK", True)
    assert ui.music() == tmp_path / "data"
    (tmp_path / "Music").mkdir()
    assert ui.music() == tmp_path / "Music"


def test_tells_languages_apart():
    from read4u.textprep import language
    for lang, text in {
        "es": "El sol salió por la mañana y los niños corrieron hacia la playa. ¿Quién llegó primero?",
        "fr": "Le soleil s'est levé ce matin et les enfants ont couru vers la plage. Qui est arrivé le premier ?",
        "it": "Il sole è sorto questa mattina e i bambini sono corsi verso la spiaggia. Chi è arrivato per primo?",
        "pt": "O sol nasceu hoje de manhã e as crianças correram para a praia. Quem não chegou primeiro?",
        "hi": "आज सुबह सूरज निकला और बच्चे समुद्र तट की ओर दौड़े।",
        "ja": "今朝、太陽が昇り、子供たちは浜辺へ走りました。", "zh": "今天早上太阳升起，孩子们跑向海滩。",
    }.items():
        assert language(text) == lang
    for text in ("Do a barrel roll as a team", "Pack the jalapeño, no more", "import os; del x, e.g. example.com", "Los Angeles", "42",
                 "The word 你好 means hello and is easy to say."):
        assert language(text) == "en", text


def test_sentences_in_other_languages():
    assert sentences("El Sr. García llegó. ¿Quién es? ¡Él! Ángel lo sabe.", "es") == [
        "El Señor García llegó.", "¿Quién es?", "¡Él!", "Ángel lo sabe."]
    assert sentences("今天很好。我们去\n北京吧！你来吗？", "zh") == ["今天很好。", "我们去北京吧！", "你来吗？"]
    assert sentences("वह आया। फिर गया।", "hi") == ["वह आया।", "फिर गया।"]
    parts = sentences("今天我们在北京见了很多人，" * 20, "zh")
    assert max(map(len, parts)) <= 110 and all(p.endswith("，") for p in parts)


def test_words_said_your_way(tmp_path, monkeypatch):
    from read4u import cli, config, engines
    from read4u.textprep import came_from, respell
    said, pieces = respell("Niri and US, us.", {"niri": "nee ree", "US": "you ess"})
    assert said == "nee ree and you ess, us."
    assert [came_from(said.index(w), pieces) for w in ("nee", "ree", "and", "ess", "us.")] == [0, 0, 5, 9, 13]
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    cli.main(["pronounce", "niri", "nee", "ree"])
    assert config.sayings() == {"niri": "nee ree"}
    audio, words = engines.speak(engines.SilentEngine(), "Use niri now")
    assert len(audio) == 4 * 720 and [at for _, at in words] == [0, 4, 4, 9]  # both halves mark the word on the page
    cli.main(["pronounce", "niri", "--remove"])
    assert config.sayings() == {}
    for bad in (["pronounce", "?!", "what"], ["pronounce", "nobody", "--remove"]):
        with pytest.raises(SystemExit):
            cli.main(bad)


def test_sleep_timer(running_daemon):
    book = [{"title": t, "text": "One two three. Four five six."} for t in ("First", "Second")]
    request("say", chapters=book)
    request("sleep", after="end")
    assert request("status")["sleep"] == "end"
    assert _wait(lambda s: s["paused"])
    st = request("status")
    assert st["i"] == 3 and st["current"] == "Second" and st["sleep"] is None
    request("resume")
    assert _wait(lambda s: not s["speaking"], 5)
    request("say", text="One two three. " * 9)
    request("sleep", after="0.002")
    assert request("status")["sleep"] == 1
    assert _wait(lambda s: s["paused"]) and 0 < request("status")["i"] < 8
    request("sleep", after="30")
    request("sleep", after="off")
    assert request("status")["sleep"] is None


def test_voices_for_more_languages(setup_page):
    from read4u import config
    call, _ = setup_page
    st = json.loads(call("/api/state")[1])
    assert st["profiles"]["es"] == {"live": "kokoro:ef_dora", "studio": "kokoro:ef_dora"}
    assert config.voice("live", lang="ja")["voice"] == "jf_alpha"
    assert call("/api/profiles", {"profiles": {"es": {"live": "kokoro:em_alex"}}})[0] == 200
    assert config.voice("live", lang="es")["voice"] == "em_alex"
    assert call("/api/profiles", {"profiles": {"fr": {"live": "kokoro:em_alex"}}})[0] == 400  # a Spanish voice
    assert call("/api/say", {"word": "niri", "spoken": "neary"})[0] == 200
    assert json.loads(call("/api/state")[1])["say"] == {"niri": "neary"}


def test_orca_module_speaks_the_protocol(tmp_path):
    env = {**os.environ, "XDG_STATE_HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path), "READ4U_ENGINE": "silent", "READ4U_NO_AUDIO": "1"}
    p = subprocess.Popen([sys.executable, "-m", "read4u.cli", "orca", "module"], env=env, text=True,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def send(text, until):
        p.stdin.write(text + "\n")
        p.stdin.flush()
        got = []
        while not got or not got[-1].startswith(until):
            line = p.stdout.readline()
            assert line, got
            got.append(line.rstrip("\n"))
        return got
    assert send("INIT", "299 ")[-1] == "299 OK LOADED SUCCESSFULLY"
    send("AUDIO\naudio_output_method=pulse\n.", "203 OK AUDIO")
    send("LOGLEVEL\nlog_level=3\n.", "203 OK LOGLEVEL")
    assert "200-kokoro:ef_dora\tes-ES\tnone" in send("LIST VOICES", "200 OK VOICE")
    assert send("SET\nrate=0\nvolume=100\nlanguage=en-US\nsynthesis_voice=NULL\n.", "203 OK SETTINGS")
    said = send('SPEAK\n<speak>One &amp; two. <mark name="a"/>Three.<mark name="b"/></speak>\n.', "702")
    assert said == ["202 OK RECEIVING MESSAGE", "200 OK SPEAKING", "701 BEGIN", "700-a", "700 INDEX MARK", "700-b", "700 INDEX MARK", "702 END"]
    assert send("CHAR\n,\n.", "70")[-1] == "701 BEGIN" and send("", "702")
    send("SPEAK\n" + "One two three four. " * 50 + "\n.", "701")
    assert send("STOP", "703") == ["703 STOP"]
    send("SPEAK\n" + "One two three four. " * 50 + "\n.", "701")
    assert send("PAUSE", "704") == ["704 PAUSE"]
    send("KEY\nshift_a\n.", "702")
    send("SPEAK\n \n.", "702")  # nothing to say still ends
    assert send("NONSENSE", "300")
    assert send("QUIT", "210") and p.wait(timeout=5) == 0


def test_orca_parts():
    from read4u.orca import parse
    said = lambda *a: [s for s, _ in parse(*a, "en")[0]]
    assert said("CHAR", ",") == ["comma"] and said("CHAR", "a") == ["A"] and said("CHAR", "space") == ["space"]
    assert said("KEY", "shift_a") == ["shift a"] and said("SPEAK", "<speak>...</speak>") == ["dot, dot, dot"]
    assert said("SPEAK", "a < b") == ["a < b"]


def test_orca_on_and_off(tmp_path):
    env = {**os.environ, "HOME": str(tmp_path), "XDG_DATA_HOME": "", "PATH": f"{sys.prefix}/bin:{tmp_path}"}
    exe = tmp_path / "r4u"
    exe.write_text("#!/bin/sh\n")
    exe.chmod(0o755)
    run = lambda *a: subprocess.run([sys.executable, "-m", "read4u.cli", "orca", *a], env=env, capture_output=True, text=True, check=True).stdout
    run("on")
    script = tmp_path / ".local/libexec/speech-dispatcher-modules/sd_read4u"
    assert script.read_text() == f"#!/bin/sh\nexec {exe} orca module\n" and os.access(script, os.X_OK) and run() == "on\n"
    run("off")
    assert not script.exists() and run() == "off\n"
def test_quality_and_threads_reach_the_voices(setup_page):
    from read4u import config
    call, home = setup_page
    assert config.voice("live")["quality"] == "balanced"  # auto: quick on the hotkey, best for audiobooks
    assert "quality" not in config.voice("studio") and "threads" not in config.voice("studio")
    assert call("/api/profiles", {"quality": "fast", "threads": 3})[0] == 200
    assert config.voice("studio") == {"engine": "kokoro", "quality": "fast", "threads": 3}
    assert config.voice("studio", config.load() | {"voices": {"kokoro": {"engine": "kokoro", "quality": "best"}}})["quality"] == "best"
    for bad in ({"quality": "ultra"}, {"threads": -1}, {"threads": "4"}, {"threads": True}):
        assert call("/api/profiles", bad)[0] == 400
    state = json.loads(call("/api/state")[1])
    assert (state["quality"], state["threads"]) == ("fast", 3)


def test_books_leave_the_graphics_card_free(setup_page, monkeypatch, capsys):
    import torch
    from read4u import cli, config, engines, ui, unfinished
    call, home = setup_page
    book = unfinished.Book(home / "none")
    assert json.loads(call("/api/state")[1])["gpu_limit"] == 100
    assert call("/api/reading", {"gpu_limit": 50})[0] == 200 and config.gpu_limit() == 50
    for bad in (5, 101, "50", True):
        assert call("/api/reading", {"gpu_limit": bad})[0] == 400
    cli.main(["gpu", "25"])
    cli.main(["gpu"])
    assert capsys.readouterr().out == "25\n"
    with pytest.raises(SystemExit):
        cli.main(["gpu", "lots"])

    now, slept, on_card = [0.0], [], [1]
    monkeypatch.setattr(torch.cuda, "memory_allocated", lambda: on_card[0])
    monkeypatch.setattr(torch.cuda, "synchronize", lambda: None)
    monkeypatch.setattr(engines.time, "perf_counter", lambda: now[0])
    monkeypatch.setattr(engines.time, "sleep", slept.append)
    step = torch.nn.Identity()

    class Voice(engines.SilentEngine):
        def steps(self):
            return [step]

        def synth(self, sentence):
            for _ in range(2):
                now[0] += .05
                step(torch.zeros(1))
            now[0] += 9  # not the card's work: the rest is never longer than a second
            return super().synth(sentence)
    engines.speak(Voice(), "Hello.", gpu_limit=25)
    assert slept == [pytest.approx(.15), pytest.approx(.15), 1] and not step._forward_hooks
    slept.clear()
    engines.speak(Voice(), "Hello.")  # reading aloud
    cli.save_audio(Voice(), "", [("Hello.", 0)], home / "a.wav", book)
    assert len(slept) == 3
    on_card[0] = 0  # a voice on the processor
    cli.save_audio(Voice(), "", [("Hello.", 0)], home / "b.wav", book)
    assert len(slept) == 3


def test_bench_compares_quality_levels(tmp_path):
    env = {**os.environ, "READ4U_ENGINE": "silent", "XDG_CONFIG_HOME": str(tmp_path)}
    bench = lambda *a: subprocess.run([sys.executable, "-m", "read4u.cli", "bench", "Hello.", "--voices", "kokoro",
                                       "--out", str(tmp_path / "b"), *a], env=env, capture_output=True, text=True)
    assert bench("--quality", "best,fast").returncode == 0
    assert sorted(p.name for p in (tmp_path / "b").iterdir()) == ["kokoro_best.wav", "kokoro_fast.wav"]
    assert bench("--quality", "ultra").returncode != 0


def test_pocket_picks_its_model_and_leaves_the_other_voices_their_threads(monkeypatch):
    import types
    import torch
    from read4u import engines
    loaded, during = [], []

    class Model:
        temp, eos_threshold = .3, -4.0
        sample_rate = 24000

        @classmethod
        def load_model(cls, **kw):
            loaded.append(kw)
            return cls()

        def get_state_for_audio_prompt(self, voice):
            return voice

        def generate_audio(self, voice, text):
            during.append((voice, torch.get_num_threads()))
            return torch.zeros(10)
    monkeypatch.setitem(sys.modules, "pocket_tts", types.SimpleNamespace(TTSModel=Model))
    monkeypatch.setitem(sys.modules, "pocket_tts.default_parameters",
                        types.SimpleNamespace(get_default_voice_for_language=lambda lang: "default-" + lang))
    before = torch.get_num_threads()
    try:
        for quality in ("best", "balanced", "fast"):
            assert engines.load("pocket", lang="de", quality=quality, threads=3).synth("Hallo.").shape == (10,)
            assert torch.get_num_threads() == 3
        engines.load("pocket", quality="best")
    finally:
        torch.set_num_threads(before)
    assert loaded == [{"language": "german_24l", "quantize": False}, {"language": "german", "quantize": False},
                      {"language": "german", "quantize": True}, {"language": "english", "quantize": False}]
    assert during == [("default-german", 1)] * 3


def test_voxcpm_encodes_the_clip_once_and_quality_sets_the_steps(monkeypatch):
    import types
    import weakref
    import torch
    from read4u import engines
    encoded, steps, caches = [], [], []

    class LM:
        def setup_cache(self, batch, length, device, dtype):
            caches.append(length)
            whole = torch.zeros(1, 2, length, 4)
            self.kv_cache = types.SimpleNamespace(current_length=0, get_layer_cache=lambda i: (whole, whole))

    class TTS:
        sample_rate, device = 48000, "cpu"
        base_lm = residual_lm = LM()

        def _dtype(self):
            return torch.float32

        def build_prompt_cache(self, **kw):
            encoded.append(kw)

    class VoxCPM:
        @classmethod
        def from_pretrained(cls, *a, **kw):
            m = cls()
            m.tts_model = TTS()
            return m

        def generate(self, text, inference_timesteps, reference_wav_path, **kw):
            self.tts_model.build_prompt_cache(reference_wav_path=reference_wav_path)
            steps.append(inference_timesteps)
            return torch.zeros(4)
    monkeypatch.setitem(sys.modules, "voxcpm", types.SimpleNamespace(VoxCPM=VoxCPM))
    for opts in ({}, {"quality": "fast"}, {"quality": "fast", "steps": 12}):
        engine = engines.load("voxcpm", ref="me.wav", **opts)
        engine.synth("One."), engine.synth("Two.")
    assert len(encoded) == 1 and caches == [2048] * 2  # one model for all of them
    assert steps == [10, 10, 5, 5, 12, 12]
    cache = engine.model.tts_model.base_lm.kv_cache
    for length, seen in ((1, 256), (256, 256), (257, 512), (2048, 2048)):
        cache.current_length = length
        assert [x.shape[2] for x in cache.get_layer_cache(0)] == [seen, seen]
    old = weakref.ref(engine.model.tts_model)
    engine = None
    engines.load("voxcpm", model="another")
    assert old() is None  # two don't fit on most graphics cards


@pytest.mark.parametrize("hip", ["7.2", None])
def test_kokoro_runs_without_miopen_on_amd_only(monkeypatch, hip):
    import types
    import torch
    from read4u import engines
    during = []

    class KPipeline:
        model = None

        def __init__(self, **kw):
            pass

        def __call__(self, sentence, **kw):
            during.append(torch.backends.cudnn.enabled)
            yield types.SimpleNamespace(audio=torch.zeros(10), tokens=None)
            during.append(torch.backends.cudnn.enabled)
            if sentence == "Bad.":
                raise RuntimeError("broken")
    monkeypatch.setitem(sys.modules, "kokoro", types.SimpleNamespace(KPipeline=KPipeline))
    monkeypatch.setattr(engines.KokoroEngine, "_models", {})
    monkeypatch.setattr(torch.version, "hip", hip)
    before = torch.backends.cudnn.enabled
    engine = engines.KokoroEngine()
    assert engine.synth("Good.").shape == (10,) and torch.backends.cudnn.enabled == before
    with pytest.raises(RuntimeError):
        engine.synth("Bad.")
    assert torch.backends.cudnn.enabled == before  # the other voices keep MIOpen
    assert during == [False if hip else before] * 4


def test_a_failed_read_is_shown(tmp_path, monkeypatch, capsys):
    from read4u import cli, orca
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("READ4U_NO_AUDIO", "1")
    shown = []

    def broken(self, lang):
        raise RuntimeError("no such card")

    def read(speaker):
        speaker.say(daemon.make_doc([{"title": "", "text": "A private sentence."}]))
        for _ in range(100):
            if not speaker.speaking:
                break
            time.sleep(.02)
        with speaker._lock:  # failed() is through
            return speaker.status()
    monkeypatch.setattr(daemon.subprocess, "Popen", lambda args, **kw: shown.append(args))
    working = daemon.Speaker()
    monkeypatch.setattr(working, "_load", lambda lang: daemon.engines.load("silent"))
    read(working)
    working.say(daemon.make_doc([{"title": "", "text": "Stopped halfway. " * 20}]))
    working.stop()
    assert not shown

    monkeypatch.setattr(daemon.Speaker, "_load", broken)
    st = read(daemon.Speaker())
    assert st["current"] == "error: no such card" and len(shown) == 1 and "private" not in " ".join(shown[0])
    monkeypatch.setattr(cli, "request", lambda cmd, **kw: {"ok": True, **st})
    cli.main(["status"])
    monkeypatch.setattr(cli, "request", lambda cmd, **kw: {"ok": True, "speaking": False, "current": ""})
    cli.main(["status"])
    assert capsys.readouterr().out == "error: no such card\nidle\n"

    told = []
    read(orca.Voice(told.append))
    assert told == ["702 END"] and len(shown) == 1  # Orca would read the notification out

    def missing(*a, **kw):
        raise FileNotFoundError("notify-send")
    monkeypatch.setattr(daemon.subprocess, "Popen", missing)
    assert read(daemon.Speaker())["current"] == "error: no such card"


def test_the_window_reads_and_controls(setup_page, running_daemon, tmp_path):
    import base64
    call, _ = setup_page
    book = {"name": "../My book.txt", "data": base64.b64encode(b"One two three four five six. " * 30).decode()}
    now = lambda: json.loads(call("/api/now")[1])
    assert json.loads(call("/api/read", book)[1])["sentences"] == 30
    assert now()["speaking"] and now()["title"] == "My book"
    for _ in range(3):
        call("/api/control", {"cmd": "next"})
    assert call("/api/control", {"cmd": "pause"})[0] == call("/api/control", {"cmd": "sleep", "after": 30})[0] == 200
    _wait(lambda _: now()["paused"])
    at = now()["i"]
    assert at >= 3 and now()["sleep"] == 30
    call("/api/control", {"cmd": "stop"})
    assert json.loads(call("/api/read", book)[1])["from"] == at  # goes on where it stopped
    assert json.loads(call("/api/read", {**book, "start_over": True})[1])["from"] == 0
    call("/api/control", {"cmd": "stop"})
    for path, bad in (("control", {"cmd": "quit"}), ("control", {"cmd": "sleep", "after": True}), ("read", {"text": " "}),
                      ("read", {"name": "a.exe", "data": ""}), ("screen", {"cmd": "rm"})):
        assert call(f"/api/{path}", bad)[0] == 400
    assert call("/api/read", {"text": "Hi."}, token="wrong")[0] == 403


def test_a_button_adds_cloning(setup_page, tmp_path, monkeypatch):
    from read4u import parts
    call, home = setup_page
    run = tmp_path / "r4u"  # stands in for the Nix wrapper
    run.write_text('#!/bin/sh\necho "$1 $(cat "$XDG_CONFIG_HOME/read4u/extras")" > "$XDG_CONFIG_HOME/asked"\necho "no network" >&2\nexit "$(cat "$XDG_CONFIG_HOME/code")"\n')
    run.chmod(0o755)
    monkeypatch.setenv("READ4U_RUN", str(run))
    monkeypatch.setattr(parts, "_amd", lambda: True)
    monkeypatch.setattr(parts.shutil, "disk_usage", lambda _: shutil._ntuple_diskusage(0, 0, 100 << 30))
    home.mkdir(exist_ok=True)
    (home / "extras").write_text("ja\n")
    job = lambda: json.loads(call("/api/parts")[1])

    (tmp_path / "code").write_text("1")
    assert call("/api/parts", {"part": "clone"})[0] == 200
    _wait(lambda _: not job().get("running"))
    assert "no network" in job()["error"] and (home / "extras").read_text() == "ja\n"  # as it was
    assert (tmp_path / "asked").read_text() == "info ja voxcpm rocm\n"
    assert call("/api/parts", {"part": "rm -rf"})[0] == 400
    monkeypatch.setattr(parts.shutil, "disk_usage", lambda _: shutil._ntuple_diskusage(0, 0, 10 << 30))
    assert b"17 GB" in call("/api/parts", {"part": "clone"})[1]  # not enough space

    monkeypatch.setattr(parts.shutil, "disk_usage", lambda _: shutil._ntuple_diskusage(0, 0, 100 << 30))
    (tmp_path / "code").write_text("0")
    done = []
    it = parts.Installer(lambda: done.append(1))
    it.start({"part": "clone"})
    _wait(lambda _: done)
    assert it.job == {"ready": True} and (home / "extras").read_text() == "ja voxcpm rocm\n"


@pytest.mark.skipif(sys.platform == "win32", reason="Linux packages")
def test_start_script_adds_the_chosen_parts(tmp_path):
    from pathlib import Path
    start = Path(__file__).parents[1] / "shell" / "start.sh"
    run, uv = tmp_path / "r4u", tmp_path / "uv"
    run.write_text(f'#!/bin/bash\nset -euo pipefail\nREAD4U_SOURCE=/here\n. "{start}"\n')
    uv.write_text('#!/bin/sh\necho "$READ4U_RUN $*"\n')
    for f in (run, uv):
        f.chmod(0o755)
    (tmp_path / "read4u").mkdir()

    def said(extras):
        (tmp_path / "read4u" / "extras").write_text(extras)
        env = {"PATH": f"{tmp_path}:{os.environ['PATH']}", "HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path)}
        return subprocess.run([run, "sel", "a b"], env=env, capture_output=True, text=True, check=True).stdout.splitlines()[-1]
    base = f"{run} run --quiet --frozen --no-dev --python 3.12"
    assert said("") == f"{base} --extra pocket --project /here r4u sel a b"
    assert said("voxcpm rocm\n") == f"{base} --extra pocket --extra voxcpm --extra rocm --project /here r4u sel a b"
    assert said("voxcpm\nchatterbox\n") == f"{base} --extra voxcpm --extra chatterbox --project /here r4u sel a b"  # not together with pocket


def test_parts_without_nix_come_from_uv(monkeypatch):
    from pathlib import Path
    from read4u import parts
    monkeypatch.delenv("READ4U_RUN", raising=False)
    monkeypatch.setattr(parts, "_uv", lambda: "uv")
    assert parts._command(["voxcpm"]) == ["uv", "pip", "install", "--python", sys.executable, "voxcpm>=2.0.3"]
    monkeypatch.setattr(parts, "FLATPAK", True)
    monkeypatch.setattr(parts, "__file__", str(Path(parts.__file__).parent.parent / "parts.py"))  # where pyproject.toml is
    assert parts._command(["voxcpm"])[1:5] == ["-m", "pip", "install", "--user"] and parts._command(["voxcpm"])[-1] == "voxcpm>=2.0.3"
    monkeypatch.setattr(parts, "FLATPAK", False)
    monkeypatch.setattr(parts, "_uv", lambda: None)
    assert parts.available() == {}


def test_the_window_comes_back_after_adding_a_part(tmp_path):
    """The same address answers again, so the open page goes on."""
    import urllib.request
    run = tmp_path / "r4u"
    run.write_text(f'#!/bin/sh\n[ "$1" = info ] && exit 0\necho again >> "$XDG_CONFIG_HOME/again"\nexec {sys.executable} -m read4u.cli "$@"\n')
    run.chmod(0o755)
    env = {**os.environ, "XDG_STATE_HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path), "READ4U_RUN": str(run),
           "READ4U_PAGE": "0:secret", "READ4U_ENGINE": "silent", "PATH": str(tmp_path), "BROWSER": "/bin/true"}
    proc = subprocess.Popen([sys.executable, "-m", "read4u.cli", "setup"], env=env, stdout=subprocess.PIPE, text=True)
    try:
        url = proc.stdout.readline().split()[1].split("#")[0]

        def call(path, body=None):
            try:
                with urllib.request.urlopen(urllib.request.Request(url + path, body, {"X-Token": "secret"})) as r:
                    return json.loads(r.read())
            except OSError:
                return None
        if call("api/parts", b'{"part": "ja"}') is None:
            pytest.skip("not enough free space here")
        _wait(lambda _: (tmp_path / "again").exists() and call("api/parts") == {}, 15)
        assert call("api/state")["voices"]
    finally:
        proc.kill()


def test_voice_samples(setup_page, tmp_path, monkeypatch):
    from read4u import config, ui
    call, _ = setup_page
    monkeypatch.setattr(ui, "find_spec", lambda name: True)  # as if every engine were installed
    monkeypatch.setattr(ui, "cloners", lambda: [])
    monkeypatch.setattr(ui, "sample", lambda label, lang, kind="": tmp_path / f"{lang}-{label.split(':')[1]}{kind}.mp3")
    from read4u.engines import wav_bytes
    import numpy as np
    (tmp_path / "en-bf_emma.mp3").write_bytes(wav_bytes(np.ones(777, np.float32) * .1, 8000))
    play = lambda label, lang, text: call("/api/preview", {"label": label, "lang": lang, "text": text})[1]
    assert len(play("kokoro:bf_emma", "en", "")) == 44 + 2 * 777
    assert play("kokoro:bf_emma", "en", "Other words.")[:4] == b"RIFF"
    assert play("kokoro:af_kore", "en", "")[:4] == b"RIFF"  # not recorded yet
    assert ui.intro("kokoro:bf_emma", "en").startswith("Hi, I'm Emma.")
    assert ui.intro("pocket:juergen", "de").startswith("Hallo, mein Name ist Jürgen.")
    assert ui.intro("Oma Inge", "de").startswith("Hallo, mein Name ist Oma Inge.")  # your own voice
    assert {ui.STYLES[s] in ui.intro(f"voxcpm:{s}", "en") for s in ui.STYLES} == {True}
    style = next(iter(ui.STYLES))

    assert call("/api/profiles", {"profiles": {"de": {"live": "pocket:anna"}, "en": {"live": f"voxcpm:{style}"}}})[0] == 200
    assert config.voice("live", lang="de") == {"engine": "pocket", "voice": "anna", "lang": "de", "quality": "balanced"}
    assert config.voice("live")["style"] == style  # as long as there is no recording of it
    (tmp_path / f"en-{style}.mp3").write_bytes(b"recorded")
    steady = {"engine": "voxcpm", "ref": str(tmp_path / f"en-{style}.mp3"), "ref_text": ui.intro(f"voxcpm:{style}", "en"), "quality": "balanced"}
    assert config.voice("live") == steady
    call("/api/profiles", {"profiles": {"en": {"live": "voxcpm"}}})  # the plain engine would change its voice with every sentence
    assert config.voice("live") == steady
    assert {v["label"]: v["preset"] for v in json.loads(call("/api/state")[1])["voices"]} == config.STANDARD
    assert call("/api/profiles", {"profiles": {"en": {"live": "voxcpm:something else"}}})[0] == 400


def test_another_preset_keeps_the_model(tmp_path, monkeypatch):
    from read4u import engines, ui
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    loaded = []

    class Engine:
        def __init__(self, **kw):
            loaded.append(kw)

        def pick(self, name):
            self.name = name
    monkeypatch.setattr(engines, "load", lambda name, **kw: Engine(**kw))
    preview = ui.Preview()
    preview.load("voxcpm:one", "en")
    assert preview.load("voxcpm:two", "en").name == "two" and len(loaded) == 1
    preview.load("pocket:anna", "en")
    preview.load("pocket:anna", "de")  # another language is another model
    assert len(loaded) == 3


def _speech(seconds):  # loud and quiet like syllables
    import numpy as np
    t = np.arange(int(48000 * seconds)) / 48000
    return (.3 * np.sin(2 * np.pi * 150 * t) * (1 + np.sin(2 * np.pi * 4 * t)) / 2).astype(np.float32)


def test_recordings_are_cut_and_matched_to_the_script():
    import numpy as np
    from read4u import recordings as rec
    rest = np.random.default_rng(0).normal(0, .0005, 48000).astype(np.float32)
    audio = np.concatenate([rest, _speech(2), rest, rest, _speech(1), rest[:9600], _speech(1), rest])
    found = [(round(a / 48000, 1), round(b / 48000, 1)) for a, b in rec.pieces(audio)]
    assert len(found) == 2 and abs(found[0][0] - 1) < .2 and abs(found[1][1] - 7.2) < .2  # a short gap doesn't cut
    assert rec.pieces(rest) == []

    script = ["The sun rises. The town is quiet.", "Are you awake?", "We never read this one here."]
    heard = ["The sun rises", "the town is loud.",            # misread, so once more
             "The sun rises.", "The town is quiet!", "Are you", "are you awake", "Some chatter in between."]
    assert {k: v[:2] for k, v in rec.match(heard, script).items()} == {0: (2, 3), 1: (5, 5)}
    assert all(1 < len(line) < 400 for lang in rec.LANGS for _, line in rec.lines(lang))
    assert "de-10" in rec.page() and "en-10" in rec.page()


def test_the_window_learns_from_long_recordings(setup_page, monkeypatch):
    import base64
    import numpy as np
    from read4u import config, recordings as rec, ui
    from read4u.engines import wav_bytes
    call, home = setup_page
    rest, first = np.zeros(48000, np.float32), [t for _, t in rec.lines("de")[:3]]
    audio = np.concatenate([x for _ in first for x in (rest, _speech(6))] + [rest])
    data = base64.b64encode(wav_bytes(audio, 48000)).decode()
    up = {"voice": "Sam", "name": "../de-01.wav", "data": data, "consent": True}
    assert call("/api/recording", {**up, "consent": False})[0] == 400
    assert call("/api/recording", {**up, "data": "bm90IGF1ZGlv"})[0] == 400
    assert call("/api/learn", {"voice": "sam"})[0] == 400  # nothing there yet
    assert json.loads(call("/api/recording", up)[1])["label"] == "sam"
    folder = home / "voices" / "sam"
    assert [f.name for f in (folder / "originals").iterdir()] == ["de-01.wav"] and folder.stat().st_mode & 0o777 == 0o700
    assert call("/script")[0] == 200

    said = iter(first)
    monkeypatch.setattr(rec, "_listener", lambda: lambda audio, **kw: {"text": next(said)})
    monkeypatch.setattr(rec, "_resample", lambda audio, *_: audio)
    monkeypatch.setattr(rec, "ENOUGH", 3)
    monkeypatch.setattr(rec, "can_train", lambda: True)
    monkeypatch.setattr(rec, "train", lambda folder, clips, tell: len(clips) == 3)
    monkeypatch.setattr(rec.os, "nice", lambda n: None, raising=False)
    rec.main("sam")
    for lang in ("de", "en"):  # no English was recorded, so the German clip reads that too
        v = config.voice("sam", lang=lang)
        assert v == {"engine": "voxcpm", "lora": str(folder / "trained"), "ref": str(folder / "de.wav"), "ref_text": " ".join(first[:2])}
    assert next(v for v in ui.state()["voices"] if v["label"] == "sam")["clone"]
    assert call("/api/voice", {"name": "sam", "engine": "voxcpm", "lang": "en", "text": "", "wav": _clip(4)})[0] == 400
    assert call("/api/delete", {"label": "sam"})[0] == 200 and not folder.exists()


def test_a_cloned_voice_gets_a_fast_copy(setup_page, monkeypatch):
    from types import SimpleNamespace
    import huggingface_hub as hub
    from huggingface_hub.errors import GatedRepoError, HfHubHTTPError
    from read4u import config, ui
    call, home = setup_page
    slow = home / "voices" / "sam"
    (slow / "originals").mkdir(parents=True)
    for lang in ("de", "en"):
        (slow / f"{lang}.wav").write_bytes(lang.encode())
    tables = "".join(f'[voices.sam.{lang}]\nref = "{(slow / lang).as_posix()}.wav"\nref_text = "x"\n' for lang in ("de", "en"))
    (home / "config.toml").write_text(f'[voices.sam]\nengine = "voxcpm"\nlora = "x"\n{tables}')
    key, agreed = [], []

    def error(kind, code):
        return kind("no", response=SimpleNamespace(status_code=code, headers={}, request=None))

    def whoami(token):
        if token != "hf_good":
            raise error(HfHubHTTPError, 401)

    def auth_check(repo, token=None):
        if not agreed:
            raise error(GatedRepoError, 403)
    monkeypatch.setattr(hub, "whoami", whoami)
    monkeypatch.setattr(hub, "auth_check", auth_check)
    monkeypatch.setattr(hub, "login", lambda k, **kw: key.append(k))
    monkeypatch.setattr(ui, "cloners", lambda: ["voxcpm", "pocket"] if key else ["voxcpm"])

    assert b"Connect" in call("/api/fast", {"label": "sam"})[1]
    assert b"whole key" in call("/api/connect", {"key": "abc"})[1]
    assert b"does not know" in call("/api/connect", {"key": "hf_bad"})[1]
    assert b"agree" in call("/api/connect", {"key": "hf_good"})[1] and not key
    agreed.append(True)
    assert call("/api/connect", {"key": " hf_good "})[0] == 200 and key == ["hf_good"]

    made = json.loads(call("/api/fast", {"label": "sam"})[1])
    assert made == {"label": "sam-fast", "langs": ["de", "en"]} == json.loads(call("/api/fast", {"label": "sam"})[1])
    copy = home / "voices" / "sam-fast"
    for lang in ("de", "en"):  # the model of the language, from the clip in that language
        assert config.voice("sam-fast", lang=lang) == {"engine": "pocket", "ref": str(copy / f"{lang}.wav"), "lang": lang}
        assert (copy / f"{lang}.wav").read_bytes() == lang.encode()
    assert call("/api/fast", {"label": "sam-fast"})[0] == 400 and call("/api/fast", {"label": "kokoro"})[0] == 400
    assert call("/api/delete", {"label": "sam-fast"})[0] == 200 and not copy.exists() and slow.exists()


def test_recordings_that_failed_are_not_kept(setup_page, monkeypatch):
    import base64
    from read4u.engines import wav_bytes
    call, home = setup_page
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("HF_HOME", str(home / "nothing"))
    data = base64.b64encode(wav_bytes(_speech(4), 48000)).decode()
    assert call("/api/recording", {"voice": "sam", "name": "a.wav", "data": data, "consent": True})[0] == 200
    assert call("/api/learn", {"voice": "sam"})[0] == 200
    assert call("/api/read", {"text": "Hello."})[0] == 400  # not at the same time
    _wait(lambda _: json.loads(call("/api/learn")[1])["running"] is False, 60)
    assert json.loads(call("/api/learn")[1])["error"] and not (home / "voices" / "sam").exists()


def test_a_hotkey_shows_at_once_that_it_works(tmp_path, monkeypatch):
    from read4u import cli, look
    done = []
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(look, "available", lambda: True)
    monkeypatch.setattr(cli, "request", lambda cmd, **kw: done.append(cmd) or {"ok": True, "speaking": False})
    monkeypatch.setattr(cli.subprocess, "Popen", lambda cmd, **kw: done.append(cmd[3:]))
    for marked, note in (("Some words.", []), ("", ["No text is marked"])):
        monkeypatch.setattr(cli.sources, "selection", lambda primary: marked)
        cli.main(["sel"])
        assert done == ["status", ["caption", "--wait", *note], "say"]  # before the voice has to start
        done.clear()


def test_follow_waits_for_a_reading_that_was_just_asked_for(monkeypatch):
    from read4u import cli
    monkeypatch.setattr(cli.time, "sleep", lambda s: None)
    quiet, on = {"speaking": False, "current": ""}, {"speaking": True, "current": "Hi."}
    looks = iter([quiet] * 100 + [on] + [quiet] * 20)
    monkeypatch.setattr(cli, "request", lambda cmd: next(looks))
    assert list(cli.follow(wait=True)) == [quiet, on, quiet]


def test_short_german_messages_are_german():
    from read4u.textprep import language
    for text in ("Was machst du in Berlin?", "Kannst du mal checken, was in dem File steht", "Hast du das Meeting gecancelt?",
                 "Ich bin so excited, it is going to be great, das wird the best day of my life"):
        assert language(text) == "de", text
    for text in ("He was in Paris.", "It was found in the garden", "The die is cast. To die is to be free.",
                 "The German words der and die are articles, and it is not easy to use them as you are used to in English."):
        assert language(text) == "en", text


def test_english_inside_german():
    from read4u.english import pieces, respell
    assert respell("Voll nice, der Vibe! Teamgeist, Niceland.") == "Voll neiß, der weib! Teamgeist, Niceland."
    assert respell("gedownloadet, geshared, sharen, updaten, die Games") == "gedaunlohdet, geschehrt, schehren, apdehten, die gehms"
    assert respell("Homer trinkt Saft aus dem Lift, Tim isst Filet und backt.") == "Homer trinkt Saft aus dem Lift, Tim isst Filet und backt."
    ordinary = ("Der Mann hat das Kind gern in der Hand, also war es am Ende still. Die Rate, das Date, der Tag, die Liste und "
                "das Bad sind gut. Wir lieben Leben, Reise und Wind.")
    assert pieces(ordinary) == [(ordinary, False)] and respell(ordinary.replace("Date", "")) == ordinary.replace("Date", "")
    assert pieces("Um ehrlich zu sein, let's just do it, was soll schon passieren?") == [
        ("Um ehrlich zu sein,", False), ("let's just do it,", True), ("was soll schon passieren?", False)]
    assert pieces("Ich find the last of us richtig gut.") == [
        ("Ich find", False), ("the last of us", True), ("richtig gut.", False)]
    assert pieces("But the quarterly numbers look terrible.") == [("But the quarterly numbers look terrible.", True)]
    assert pieces("Kaffee to go") == [("Kaffee", False), ("to go", True)]
    assert pieces("Das ist ein nice Feature im Team.") == [("Das ist ein nice Feature im Team.", False)]


def test_pocket_says_english_phrases_with_the_same_speaker(monkeypatch):
    import types
    import torch
    from read4u import engines
    said, offline = [], []

    class Model:
        temp, eos_threshold, sample_rate = .3, -4.0, 24000

        def __init__(self, language):
            self.language = language

        @classmethod
        def load_model(cls, language, quantize):
            if offline and language == "english":
                raise OSError("offline")
            return cls(language)

        def get_state_for_audio_prompt(self, voice):
            return voice

        def generate_audio(self, voice, text):
            said.append((self.language, voice, text))
            quiet, loud = torch.zeros(12000), torch.ones(24000) * (.1 if self.language == "english" else .2)
            return torch.cat([quiet, loud, quiet])
    monkeypatch.setitem(sys.modules, "pocket_tts", types.SimpleNamespace(TTSModel=Model))
    monkeypatch.setitem(sys.modules, "pocket_tts.default_parameters",
                        types.SimpleNamespace(get_default_voice_for_language=lambda lang: "default-" + lang))
    engine = engines.load("pocket", voice="juergen", lang="de", quality="balanced")
    audio = engine.synth("Echt nice, by the way.")
    assert said == [("german", "juergen", "Echt neiß,"), ("english", "juergen", "by the way.")]
    assert 3 * 24000 < len(audio) < 3.4 * 24000  # half a second at both ends, a short breath in the middle
    assert abs(audio[24000] - audio[-24000]) < .01  # equally loud
    said.clear()
    engine.pick("anna")
    engine.synth("By the way.")
    assert said == [("english", "anna", "By the way.")]
    offline.append(1)
    said.clear()
    engines.load("pocket", voice="juergen", lang="de", quality="balanced").synth("Echt nice, by the way.")
    assert [(lang, voice) for lang, voice, _ in said] == [("german", "juergen")] * 2


def test_numbers_are_written_out():
    from read4u.digits import spoken
    for lang, written, said in [
        ("en", "12.", "Twelve."),
        ("en", "In 1969, 45% of 1,204 (n = 7) were 18–25.", "In nineteen sixty-nine, forty-five percent of one thousand, two hundred and four (n equals seven) were eighteen to twenty-five."),
        ("en", "The 1980s, the 2nd, $3.5 million and $2.50.", "The nineteen eighties, the second, three point five million dollars and two dollars fifty."),
        ("en", "MP3, H2O, 10:30, 1.2.3, 2020-01-02, 555-1234, https://a.b/12", "MP3, H2O, 10:30, 1.2.3, 2020-01-02, 555-1234, https://a.b/12"),
        ("de", "Am 3. Oktober 1969 kamen 1.204 Leute und 1 Kind.", "Am dritten Oktober neunzehnhundertneunundsechzig kamen eintausendzweihundertvier Leute und ein Kind."),
        ("de", "Der 3. Oktober: 45 %, 2,50 €.", "Der dritte Oktober: fünfundvierzig Prozent, zwei Euro fünfzig."),
        ("ja", "12.", "12."),
    ]:
        assert spoken(written, lang) == said
    assert spoken("Open 24 hours.", "en", {"24": "round the clock"}) == "Open 24 hours."  # said your way, not ours


def test_books_get_words_for_numbers():
    from read4u.cli import one_file
    assert [s for s, _ in one_file([{"title": "", "text": "See p. 12 of the 1969 edition."}], "en")] == ["See page twelve of the nineteen sixty-nine edition."]


def test_a_pdf_without_its_footnotes(tmp_path):
    import pymupdf
    from read4u import sources
    doc = pymupdf.open()
    for n, (top, note) in enumerate([("Many queer<sup>12</sup> people talked about sex.<sup>13</sup> This goes on", "Smith, 1994."),
                                     ("overleaf. H<sub>2</sub>O stays.", "Ibid.")]):
        page = doc.new_page()
        page.insert_htmlbox((50, 80, 500, 300), f"<p>{top}</p>")
        page.insert_htmlbox((50, 700, 500, 760), f"<p style='font-size:7px'><sup>{n + 12}</sup> {note}</p>")
    doc.save(tmp_path / "notes.pdf")
    assert sentences(sources.read_file(str(tmp_path / "notes.pdf"))) == [
        "Many queer people talked about sex.", "This goes on overleaf.", "H2O stays."]


def test_voxcpm_reads_what_is_in_brackets():
    from read4u.engines import unbracketed
    for written, said in [("Many people (queer or not) talk.", "Many people, queer or not, talk."), ("It ended (at last).", "It ended, at last."),
                          ("(We know this.) So what?", "We know this. So what?"), ("The word(s) [sic] here", "The words, sic, here"), ("Plain.", "Plain.")]:
        assert unbracketed(written) == said


def test_books_pause_and_go_on(tmp_path, monkeypatch):
    from read4u import unfinished
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    env = {**os.environ, "READ4U_ENGINE": "silent", "XDG_CONFIG_HOME": str(tmp_path), "XDG_STATE_HOME": str(tmp_path)}
    r4u = [sys.executable, "-m", "read4u.cli"]
    run = lambda *a: subprocess.run([*r4u, *a], env=env, capture_output=True, text=True).stdout.strip()
    made = lambda: len(list(tmp_path.glob("read4u/**/unfinished/*/*.flac")))
    text = " ".join(f"This is sentence number {i} of the book." for i in range(500))
    (tmp_path / "t.txt").write_text(text)
    synth = [*r4u, "--app", "tympanicz", "synth", "--raw", "--wav", "--studio"]  # an app's own setup is paused too
    whole = subprocess.run(synth, env=env, input=text.encode(), capture_output=True).stdout
    for cmd in (synth, [*r4u, "save", str(tmp_path / "t.txt"), str(tmp_path / "t.wav"), "--voice", "kokoro"]):
        with open(tmp_path / "t.txt") as f, open(tmp_path / "out", "wb") as out:
            proc = subprocess.Popen(cmd, env=env, stdin=f, stdout=out, stderr=subprocess.DEVNULL)
            while made() < 20:
                time.sleep(.02)
            unfinished.pause(True)  # at once: the program needs a moment to start
            assert run("books", "pause") == ""
            time.sleep(.3)
            before = made()
            time.sleep(.7)
            assert run("books") == "paused" and proc.poll() is None and made() == before < 500
            run("books", "resume")
            assert proc.wait(60) == 0 and run("books") == "not paused"
        if cmd is synth:
            assert (tmp_path / "out").read_bytes() == whole
    assert (tmp_path / "t.wav").stat().st_size > 1e5


def test_setup_page_pauses_and_has_presets(setup_page, tmp_path, monkeypatch):
    from read4u import config, engines, ui, unfinished
    call, home = setup_page
    monkeypatch.setattr(ui, "music", lambda: tmp_path / "Music")
    used, load, synth, freed = [], engines.load, engines.SilentEngine.synth, []
    monkeypatch.setattr(engines, "load", lambda name, **kw: used.append((name, kw.get("voice"), kw.get("quality"))) or load(name, **kw))
    monkeypatch.setattr(engines, "free", lambda: freed.append(1))
    monkeypatch.setattr(engines.SilentEngine, "synth", lambda self, s: time.sleep(.02) or synth(self, s))
    job = lambda: json.loads(call("/api/job")[1])
    quick = {"name": "quick", "quality": "fast", "voices": {"en": "kokoro:bf_emma"}}
    assert call("/api/preset", quick)[0] == 200
    for bad in ({"name": "a:b"}, {"name": "--x"}, {"voices": {"en": "nobody"}}, {"voices": {"xx": "live"}}, {"quality": "slow"}, {"name": "best", "remove": True}):
        assert call("/api/preset", quick | bad)[0] == 400
    listed = {p["name"]: p for p in json.loads(call("/api/state")[1])["book_presets"]}
    assert list(listed) == ["best", "fast", "quick"] and listed["quick"]["voices"]["en"] == "kokoro:bf_emma"
    assert config.book("fast", "de")[0] == config.label("live", config.load(), "de") and config.book("best", "de")[0] == config.label("studio", config.load(), "de")

    text = " ".join(f"This is sentence number {i} of the book." for i in range(60))
    assert call("/api/save", {"text": text, "preset": "nobody"})[0] == 400
    assert call("/api/save", {"text": text, "preset": "quick"})[0] == 200
    while job()["done"] < 5:
        time.sleep(.02)
    call("/api/books", {"on": True})
    while not freed:
        time.sleep(.02)
    at = job()
    time.sleep(.3)
    assert job() == at and at["running"] and at["paused"]
    call("/api/books", {"on": False})
    while job()["running"]:
        time.sleep(.02)
    assert "error" not in job() and os.path.getsize(job()["path"]) > 100
    assert used == [("kokoro", "bf_emma", "fast")] * 2
    call("/api/books", {"on": True})
    call("/api/save", {"text": text, "preset": "quick"})
    call("/api/save", {"stop": True})  # also ends one that is waiting
    while job()["running"]:
        time.sleep(.02)
    assert len(used) == 2
    unfinished.pause(False)
    assert call("/api/preset", {"name": "quick", "remove": True})[0] == 200 and "quick" not in config.books()


def test_preset_command(tmp_path, monkeypatch, capsys):
    from read4u import cli, config
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    cli.main(["preset", "fast", "--voice", "kokoro:bf_emma"])  # one language changes, the rest of it stays
    assert config.book("fast") == ("kokoro:bf_emma", "fast") and config.books()["fast"]["de"] == "live"
    cli.main(["preset", "night", "--quality", "best"])
    cli.main(["preset"])
    assert "fast: en kokoro:bf_emma" in (out := capsys.readouterr().out) and "night: " in out
    cli.main(["preset", "fast", "--remove"])
    assert config.books()["fast"] == config.BOOKS["fast"]
    for bad in (["nobody", "--remove"], ["night"], ["x", "--voice", "nobody"]):
        with pytest.raises(SystemExit):
            cli.main(["preset", *bad])
    with pytest.raises(SystemExit, match="no preset"):
        config.book("nobody")


def test_a_voice_can_be_freed_although_torch_keeps_an_error(monkeypatch):
    import torch
    from read4u import engines

    class Voice(engines.SilentEngine):
        def __init__(self, **_):
            try:  # what importing torch does in here on an AMD computer
                import not_installed_anywhere  # noqa: F401
            except ImportError as e:
                monkeypatch.setattr(torch.cuda, "_AMDSMI_ERR", e, raising=False)
    monkeypatch.setitem(engines.ENGINES, "amd", Voice)
    monkeypatch.delenv("READ4U_ENGINE", raising=False)
    voice = engines.load("amd")
    alive = weakref.ref(voice)
    del voice
    engines.free()
    assert alive() is None


def _comic_page(tall=1500, wide=1000):
    """Two panels on top, a wide one below."""
    import numpy as np
    a = np.full((tall, wide, 3), 255, np.uint8)
    for x, y, x2, y2 in ((40, 40, 480, 700), (520, 40, 960, 700), (40, 740, 960, 1460)):
        a[y:y2, x:x2] = 90
    return a


def test_comics_are_read_panel_by_panel():
    from read4u import comic
    a = _comic_page()
    low_left, high_left, right, below = [60, 500, 200, 560], [250, 60, 400, 120], [600, 60, 800, 120], [60, 800, 300, 860]
    boxes = [below, right, low_left, high_left]
    assert comic.in_order(a, boxes, right=False) == [high_left, low_left, right, below]
    assert comic.in_order(a, boxes, right=True) == [right, high_left, low_left, below]


def test_lettering_in_capitals_becomes_sentences():
    from read4u.comic import _joined
    assert _joined(["I DONT KNOW,", "DR. WHO! WHAT IF I", "RE-", "TURN?"]) == "I don't know, Dr. Who! What if I return?"
    assert _joined(["今日は", "いい天気"]) == "今日はいい天気"


def test_moods_and_sounds():
    import numpy as np
    from read4u import comic, sounds
    said = comic.script([{"text": "Who is there?!", "kind": "speech", "size": 1}, {"text": "Knock! Knock!", "kind": "sound", "sound": "knock", "size": 2},
                         {"text": "Meanwhile.", "kind": "caption", "size": 1}, {"text": "Hush.", "kind": "speech", "size": .5}], "en")
    assert [how["at"] for *_, how in said] == [0, 1, 2, 3]
    assert said[0][2]["mood"]["pitch"] > 1 and said[1][2]["sound"] == "knock"
    assert said[2][2]["mood"]["pitch"] < 0 and said[3][2]["mood"]["volume"] < 1
    assert not any({"mood", "sound"} & {*how} for *_, how in comic.script([{"text": "BOOM!", "sound": "boom"}], "en", effects=False))
    assert sounds.name("KABOOOM!") and sounds.name("KNOCK KNOCK") == "knock" and not sounds.name("No!")
    for sound in sounds.WORDS:
        audio = sounds.make(sound, 24000, 2)
        assert len(audio) and np.isfinite(audio).all() and 0 < np.abs(audio).max() <= 1


@pytest.fixture
def comic_file(tmp_path, monkeypatch):
    """A comic with three pages; the networks are not there, each page "shows" its number."""
    import zipfile
    import numpy as np
    import pymupdf
    from read4u import comic
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    looked = []

    def page(a, right=None):
        n = round(a[0, 0, 0] / 40)
        looked.append((n, right))
        return [{"x": 1, "y": 2, "w": 30, "h": 4, "text": f"Page {n} bubble {b} has some words.", "kind": "speech", "sound": None, "size": 1, "words": []}
                for b in range(6)] if n > 1 else []
    monkeypatch.setattr(comic, "page", page)
    path = tmp_path / "The Bear.cbz"
    with zipfile.ZipFile(path, "w") as z:
        for n in (10, 9, 1):  # by number, not by letter: page 1 is empty, "9" is the second, "10" the third
            a = np.full((60, 40, 3), {1: 40, 9: 80, 10: 120}[n], np.uint8)
            z.writestr(f"p{n}.png", pymupdf.Pixmap(pymupdf.csRGB, 40, 60, a.tobytes(), False).tobytes("png"))
        z.writestr("ComicInfo.xml", "<ComicInfo><Manga>YesAndRightToLeft</Manga></ComicInfo>")
        z.writestr("__MACOSX/p2.png", b"x")
    return path, looked


def test_a_comic_goes_to_the_voice_page_by_page(comic_file, running_daemon):
    from read4u import comic
    path, looked = comic_file
    assert comic.read(comic.Book(str(path)), "bear", wait=True)["sentences"] == 6
    st = request("status")
    assert (st["n"], st["at"], st["key"], st["title"]) == (12, [1, 0], "bear", "The Bear")
    assert sorted(looked) == [(1, True), (2, True), (3, True)]  # the file says it is a manga
    for _ in range(7):
        request("next")
    assert request("status")["at"] == [2, 1]
    time.sleep(.5)  # the place is kept once the sentence begins
    request("stop")
    assert comic.read(comic.Book(str(path)), "bear", wait=True)["from"] == 7 and len(looked) == 3  # kept, and goes on
    request("stop")
    assert request("more", key="bear", chapters=[]).get("gone")
    assert comic.text(str(path))[1][0]["text"].startswith("Page 2 bubble 0")


def test_a_comic_that_can_not_be_opened(tmp_path):
    from read4u import comic
    (tmp_path / "x.pdf").write_text("junk")
    (tmp_path / "x.cbr").write_text("junk")
    for name in ("x.pdf", "x.cbr", "none.cbz"):
        with pytest.raises(SystemExit, match="r4u: "):
            comic.Book(str(tmp_path / name))


def test_the_window_shows_the_page_of_a_comic(setup_page, running_daemon, comic_file):
    import base64
    call, _ = setup_page
    path, _ = comic_file
    assert call("/api/page/0")[0] == 400
    assert call("/api/read", {"name": path.name, "data": base64.b64encode(path.read_bytes()).decode(), "comic": True})[0] == 200
    now = json.loads(call("/api/now")[1])
    assert now["comic"] and now["at"] == [1, 0]
    page = json.loads(call("/api/page/1")[1])
    assert page["picture"].startswith("data:image/jpeg") and (page["w"], page["h"], page["bubbles"][0]) == (40, 60, [1, 2, 30, 4])
    assert call("/api/read", {"text": "Something else."})[0] == 200 and not json.loads(call("/api/now")[1])["comic"]
    assert call("/api/reading", {"comic_order": "right", "effects": False})[0] == 200
    assert call("/api/reading", {"comic_order": "up"})[0] == 400


def test_bubbles_that_touch_stay_apart():
    import numpy as np
    from read4u import comic
    a = np.full((60, 400, 3), 255, np.uint8)
    a[22:38, 10:180:12] = a[22:38, 215:390:12] = 0  # letters, with a gap at 180 to 215
    left, right = [8, 0, 190, 60], [186, 0, 392, 60]
    one, other = comic._parted(a, [8, 20, 392, 40], [left, right])
    assert 178 < one[2] == other[0] < 216
    assert comic._parted(a, [8, 20, 180, 40], [left, right]) == [[8, 20, 180, 40]]


@pytest.fixture
def one_big_voice(tmp_path, monkeypatch):
    """As if the silent voice filled a graphics card."""
    from read4u import card, engines
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("READ4U_ENGINE", "silent")
    monkeypatch.setattr(card, "needs", lambda *a: True)
    yield card
    engines.free()
    card.leave()


CARD_HOLDER = """
import sys, time
from read4u import card, cli, engines
card.needs = lambda *a: True
synth = engines.SilentEngine.synth
engines.SilentEngine.synth = lambda self, s: time.sleep(.02) or synth(self, s)
cli.main(["synth", "--raw", "--lang", "en", "--studio", "--title", "A chapter", "--timing"])
"""


def test_a_book_steps_aside_for_a_voice_someone_wants_to_hear(one_big_voice, tmp_path):
    from read4u import engines, unfinished
    text = " ".join(f"This is sentence number {i} of the book." for i in range(300))
    proc = subprocess.Popen([sys.executable, "-c", CARD_HOLDER], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    done = lambda: next((b["done"] for b in unfinished.making()), 0)
    got = {}
    threading.Thread(target=lambda: got.update(zip(("out", "err"), proc.communicate(text.encode()))), daemon=True).start()
    assert _wait(lambda _: done() > 10, 60)
    [book] = unfinished.making()
    assert book["title"] == "A chapter" and book["total"] == 303 and book["left"] is not None and not book["waiting"]
    voice = engines.load("silent")  # waits until the book let go
    assert one_big_voice.held()
    assert _wait(lambda _: unfinished.making()[0]["waiting"], 10)
    at = done()
    time.sleep(1)
    assert done() == at and proc.poll() is None
    del voice
    engines.free()
    assert not one_big_voice.held()
    assert _wait(lambda _: "out" in got, 60)
    lines = [json.loads(x) for x in got["err"].decode().splitlines() if x.startswith("{")]
    assert [x["i"] for x in lines] == list(range(1, 302)) and lines[-1]["n"] == 303 and lines[-1]["left"] is not None
    assert unfinished.making() == []


def test_a_killed_book_is_not_being_made(one_big_voice):
    from read4u import unfinished
    proc = subprocess.Popen([sys.executable, "-c", CARD_HOLDER], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    proc.stdin.write(b"This is a sentence. " * 2000)
    proc.stdin.close()
    assert _wait(lambda _: unfinished.making(), 60)
    assert not one_big_voice.take("book")
    proc.kill()
    proc.wait()
    assert unfinished.making() == [] and one_big_voice.take("book")


def test_an_idle_voice_makes_room(one_big_voice, monkeypatch):
    from read4u import engines
    loaded, lock, busy = [engines.load("silent")], threading.Lock(), [True]
    threading.Thread(target=one_big_voice.lend, args=(lock, lambda: busy[0], loaded.clear), daemon=True).start()
    wants = one_big_voice._file("card-wanted-live")
    wants.touch()
    time.sleep(1.2)
    assert loaded and one_big_voice.held()  # it is speaking
    busy[0] = False
    wants.touch()
    assert _wait(lambda _: not loaded and not one_big_voice.held(), 5)


def test_the_window_gives_an_idle_voice_back(setup_page, one_big_voice):
    call, _ = setup_page
    assert call("/api/preview", {"label": "kokoro:bf_emma", "lang": "en", "text": "Hi."})[0] == 200 and one_big_voice.held()
    one_big_voice._file("card-wanted-live").touch()
    assert _wait(lambda _: not one_big_voice.held(), 5)


def test_a_voice_that_fails_to_load_leaves_the_card(one_big_voice, monkeypatch):
    from read4u import engines
    monkeypatch.setattr(engines.SilentEngine, "__init__", lambda self, **_: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        engines.load("silent")
    assert not one_big_voice.held()


def test_play_does_not_wait_for_the_whole_book(setup_page, tmp_path, monkeypatch):
    from read4u import engines, ui
    call, _ = setup_page
    monkeypatch.setattr(ui, "music", lambda: tmp_path / "Music")
    synth = engines.SilentEngine.synth
    monkeypatch.setattr(engines.SilentEngine, "synth", lambda self, s: time.sleep(.05) or synth(self, s))
    job = lambda: json.loads(call("/api/job")[1])
    call("/api/save", {"text": " ".join(f"This is sentence number {i} of the book." for i in range(200))})
    assert _wait(lambda _: job()["done"] > 7, 20)
    assert job()["left"] is not None
    assert call("/api/preview", {"label": "kokoro:bf_emma", "lang": "en", "text": "Hi."})[1][:4] == b"RIFF"
    assert job()["running"] and job()["done"] < 150
    assert _wait(lambda _: not job()["running"], 60)
    assert "error" not in job() and os.path.getsize(job()["path"]) > 100


def test_the_window_survives_a_crash(tmp_path):
    """A graphics driver takes the whole program down. The same address answers again, and a log says why."""
    import signal
    import urllib.request
    env = {**os.environ, "XDG_STATE_HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path), "READ4U_ENGINE": "silent",
           "PATH": str(tmp_path), "BROWSER": "/bin/true"}
    env.pop("READ4U_PAGE", None)
    proc = subprocess.Popen([sys.executable, "-m", "read4u.cli", "setup"], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        url, token = proc.stdout.readline().split()[1].split("/listen")[0].split("#")

        def now():
            try:
                with urllib.request.urlopen(urllib.request.Request(url + "api/now", headers={"X-Token": token})) as r:
                    return json.loads(r.read())["current"]
            except OSError:
                return None
        assert _wait(lambda _: now() == "", 20)
        [child] = [int(p) for p in open(f"/proc/{proc.pid}/task/{proc.pid}/children").read().split()][-1:]
        time.sleep(5)
        os.kill(child, signal.SIGABRT)
        assert _wait(lambda _: "crashed" in (now() or ""), 30)
        assert "Fatal Python error: Aborted" in (tmp_path / "read4u" / "log.txt").read_text()
        assert oct((tmp_path / "read4u" / "log.txt").stat().st_mode & 0o777) == "0o600"
    finally:
        proc.terminate()
        assert proc.wait(10) is not None


def test_trained_weights_become_part_of_the_model():
    import torch
    from read4u.engines import VoxCPMEngine

    class Layer(torch.nn.Linear):  # what voxcpm's LoRALinear does
        def __init__(self):
            super().__init__(16, 8)
            self.lora_A, self.lora_B = torch.nn.Parameter(torch.randn(4, 16)), torch.nn.Parameter(torch.randn(8, 4))
            self.register_buffer("scaling", torch.tensor(.5))

        def forward(self, x):
            y = super().forward(x)
            return y if self.lora_A is None else y + x @ self.lora_A.T @ self.lora_B.T * self.scaling
    model = torch.nn.Sequential(Layer(), torch.nn.ReLU(), torch.nn.Linear(8, 3))
    x = torch.randn(5, 16)
    before = model(x)
    VoxCPMEngine._merge(model)
    assert model[0].lora_A is None and torch.allclose(model(x), before, atol=1e-5)
