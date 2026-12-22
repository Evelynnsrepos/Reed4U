"""Speech engines. Each has `rate` (Hz) and `synth(sentence) -> float32 mono numpy array`.

Heavy libraries are imported inside each engine, so only the engines you use need installing
(`uv sync --extra chatterbox`, `--extra voxcpm`, `--extra qwen`)."""
import os
from pathlib import Path

import numpy as np


def _device(want: str = "auto") -> str:
    if want != "auto":
        return want
    import torch
    return "cuda" if torch.cuda.is_available() else "cpu"  # ROCm builds of torch also report "cuda"


def _mono(wav) -> np.ndarray:
    a = wav.detach().float().cpu().numpy() if hasattr(wav, "detach") else np.asarray(wav, dtype=np.float32)
    return a.reshape(-1).astype(np.float32)


def _path(p):
    return str(Path(p).expanduser()) if p else None


class KokoroEngine:
    """Kokoro 82M (Apache 2.0): no cloning, fast on CPU. The live voice for hotkey reads."""
    rate = 24000

    def __init__(self, voice: str = "af_heart", speed: float = 1.0, lang: str = "a", **_):
        from kokoro import KPipeline
        self.pipe = KPipeline(lang_code=lang)
        self.voice, self.speed = voice, speed

    def synth(self, sentence: str) -> np.ndarray:
        parts = [_mono(audio) for _, _, audio in self.pipe(sentence, voice=self.voice, speed=self.speed)
                 if audio is not None]
        return np.concatenate(parts) if parts else np.zeros(0, np.float32)


class ChatterboxEngine:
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

    def synth(self, sentence: str) -> np.ndarray:
        return _mono(self.model.generate(sentence, **self.kw))


class VoxCPMEngine:
    """VoxCPM2 (Apache 2.0, 2B, ~8 GB VRAM): 48 kHz, 30 languages incl. German, clones from a clip.
    With ref_text (the clip's transcript) it uses the higher-fidelity prompt mode."""

    def __init__(self, ref: str | None = None, ref_text: str | None = None,
                 model: str = "openbmb/VoxCPM2", steps: int = 10, cfg: float = 2.0, **_):
        from voxcpm import VoxCPM
        self.model = VoxCPM.from_pretrained(model, load_denoiser=False)
        self.rate = self.model.tts_model.sample_rate
        self.kw = {"cfg_value": cfg, "inference_timesteps": steps}
        if ref:
            self.kw["reference_wav_path"] = _path(ref)
            if ref_text:
                self.kw.update(prompt_wav_path=_path(ref), prompt_text=ref_text)

    def synth(self, sentence: str) -> np.ndarray:
        return _mono(self.model.generate(text=sentence, **self.kw))


class QwenEngine:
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

    def synth(self, sentence: str) -> np.ndarray:
        wavs, self.rate = self.model.generate_voice_clone(
            text=sentence, language=self.lang, voice_clone_prompt=self.prompt)
        return _mono(wavs[0])


class SilentEngine:
    """For tests and machines without a voice: 30 ms of silence per word."""
    rate = 24000

    def __init__(self, **_):
        pass

    def synth(self, sentence: str) -> np.ndarray:
        return np.zeros(int(self.rate * 0.03) * len(sentence.split()), np.float32)


ENGINES = {"kokoro": KokoroEngine, "chatterbox": ChatterboxEngine, "voxcpm": VoxCPMEngine,
           "qwen": QwenEngine, "silent": SilentEngine}


def load(name: str | None = None, **opts):
    name = os.environ.get("READ4U_ENGINE") or name or "kokoro"
    if name not in ENGINES:
        raise SystemExit(f"r4u: unknown engine {name!r} ({', '.join(ENGINES)})")
    engine = ENGINES[name](**opts)
    if getattr(engine, "rate", None) is None:  # Qwen reports its rate with the first clip
        engine.synth("Ready.")
    return engine
