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


def test_daemon_rejects_bad_token(running_daemon):
    import socket
    port = json.loads(daemon.state_file().read_text())["port"]
    with socket.create_connection(("127.0.0.1", port)) as s:
        s.sendall(b'{"cmd": "say", "text": "hi", "token": "nope"}\n')
        assert json.loads(s.makefile().readline())["error"] == "bad token"


def test_config_profiles(tmp_path, monkeypatch):
    from read4u import config
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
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
    assert len(out) == 3 * 720 * 2  # 3 words x 30 ms at 24 kHz x 2 bytes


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
        if name == "voxcpm":
            raise ImportError("voxcpm")
        return name
    monkeypatch.setattr(engines, "load", load)
    assert daemon.Speaker().engine("de") == "kokoro"
