import json
import os
import subprocess
import sys
import time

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
    assert config.voice("live", lang="de") == {"engine": "voxcpm"}
    assert config.voice("live", lang="en") == {"engine": "kokoro"}
    (tmp_path / "read4u").mkdir()
    (tmp_path / "read4u" / "config.toml").write_text(
        '[voices.me-de]\nengine = "qwen"\nlang = "German"\n[lang.de]\nstudio = "me-de"\n')
    assert config.voice("studio", lang="de") == {"engine": "qwen", "lang": "German"}
    assert config.voice("live", lang="de") == {"engine": "voxcpm"}  # only studio was overridden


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
    assert look.paragraphs("\n".join([head] + rows)) == [
        {"x": 10, "y": 20, "w": 180, "h": 28, "text": "The quick continued"},
        {"x": 10, "y": 100, "w": 70, "h": 14, "text": 'Hallo "Welt"'},
    ]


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
    assert t["dark"]["card"] == themes.THEMES["marathon"]["dark"]["card"]  # a reference, not a color: skipped
    (tmp_path / "read4u").mkdir()
    (tmp_path / "read4u" / "theme.toml").write_text(
        'radius = 6\nfont = "Inter"\n[dark]\naccent = "#FF8800"\nbg = "red; } body { x"\n')
    t = themes.resolve("custom")
    assert t["dark"]["accent"] == "#FF8800" and t["dark"]["bg"] == themes.THEMES["material"]["dark"]["bg"]
    assert t["radius"] == 6 and t["font"] == "Inter" and t["light"] == t["dark"]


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
    import torch
    from read4u import engines
    encoded, steps, caches = [], [], []

    class LM:
        def setup_cache(self, batch, length, device, dtype):
            caches.append(length)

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
    assert len(encoded) == 3 and caches == [2048] * 6
    assert steps == [10, 10, 5, 5, 12, 12]
