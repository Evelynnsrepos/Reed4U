"""Speech engines. Each has `rate` (Hz) and `synth(sentence) -> float32 mono numpy array`.

Heavy libraries are imported inside each engine, so only the engines you use need installing
(`uv sync --extra pocket`, `--extra chatterbox`, `--extra voxcpm`, `--extra qwen`; add `--extra rocm` for an
AMD GPU). `quality` is best, balanced or fast; engines with nothing to trade ignore it."""
import gc
import io
import json
import os
import re
import sys
import time
import wave
import zlib
from contextlib import contextmanager, nullcontext
from functools import lru_cache
from pathlib import Path
from weakref import WeakSet, WeakValueDictionary

import numpy as np

from . import card, config, digits, english
from .textprep import came_from, respell


def _device(want: str = "auto") -> str:
    if want != "auto":
        return want
    import torch
    return "cuda" if torch.cuda.is_available() else "cpu"  # ROCm builds of torch also report "cuda"


def _mono(wav) -> np.ndarray:
    a = wav.detach().float().cpu().numpy() if hasattr(wav, "detach") else np.asarray(wav, dtype=np.float32)
    return a.reshape(-1).astype(np.float32)


def wav_bytes(audio: np.ndarray, rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def stretch(x: np.ndarray, speed: float, rate: int) -> np.ndarray:
    """Same voice, same pitch, other tempo (WSOLA): overlap 40 ms frames, each shifted by up to 10 ms to
    where it lines up best with the one before."""
    win = int(rate * .04) // 2 * 2
    hop, reach = win // 2, int(rate * .01)
    if len(x) < 2 * win:
        return x
    n = int(len(x) / speed)
    src = np.pad(x, (0, win + hop + reach))
    fade = np.hanning(win + 1)[:-1].astype(np.float32)  # two of them, half a window apart, add up to 1
    out = np.zeros(n + 2 * win, np.float32)
    out[:hop] = src[:hop]
    out[hop:win] = src[hop:win] * fade[hop:]
    prev = 0
    for at in range(hop, n, hop):
        want = src[prev + hop:prev + win]  # what would follow if nothing were cut
        lo = min(max(0, int(at * speed) - reach), len(x))
        area = src[lo:lo + 2 * reach + hop]
        power = np.cumsum(np.concatenate([[0], area.astype(np.float64) ** 2]))
        fit = np.correlate(area, want, "valid") / np.sqrt(power[hop:] - power[:-hop] + 1e-6)
        prev = lo + int(np.argmax(fit))
        out[at:at + win] += src[prev:prev + win] * fade
    return out[:n]


def pitched(x: np.ndarray, factor: float) -> np.ndarray:
    """Higher (factor over 1) and that much shorter, like a tape that runs faster."""
    n = round(len(x) / factor)
    if not n:
        return x
    return (np.fft.irfft(np.fft.rfft(x)[:n // 2 + 1], n) * (n / len(x))).astype(np.float32)


def tone(x: np.ndarray, rate: int, bass: float, treble: float) -> np.ndarray:
    """Louder or softer below about 250 Hz and above about 3000 Hz, in decibels."""
    f = np.fft.rfftfreq(len(x), 1 / rate)
    db = bass / (1 + (f / 250) ** 2) + treble * f ** 2 / (f ** 2 + 3000 ** 2)
    return np.fft.irfft(np.fft.rfft(x) * 10 ** (db / 20), len(x)).astype(np.float32)


def even(x: np.ndarray) -> np.ndarray:
    """The voices come out up to 18 decibels apart. This makes them equally loud, at the level of an audiobook."""
    top = np.abs(x).max(initial=0)
    if top < 1e-3:  # silence
        return x
    level = np.sqrt(np.mean(x[np.abs(x) > .05 * top] ** 2))
    return x * np.float32(min(.11 / level, .7 / top))


def pause(engine, seconds: float) -> float:
    """A pause between two sentences, as long as this voice is set to make it."""
    return seconds * getattr(engine, "tune", {}).get("pause", 1)


@contextmanager
def gently(engine, limit: int):
    """Keep the graphics card busy at most `limit` percent of the time: after each piece of work it is free
    for as long as that takes, so the desktop and games get their turn."""
    torch = sys.modules.get("torch")
    if limit >= 100 or not torch or not torch.cuda.memory_allocated():  # this voice isn't on the graphics card
        yield
        return
    start = time.perf_counter()

    def rest(*_):
        nonlocal start
        torch.cuda.synchronize()  # torch only queues the work; wait until it is done
        # at most a second: a first sentence also waits for things that aren't the graphics card's work
        time.sleep(min((time.perf_counter() - start) * (100 / limit - 1), 1))
        start = time.perf_counter()
    hooks = [part.register_forward_hook(rest) for part in engine.steps()]
    try:
        yield
        rest()
    finally:
        for hook in hooks:
            hook.remove()


def speak(engine, sentence: str, speed: float = 1.0, gpu_limit: int = 100, lang: str = "", mood: dict | None = None) -> tuple[np.ndarray, list]:
    """synth() with the words of [say] the way you want them, at a reading speed: Kokoro talks faster by itself up to a point, the rest is stretched.
    On top comes what you changed about this voice ([tune] in config.toml), and the mood of a comic's bubble.
    Also when each word starts, [(seconds, position in the sentence)]; empty if the voice can't tell."""
    tune = getattr(engine, "tune", {})
    if mood:
        tune = {**tune, "speed": tune.get("speed", 1) * mood.get("speed", 1), "pitch": tune.get("pitch", 0) + mood.get("pitch", 0),
                "volume": tune.get("volume", 1) * mood.get("volume", 1)}
    speed *= tune.get("speed", 1)
    pitch = 2 ** (tune.get("pitch", 0) / 12)
    own = min(max(speed, .7), 1.5) if hasattr(engine, "tempo") else 1.0
    if hasattr(engine, "tempo"):
        engine.tempo = own
    engine.words = []
    if not engine.numbers:
        sentence = digits.spoken(sentence, lang, config.sayings())
    spoken, pieces = respell(sentence, config.sayings())
    with gently(engine, gpu_limit):
        audio = engine.synth(spoken)
    rest = speed / own
    if abs(rest / pitch - 1) >= .01:
        audio = stretch(audio, rest / pitch, engine.rate)
    if pitch != 1:
        audio = pitched(audio, pitch)
    if len(audio) and (tune.get("bass") or tune.get("treble")):
        audio = tone(audio, engine.rate, tune.get("bass", 0), tune.get("treble", 0))
    audio = even(audio)
    if "volume" in tune and len(audio):
        audio = audio * min(tune["volume"], 1 / max(np.abs(audio).max(), 1e-6))  # as loud as it gets without distortion
    return audio, [(t / rest, came_from(at, pieces)) for t, at in engine.words]


def _path(p):
    return str(Path(p).expanduser()) if p else None


class Engine:
    numbers = False  # says 1,204 right by itself; for the others `speak` writes numbers out in `lang`
    tune = {}  # what was changed about this voice, see config.SETTINGS; read again for every sentence

    def own(self, *names) -> dict:
        return {k: self.tune[k] for k in names if k in self.tune}

    def steps(self) -> list:
        """The part of the model that runs many times per sentence, where gently() can let go of the graphics card."""
        return []


def join(said: list[tuple[str, np.ndarray]], rate: int) -> np.ndarray:
    """One sentence from pieces spoken apart: equally loud, without the silence each one starts and ends with."""
    if len(said) < 2:
        return said[0][1] if said else np.zeros(0, np.float32)
    out, loud = [], None
    for i, (text, x) in enumerate(said):
        heard = np.flatnonzero(np.abs(x) > .03 * np.abs(x).max(initial=0))
        if not len(heard):
            continue
        edge = int(.03 * rate)  # soft consonants
        first, last = max(0, heard[0] - edge), heard[-1] + edge
        level = np.sqrt(np.mean(x[first:last] ** 2))
        loud = loud or level
        x = x * np.clip(loud / level, .5, 2)
        x = x[first if out else 0:last if i < len(said) - 1 else None]
        out.append(x)
        if i < len(said) - 1:
            out.append(np.zeros(int((.05 if text[-1].isalnum() else .18) * rate), x.dtype))
    return np.concatenate(out).astype(np.float32) if out else np.zeros(0, np.float32)


class KokoroEngine(Engine):
    """Kokoro 82M (Apache 2.0): no cloning, fast on CPU. The live voice for hotkey reads."""
    rate = 24000
    numbers = True
    tempo = 1.0  # the reading speed, on top of the voice's own `speed` (see speak)
    _models = WeakValueDictionary()  # device -> the model: the voices of all languages share one

    def __init__(self, voice: str = "af_heart", speed: float = 1.0, lang: str | None = None, device: str = "auto", **_):
        from kokoro import KPipeline
        lang = lang or voice[0]  # af_* American, bf_* British, ef_* Spanish, ...
        try:
            self.pipe = KPipeline(lang_code=lang, repo_id="hexgrad/Kokoro-82M", model=self._models.get(device, True),
                                  device=None if device == "auto" else device)
        except ImportError as e:
            extra = {"j": "ja", "z": "zh"}.get(lang)
            if not extra:
                raise
            raise SystemExit(f"r4u: this language needs one more part. Add it in the Read4U window: Voices, More languages (or READ4U_EXTRA={extra}) ({e})") from None
        self._models[device] = self.pipe.model
        self.voice, self.speed = voice, speed

    def mixed(self):
        other, share = self.tune.get("mix_with"), self.tune.get("mix")
        if not (other and share):
            return self.voice
        return self.pipe.load_voice(self.voice) * (1 - share) + self.pipe.load_voice(other) * share

    def synth(self, sentence: str) -> np.ndarray:
        import torch
        parts, self.words, at, secs = [], [], 0, 0.0
        # AMD's MIOpen can't build Kokoro's LSTMs: the ROCm wheels lack a rocRAND header it needs
        with torch.backends.cudnn.flags(enabled=False) if torch.version.hip else nullcontext():
            for r in self.pipe(sentence, voice=self.mixed(), speed=self.speed * self.tempo):
                if r.audio is None:
                    continue
                for t in r.tokens or []:  # English only; the other languages come without timing
                    found = sentence.find(t.text, at)
                    if found >= 0 and t.start_ts is not None and any(c.isalnum() for c in t.text):
                        self.words.append((secs + t.start_ts, found))
                        at = found + len(t.text)
                parts.append(_mono(r.audio))
                secs += len(parts[-1]) / self.rate
        return np.concatenate(parts) if parts else np.zeros(0, np.float32)


class PocketEngine(Engine):
    """Kyutai Pocket TTS (code MIT, 100M): faster than real time on two processor cores, also in German.
    Clones from a clip, but its cloning weights need a free Hugging Face login (the error says how)."""
    LANGS = {"en": "english", "de": "german", "fr": "french", "es": "spanish", "it": "italian",
             "pt": "portuguese", "nl": "dutch"}

    def __init__(self, ref: str | None = None, voice: str | None = None, lang: str = "en",
                 quality: str = "best", **_):
        import torch
        n = torch.get_num_threads()
        from pocket_tts import TTSModel
        from pocket_tts.default_parameters import get_default_voice_for_language
        torch.set_num_threads(n)  # importing it sets 1 for the whole process, which would slow the other voices
        language = self.LANGS.get(lang, lang)
        # the 24-layer models sound better and take longer; English has only an older one
        big = quality == "best" and language in self.LANGS.values() and language != "english"
        self.model = TTSModel.load_model(language=language + "_24l" if big else language, quantize=quality == "fast")
        self.german, self.quality = language == "german", quality
        self.normal = {}
        self.english = None  # the English model, loaded with the first English phrase in a German text
        self.pick(Path(_path(ref)) if ref else voice or get_default_voice_for_language(language))
        self.rate = self.model.sample_rate

    def pick(self, voice: str | Path):
        self.speaker, self.english_voice = voice, None
        self.voice = self.model.get_state_for_audio_prompt(voice)

    def _english(self) -> bool:
        """Can this speaker talk English? Loads what it takes."""
        if self.english is not False and self.english_voice is None:
            try:
                if self.english is None:
                    from pocket_tts import TTSModel
                    self.english = TTSModel.load_model(language="english", quantize=self.quality == "fast")
                self.english_voice = self.english.get_state_for_audio_prompt(self.speaker)
            except Exception as e:  # never downloaded and now offline, say: a German accent beats silence
                print(f"read4u: no English for this voice ({e})", file=sys.stderr)
                self.english = False
        return bool(self.english)

    def _say(self, model, voice, text: str) -> np.ndarray:
        if model not in self.normal:  # a language may have its own
            self.normal[model] = model.temp, model.eos_threshold
        temp, eos = self.normal[model]
        model.temp = self.tune.get("temp", temp)
        model.sampler_decode_steps = int(self.tune.get("steps", 1))
        model.eos_threshold = self.tune.get("eos_threshold", eos)
        model.noise_clamp = self.tune.get("noise_clamp")
        return _mono(model.generate_audio(voice, text))

    def synth(self, sentence: str) -> np.ndarray:
        import torch
        n = torch.get_num_threads()
        torch.set_num_threads(1)  # it runs two threads of its own; more per thread only slows it down
        try:
            if not self.german:
                return self._say(self.model, self.voice, sentence)
            said = []
            for text, is_english in english.pieces(sentence):
                if is_english and self._english():
                    said.append((text, self._say(self.english, self.english_voice, text)))
                else:
                    said.append((text, self._say(self.model, self.voice, english.respell(text))))
            return join(said, self.rate)
        finally:
            torch.set_num_threads(n)


class ChatterboxEngine(Engine):
    """Chatterbox (MIT): clones from a ~10 s clip. variant: turbo (English), nano (CPU), multilingual."""

    def __init__(self, ref: str | None = None, variant: str = "turbo", lang: str = "en",
                 device: str = "auto", **_):
        dev = _device(device)
        if variant == "multilingual":
            from chatterbox.mtl_tts import ChatterboxMultilingualTTS
            self.model = ChatterboxMultilingualTTS.from_pretrained(device=dev, t3_model="v3")
            self.kw = {"language_id": lang}
        else:
            from chatterbox.tts_turbo import ChatterboxTurboTTS
            self.model = ChatterboxTurboTTS.from_pretrained(device=dev, nano=variant == "nano")
            self.kw = {}
        if ref:
            self.kw["audio_prompt_path"] = _path(ref)
        self.rate = self.model.sr

    def steps(self) -> list:
        return [self.model.t3.tfmr]

    def synth(self, sentence: str) -> np.ndarray:
        return _mono(self.model.generate(sentence, **self.kw, **self.own(
            "exaggeration", "cfg_weight", "temperature", "top_p", "min_p", "repetition_penalty", "top_k")))


def _padded(decode, step: int = 128):
    """Run a causal audio decoder on lengths rounded up to `step` and cut the extra off. ROCm compiles its
    kernels anew for every input length (about 25 s), so only a few lengths may ever reach it."""
    from torch.nn.functional import pad

    def run(z, *args, **kw):
        n = z.shape[-1]
        full = n + -n % step
        out = decode(pad(z, (0, full - n)), *args, **kw)
        return out[..., :out.shape[-1] * n // full]
    return run


def unbracketed(text: str) -> str:
    """Commas for brackets. VoxCPM2 takes "(...)" for a note on how to speak: it skips the words and trips over the next."""
    text = re.sub(r"(?<=\w)[(\[](\w*)[)\]]", r"\1", text)  # word(s)
    text = re.sub(r"^\W*[(\[]|(?<=[.!?…\"'”’])[)\]]|[)\]](?=\s*(?:[.,;:!?…)\]]|$))", "", text)
    text = re.sub(r"\s*[(\[]\s*", ", ", text)
    return re.sub(r"[)\]]", ",", text)


class VoxCPMEngine(Engine):
    """VoxCPM2 (Apache 2.0, 2B, ~8 GB VRAM): 48 kHz, 30 languages incl. German, clones from a clip.
    With ref_text (the clip's transcript) it uses the higher-fidelity prompt mode, which also copies the clip's melody.
    lively_ref, lively_text = the same voice in a livelier clip, used instead unless the voice's own `lively` is 0.
    style = "a calm, warm female narrator" designs a voice from words (no clip needed).
    lora = a folder with what it learned from many recordings of a voice (see recordings.py).
    Every step costs time: `quality` picks how many, `steps` in the voice's own settings wins."""
    STEPS = {"best": 10, "balanced": 7, "fast": 5}
    _models = WeakValueDictionary()  # one for all languages and clips: two don't fit on most graphics cards

    def __init__(self, ref: str | None = None, ref_text: str | None = None, style: str | None = None,
                 model: str = "openbmb/VoxCPM2", steps: int | None = None, cfg: float = 2.0, seed: int = 42,
                 device: str = "auto", quality: str = "best", lora: str | None = None,
                 lively_ref: str | None = None, lively_text: str | None = None, **_):
        key = (model, device, lora)
        self.model = self._models.get(key) or self._load(model, device, lora)
        self._models[key] = self.model
        self.rate = self.model.tts_model.sample_rate
        self.kw = {"cfg_value": cfg, "inference_timesteps": steps or self.STEPS[quality]}
        self.seed = seed
        self.pick(style)
        if ref:
            self.kw["reference_wav_path"] = _path(ref)
            if ref_text:
                self.kw.update(prompt_wav_path=_path(ref), prompt_text=ref_text)
        self.lively = {"reference_wav_path": lively_ref, "prompt_wav_path": lively_ref, "prompt_text": lively_text} if lively_ref else {}

    @classmethod
    def _load(cls, name: str, device: str, lora: str | None):
        import torch
        from voxcpm import VoxCPM
        _empty()  # the one before, which its cached methods still hold on to
        rocm = bool(torch.version.hip) and torch.cuda.is_available() and device != "cpu"
        # torch.compile gains nothing on ROCm and adds two minutes to loading
        trained = {}
        if lora:  # voxcpm 2.0.3 doesn't read the sizes that belong to the weights by itself
            from voxcpm.model.voxcpm2 import LoRAConfig
            sizes = json.loads((Path(_path(lora)) / "lora_config.json").read_text())["lora_config"]
            trained = {"lora_weights_path": _path(lora), "lora_config": LoRAConfig(**sizes)}
        model = VoxCPM.from_pretrained(name, load_denoiser=False, optimize=not rocm, device=device, **trained)
        tts = model.tts_model
        if rocm:
            cls._tune_for_rocm(tts)
        if rocm or tts.device == "cpu":  # not where torch.compile has already compiled against the full cache
            cls._shrink_cache(tts)
            if lora:
                cls._merge(tts)
        tts.build_prompt_cache = lru_cache(4)(tts.build_prompt_cache)  # else it encodes the clip for every sentence
        return model

    def steps(self) -> list:
        return [self.model.tts_model.feat_decoder.estimator]

    def pick(self, style: str | None):
        self.prefix = f"({style})" if style else ""

    @staticmethod
    def _tune_for_rocm(tts):
        """Settings found by timing an RX 6750 XT."""
        import torch
        tts.config.dtype = "float16"  # RX 6000 cards run bfloat16 at about a third of the speed
        tts.to(torch.float16)
        tts.audio_vae.to(torch.float32)
        tts.audio_vae.decode = _padded(tts.audio_vae.decode)

    @staticmethod
    def _shrink_cache(tts):
        """Every step scans the whole cache, and 8192 is far more than a sentence. So it is smaller, and only the part
        that is in use counts, in blocks of 256."""
        def used(cache, layer):
            return lambda i: [x[:, :, :-(-cache.current_length // 256) * 256] for x in layer(i)]
        for lm in (tts.base_lm, tts.residual_lm):
            lm.setup_cache(1, 2048, tts.device, tts._dtype())
            lm.kv_cache.get_layer_cache = used(lm.kv_cache, lm.kv_cache.get_layer_cache)

    @staticmethod
    def _merge(tts):
        """Adds what was trained to the model's own weights. Kept apart it sounds the same, but every layer computes three times."""
        for part in tts.modules():
            if getattr(part, "lora_A", None) is not None:
                learned = part.lora_B.data.float() @ part.lora_A.data.float() * part.scaling.float()
                part.weight.data = (part.weight.data.float() + learned).to(part.weight.dtype)
                part.lora_A = part.lora_B = None

    def synth(self, sentence: str) -> np.ndarray:
        import torch
        kw = dict(self.kw)
        if "cfg" in self.tune:
            kw["cfg_value"] = self.tune["cfg"]
        if "steps" in self.tune:
            kw["inference_timesteps"] = int(self.tune["steps"])
        if self.tune.get("lively", 1):
            kw.update(self.lively)
        seed = int(self.tune.get("seed", self.seed))  # keeps a designed voice steadier from sentence to sentence
        if "reference_wav_path" in kw:  # a clip does that by itself, and one seed makes the sentences too alike
            seed += zlib.crc32(sentence.encode())
        torch.manual_seed(seed)
        return _mono(self.model.generate(text=self.prefix + unbracketed(sentence), **kw))


class QwenEngine(Engine):
    """Qwen3-TTS 1.7B Base (Apache 2.0): clones from ~3 s plus its transcript, German included."""

    def __init__(self, ref: str | None = None, ref_text: str | None = None, lang: str = "English",
                 model: str = "Qwen/Qwen3-TTS-12Hz-1.7B-Base", device: str = "auto", **_):
        if not (ref and ref_text):
            raise SystemExit("r4u: the qwen engine needs ref (a voice clip) and ref_text (what it says)")
        import torch
        from qwen_tts import Qwen3TTSModel
        dev = _device(device)
        # sdpa, not flash_attention_2: flash-attn isn't built for AMD/ROCm or CPU
        self.model = Qwen3TTSModel.from_pretrained(
            model, device_map="cuda:0" if dev == "cuda" else dev,
            dtype=torch.bfloat16 if dev == "cuda" else torch.float32, attn_implementation="sdpa")
        self.prompt = self.model.create_voice_clone_prompt(ref_audio=_path(ref), ref_text=ref_text)
        self.lang = lang
        self.rate = None

    def steps(self) -> list:
        return [self.model.model.talker.model]

    def synth(self, sentence: str) -> np.ndarray:
        wavs, self.rate = self.model.generate_voice_clone(
            text=sentence, language=self.lang, voice_clone_prompt=self.prompt,
            **self.own("temperature", "top_p", "top_k", "repetition_penalty"))
        return _mono(wavs[0])


class SilentEngine(Engine):
    """For tests and machines without a voice: 30 ms of silence per word."""
    rate = 24000
    numbers = True

    def __init__(self, **_):
        pass

    def synth(self, sentence: str) -> np.ndarray:
        self.words = [(i * .03, m.start()) for i, m in enumerate(re.finditer(r"\S+", sentence))]
        return np.zeros(int(self.rate * 0.03) * len(self.words), np.float32)


ENGINES = {"kokoro": KokoroEngine, "pocket": PocketEngine, "chatterbox": ChatterboxEngine, "voxcpm": VoxCPMEngine,
           "qwen": QwenEngine, "silent": SilentEngine}


_big = WeakSet()  # the engines that are on the graphics card and need most of it


def beside(engine, opts: dict) -> bool:
    """Can `engine` stay loaded when the voice `opts` (from config.voice) comes?"""
    if engine not in _big or not card.needs(opts["engine"], opts.get("device", "auto")):
        return True
    return opts["engine"] == "voxcpm" and getattr(engine, "key", None) == (
        opts.get("model", "openbmb/VoxCPM2"), opts.get("device", "auto"), opts.get("lora"))


def _empty():
    torch = sys.modules.get("torch")
    for name in ("_AMDSMI_ERR", "_PYNVML_ERR"):  # torch keeps these for good, and with them the calls that were loading a voice
        if error := torch and getattr(torch.cuda, name, None):
            error.__traceback__ = None
    gc.collect()
    if torch:
        torch.cuda.empty_cache()


def free():
    """Give back the memory of engines that nobody uses any more (torch keeps it for itself otherwise), and the card."""
    _empty()
    if not _big:
        card.leave()


def load(name: str | None = None, **opts):
    name = os.environ.get("READ4U_ENGINE") or name or "kokoro"
    if name not in ENGINES:
        raise SystemExit(f"r4u: unknown engine {name!r} ({', '.join(ENGINES)})")
    threads, tune = opts.pop("threads", 0), opts.pop("tune", {})
    if threads and name != "silent":
        import torch
        torch.set_num_threads(threads)
    big = card.needs(name, opts.get("device", "auto"))
    if big:
        card.wait()
    try:
        engine = ENGINES[name](**opts)
    except BaseException:
        if not _big:
            card.leave()
        raise
    if big:
        _big.add(engine)
    engine.tune = tune
    if getattr(engine, "rate", None) is None:  # Qwen reports its rate with the first clip
        engine.synth("Ready.")
    return engine
