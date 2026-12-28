"""Record the livelier clips of the VoxCPM2 voices into read4u/samples. Only missing ones are made: delete a file to redo it.

    uv run --extra voxcpm python scripts/make_lively.py

They read books, so a clip needs a wide melody, the same speaker as the calm sample and a silent background. Mia's and Walter's
came out much higher than their calm voices, and Luna is for falling asleep, so they have none. TAKES has
the random seed that gave that for each sentence. Another computer or torch may need other ones: listen before you commit."""
import re

import numpy as np
import soundfile
import torch

from read4u import engines, ui

ACT = "(an actor performing a story, strong emotion, big changes in pitch, pace and volume)"
TAKES = {"en": {"Clara": (4194004664, 753951373, 2501271951, 3637357725), "Arthur": (1, 4, 1, 3)},
         "de": {"Clara": (4, 1, 2, 4), "Arthur": (1, 3, 4, 3)}}

engine = None
for style, name in ui.STYLES.items():
    for lang, takes in TAKES.items():
        label = f"voxcpm:{style}"
        out = ui.sample(label, lang, "lively")
        if name not in takes or out.exists():
            continue
        engine = engine or engines.VoxCPMEngine()
        rate, clip = engine.rate, []
        # a question and its answer in one go; more than about 6 seconds at once adds a whistling noise
        for sentence, take in zip(re.split(r"(?<=[!.]) ", ui.LIVELY[lang]), takes[name]):
            torch.manual_seed(take)
            x = engines.even(engines._mono(engine.model.generate(
                text=ACT + sentence, reference_wav_path=str(ui.sample(label, lang)), cfg_value=2.0, inference_timesteps=10)))
            loud = np.flatnonzero(np.abs(x) > .03 * np.abs(x).max())
            clip += [x[max(0, loud[0] - rate // 30):loud[-1] + rate // 10], np.zeros(int(.35 * rate), np.float32)]
        # it ends in silence, or its last word spills into the first sentence
        soundfile.write(out, np.concatenate(clip), rate, format="MP3", bitrate_mode="VARIABLE", compression_level=.5)
        print(out, flush=True)
