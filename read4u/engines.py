"""Speech engines. Each has `rate` (Hz) and `synth(sentence) -> float32 mono numpy array`."""
import os

import numpy as np


class KokoroEngine:
    """Default voice: Kokoro 82M (Apache 2.0), fast on CPU, 24 kHz."""
    rate = 24000

    def __init__(self, voice: str = "af_heart", speed: float = 1.0, lang: str = "a"):
        from kokoro import KPipeline  # heavy import: only when the engine is really used
        self.pipe = KPipeline(lang_code=lang)
        self.voice, self.speed = voice, speed

    def synth(self, sentence: str) -> np.ndarray:
        parts = [np.asarray(audio, dtype=np.float32)
                 for _, _, audio in self.pipe(sentence, voice=self.voice, speed=self.speed)
                 if audio is not None]
        return np.concatenate(parts) if parts else np.zeros(0, np.float32)


class SilentEngine:
    """For tests and machines without a voice: 30 ms of silence per word."""
    rate = 24000

    def synth(self, sentence: str) -> np.ndarray:
        return np.zeros(int(self.rate * 0.03) * len(sentence.split()), np.float32)


def load(name: str | None = None, **kw):
    name = name or os.environ.get("READ4U_ENGINE", "kokoro")
    if name == "silent":
        return SilentEngine()
    if name == "kokoro":
        return KokoroEngine(**kw)
    raise SystemExit(f"r4u: unknown engine {name!r} (kokoro, silent)")
