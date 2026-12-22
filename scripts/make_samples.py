"""Record the voice samples for `r4u setup` into read4u/samples. Only missing ones are made: delete a file to redo it.

    uv run --extra pocket --extra voxcpm python scripts/make_samples.py [LANGUAGE ...]
"""
import io
import sys

import soundfile

from read4u import ui

preview = ui.Preview()
todo = [(label, lang) for lang in sys.argv[1:] or ui.LANGS for label in ui.presets(lang) if not ui.sample(label, lang).exists()]
for label, lang in sorted(todo, key=lambda x: (x[0].split(":")[0], x[1])):  # one engine after the other
    out = ui.sample(label, lang)
    try:
        audio, rate = soundfile.read(io.BytesIO(preview.wav(label, lang, ui.SAMPLES[lang])))
    except (Exception, SystemExit) as e:
        print(f"{label} ({lang}): {e}", file=sys.stderr)
        continue
    out.parent.mkdir(parents=True, exist_ok=True)
    soundfile.write(out, audio, rate, format="MP3", bitrate_mode="VARIABLE", compression_level=.5)
    print(f"{out}: {len(audio) / rate:.1f} s, peak {abs(audio).max():.2f}", flush=True)
