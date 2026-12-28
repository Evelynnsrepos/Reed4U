"""A voice from long recordings: someone reads the script (read4u/scripts), this finds each line in the audio,
clones from the best of it, and with a good graphics card trains VoxCPM2 on all of it (a LoRA).

voices/NAME/ next to the config holds everything: originals/ as they came, clips/ one per line, clips.json,
trained/ the LoRA. The window runs `python -m read4u.recordings NAME` for the long part, as a process of its own
so that it can be stopped and the graphics card is free again afterwards."""
import io
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from difflib import SequenceMatcher
from html import escape
from pathlib import Path

import numpy as np

from . import card
from .engines import free, wav_bytes

LANGS = ("de", "en")
LISTENER = "openai/whisper-large-v3-turbo"  # writes down what is said, to find the lines of the script
RATE = 48000
ALIKE = .8      # how much of a line has to be recognized: numbers are written differently, so not all of it
ENOUGH = 30     # clips from which training makes sense
EPOCHS, STEP = 3, 8  # over all clips; clips per training step
MEMORY = 10 << 30  # of the graphics card


def lines(lang: str) -> list[tuple[int, str]]:
    """The script: (part, line)."""
    out, part = [], 0
    for line in Path(__file__).with_name("scripts").joinpath(f"{lang}.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            part += 1
        elif line.strip():
            out.append((part, line.strip()))
    return out


def page() -> str:
    """The script with instructions, to print or to send to whoever reads it."""
    out = []
    for lang in LANGS:
        text, n, k = Path(__file__).with_name("scripts").joinpath(f"{lang}.txt").read_text(encoding="utf-8"), 0, 0
        for line in filter(None, map(str.strip, text.splitlines())):
            if line.startswith("# "):
                n, k = n + 1, 0
                word = {"de": "Dateiname", "en": "File name"}[lang]
                out.append(f'<h2 lang="{lang}"><small>{word}: {lang}-{n:02}</small>{escape(line[2:])}</h2>')
            else:
                k += 1
                out.append(f'<p class="line" lang="{lang}"><i>{k}</i><span>{escape(line)}</span></p>')
    return Path(__file__).with_name("scripts").joinpath("page.html").read_text(encoding="utf-8").replace("<!-- parts -->", "".join(out))


def decode(data: bytes) -> np.ndarray:
    """Any recording as 48 kHz mono."""
    import soundfile
    try:
        audio, rate = soundfile.read(io.BytesIO(data), dtype="float32", always_2d=True)
        audio = audio.mean(axis=1)
        return audio if rate == RATE else _resample(audio, RATE, rate)
    except soundfile.LibsndfileError:
        pass
    if not shutil.which("ffmpeg"):  # iPhones record in a format that neither soundfile nor every browser reads
        raise ValueError("Read4U can't open this kind of recording. Save it as WAV, 48000 Hz, and try again.")
    with tempfile.NamedTemporaryFile(delete=False) as f:  # m4a needs a real file, not a pipe
        f.write(data)
    try:
        r = subprocess.run(["ffmpeg", "-v", "error", "-i", f.name, "-vn", "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"],
                           stdin=subprocess.DEVNULL, capture_output=True)
    finally:
        os.unlink(f.name)
    if r.returncode or not r.stdout:
        raise ValueError("That is not a readable recording.")
    return np.frombuffer(r.stdout, np.float32)


def pieces(audio: np.ndarray, rate: int = RATE, quiet: float = .45) -> list[tuple[int, int]]:
    """Where someone speaks: (start, end) between silences of at least `quiet` seconds."""
    hop = rate // 50
    n = len(audio) // hop
    if not n:
        return []
    db = 20 * np.log10(np.sqrt(np.mean(audio[:n * hop].reshape(n, hop) ** 2, axis=1)) + 1e-6)
    low, high = np.percentile(db, 10), np.percentile(db, 95)
    if high - low < 10:  # no silence in it, or nothing but silence
        return [(0, len(audio))] if high > -45 else []
    loud = np.flatnonzero(db > low + .35 * (high - low))
    runs = np.split(loud, np.flatnonzero(np.diff(loud) > quiet * 50) + 1)
    out, margin = [], rate // 10  # soft beginnings and endings of words
    for run in runs:
        if len(run) < 8:  # a click
            continue
        a, b = max(0, run[0] * hop - margin), min(len(audio), (run[-1] + 1) * hop + margin)
        if b - a > 25 * rate and quiet > .2:  # more than the listener hears at once
            out += [(a + x, a + y) for x, y in pieces(audio[a:b], rate, quiet / 2)]
        else:
            out.append((a, b))
    return out


def _plain(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.lower()))


def match(heard: list[str], script: list[str]) -> dict[int, tuple[int, int, float]]:
    """{line: (first piece, last piece, how alike)}. A line can be several pieces, and it can have been read more
    than once: of about equally good takes the last one counts."""
    heard, found = [_plain(h) for h in heard], {}
    for at, line in enumerate(map(_plain, script)):
        takes = []
        for i in range(len(heard)):
            text = ""
            for j in range(i, len(heard)):
                text = f"{text} {heard[j]}".strip()
                if len(text) > 1.3 * len(line):
                    break
                if len(text) < .7 * len(line):
                    continue
                m = SequenceMatcher(None, text, line, autojunk=False)
                if m.quick_ratio() >= ALIKE and (alike := m.ratio()) >= ALIKE:
                    takes.append((i, j, alike))
        if takes:
            best = max(t[2] for t in takes)
            # the last take, and of its cuts the best one
            last = max((t for t in takes if t[2] >= best - .04), key=lambda t: (t[0], t[2]))
            found[at] = max((t for t in takes if t[0] <= last[1] and t[1] >= last[0]), key=lambda t: t[2])
    return found


def _listener():
    import torch
    from transformers import pipeline
    gpu = torch.cuda.is_available()
    return pipeline("automatic-speech-recognition", LISTENER, device="cuda" if gpu else "cpu",
                    dtype=torch.float16 if gpu else torch.float32)


def listen(folder: Path, listener, tell) -> list[dict]:
    """Cut the originals into one clip per line of the script. -> [{file, lang, line, text, secs}]"""
    from .textprep import language
    script = {lang: [text for _, text in lines(lang)] for lang in LANGS}
    files, best = sorted((folder / "originals").glob("*.wav")), {}
    out = folder / "clips"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(mode=0o700)
    for n, f in enumerate(files):
        audio = decode(f.read_bytes())
        parts = pieces(audio)
        heard, lang = [], None
        for k, (a, b) in enumerate(parts):
            tell("listen", (n + k / len(parts)) / len(files))
            kw = {"task": "transcribe", **({"language": lang} if lang else {})}
            said = listener({"raw": _resample(audio[a:b], 16000), "sampling_rate": 16000}, generate_kwargs=kw)["text"]
            heard.append(said)
            if not lang and len(said) > 40:  # one language per file; after that it doesn't have to guess
                lang = language(said) if language(said) in LANGS else None
        lang = language(" ".join(heard))
        if lang not in LANGS:
            continue
        loud = np.sqrt(np.mean(np.concatenate([audio[a:b] for a, b in parts]) ** 2)) + 1e-6
        audio = audio * min(.1 / loud, .97 / (np.abs(audio).max() + 1e-6))  # the same loudness from every file
        for at, (i, j, alike) in match(heard, script[lang]).items():
            a, b = parts[i][0], parts[j][1]
            secs = (b - a) / RATE
            if 1 <= secs <= 30 and alike >= best.get((lang, at), {}).get("alike", 0):
                name = f"{lang}-{at + 1:03}.wav"
                (out / name).write_bytes(wav_bytes(audio[a:b], RATE))
                best[lang, at] = {"file": name, "lang": lang, "line": at, "text": script[lang][at],
                                  "secs": round(secs, 2), "alike": round(alike, 3)}
    clips = [best[k] for k in sorted(best)]
    (folder / "clips.json").write_text(json.dumps(clips, ensure_ascii=False, indent=1), encoding="utf-8")
    return clips


def _resample(audio: np.ndarray, rate: int, before: int = RATE) -> np.ndarray:
    import torch
    from torchaudio.functional import resample
    return resample(torch.from_numpy(np.array(audio, np.float32)), before, rate).numpy()


def reference(clips: list[dict], lang: str) -> list[dict]:
    """The clips to clone from: 10 to 20 seconds of lines that follow each other, as clearly read as possible."""
    own = [c for c in clips if c["lang"] == lang]
    runs = []
    for i in range(len(own)):
        run = [own[i]]
        for c in own[i + 1:]:
            if sum(x["secs"] for x in run) >= 10 or c["line"] != run[-1]["line"] + 1:
                break
            run.append(c)
        secs = sum(x["secs"] for x in run)
        # a long enough run first, then the one that was understood best
        runs.append((min(secs, 10) if secs <= 25 else 0, min(c["alike"] for c in run), -i, run))
    return max(runs)[3] if runs else []


def write_reference(folder: Path, clips: list[dict], lang: str) -> dict:
    """voices/NAME/LANG.wav and what is said in it, as the settings of the voice."""
    run = reference(clips, lang)
    gap = np.zeros(int(.3 * RATE), np.float32)
    audio = [x for c in run for x in (decode((folder / "clips" / c["file"]).read_bytes()), gap)][:-1]
    f = folder / f"{lang}.wav"
    f.write_bytes(wav_bytes(np.concatenate(audio), RATE))
    return {"ref": str(f), "ref_text": " ".join(c["text"] for c in run)}


def can_train() -> bool:
    import torch
    return torch.cuda.is_available() and torch.cuda.get_device_properties(0).total_memory >= MEMORY


def train(folder: Path, clips: list[dict], tell, model: str = "openbmb/VoxCPM2", device: str = "cuda",
          epochs: int = EPOCHS) -> bool:
    """A LoRA for this voice in folder/trained. False if it did not get better than the model as it is."""
    import torch
    from huggingface_hub import snapshot_download
    from safetensors.torch import save_file
    from voxcpm.model.voxcpm2 import LoRAConfig, VoxCPM2Model
    from voxcpm.training.packers import AudioFeatureProcessingPacker
    random.seed(0)
    torch.manual_seed(0)
    path = model if Path(model).is_dir() else snapshot_download(model)
    lora = LoRAConfig(enable_lm=True, enable_dit=True, r=32, alpha=32)
    tts = VoxCPM2Model.from_local(path, optimize=False, device=device, lora_config=lora)
    for lm in (tts.base_lm, tts.residual_lm):
        lm.kv_cache = None  # only for speaking; frees a few hundred MB
    half = torch.float32 if device == "cpu" else torch.bfloat16
    if device != "cpu" and torch.version.hip:  # RX 6000 cards run bfloat16 at about a third of the speed
        half, tts.config.dtype = torch.float16, "float16"
        tts.to(half)
    elif device == "cpu":
        tts.config.dtype = "float32"
        tts.to(half)
    vae = tts.audio_vae.to(torch.float32)
    tts.requires_grad_(False)
    params = [p for name, p in tts.named_parameters() if "lora_" in name]
    for p in params:
        p.data = p.data.float()
        p.requires_grad_(True)
    tts.train()

    # what the model hears of each clip; encoded once
    pack = AudioFeatureProcessingPacker(1, tts.config.max_length, tts.patch_size, tts.feat_dim, vae)
    feats, encode, block = {}, pack.extract_audio_feats, 5 * vae.sample_rate
    for i, c in enumerate(clips):
        tell("train", .1 * i / len(clips))
        wav = torch.from_numpy(_resample(decode((folder / "clips" / c["file"]).read_bytes()), vae.sample_rate))
        n = -(-len(wav) // pack.patch_len)
        # ROCm compiles its kernels anew for every length, so only a few lengths reach it; the encoder is causal
        wav = torch.nn.functional.pad(wav, (0, -len(wav) % block))
        feats[c["file"]] = encode(wav.to(device))[0][:, :n]
    pack.extract_audio_feats = lambda feat: (feat, 0.0)

    def loss(clip, ref=None):
        ids = torch.tensor(tts.text_tokenizer(clip["text"]), dtype=torch.int32, device=device)
        args = (feats[ref["file"]], feats[clip["file"]], ids) if ref else (feats[clip["file"]], ids)
        text, feat, text_mask, audio_mask, loss_mask, labels, *_ = (
            pack.process_tts_data_with_ref if ref else pack.process_tts_data)(*args)
        with torch.autocast(torch.device(device).type, dtype=half, enabled=half is not torch.float32):
            r = tts(text[None], text_mask[None], feat[None], audio_mask[None], loss_mask[None], None, labels[None])
        return r["loss/diff"].float(), r["loss/stop"].float()

    shuffled = random.sample(clips, len(clips))
    held = shuffled[:min(max(len(clips) // 12, 4), 16)]  # never trained on, to see when it stops getting better
    train_on = [c for c in clips if c not in held]

    def check() -> float:
        kept = torch.get_rng_state(), (torch.cuda.get_rng_state() if device != "cpu" else None)
        total = 0.0
        tts.eval()
        with torch.no_grad():
            for i, c in enumerate(held * 4):  # the loss depends on the noise, so always the same noise
                torch.manual_seed(i)
                ref = next(x for x in train_on[i % len(train_on):] + train_on if x["lang"] == c["lang"] or i % 2)
                total += float(loss(c, ref)[0])
        tts.train()
        torch.set_rng_state(kept[0])
        if kept[1] is not None:
            torch.cuda.set_rng_state(kept[1])
        return total / (4 * len(held))

    steps = max(1, epochs * len(train_on) // STEP)
    warm = max(1, steps // 10)
    optimizer = torch.optim.AdamW(params, lr=1e-4, weight_decay=.01)
    schedule = torch.optim.lr_scheduler.LambdaLR(optimizer, lambda s: min((s + 1) / warm, .5 + .5 * np.cos(np.pi * s / steps)))
    scaler = torch.amp.GradScaler(torch.device(device).type, enabled=half is torch.float16)
    start = best = check()
    print(f"before: {start:.4f}", file=sys.stderr)
    keep, queue = None, []
    for step in range(steps):
        for _ in range(STEP):
            if not queue:
                queue = random.sample(train_on, len(train_on))
            clip = queue.pop()
            # some with another recording as the example, the way it is used later
            ref = random.choice([c for c in train_on if c is not clip]) if random.random() < .4 else None
            diff, stop = loss(clip, ref)
            scaler.scale((diff + stop) / STEP).backward()
        scaler.unscale_(optimizer)
        torch.nn.utils.clip_grad_norm_(params, 1.0)
        scaler.step(optimizer)
        scaler.update()
        optimizer.zero_grad(set_to_none=True)
        schedule.step()
        tell("train", .1 + .9 * (step + 1) / steps)
        if (step + 1) % max(1, steps // (2 * epochs)) == 0 or step == steps - 1:
            now = check()
            print(f"step {step + 1} of {steps}: {now:.4f}", file=sys.stderr)
            if now < best:
                best, keep = now, {k: v.detach().cpu().clone() for k, v in tts.get_lora_state_dict().items()}
    if device != "cpu":
        print(f"most memory in use: {torch.cuda.max_memory_allocated() / (1 << 30):.1f} GB", file=sys.stderr)
    if keep is None:
        return False
    new = folder / "trained.new"
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir()
    save_file(keep, new / "lora_weights.safetensors")
    (new / "lora_config.json").write_text(json.dumps({"base_model": model, "lora_config": lora.model_dump()}))
    shutil.rmtree(folder / "trained", ignore_errors=True)
    new.rename(folder / "trained")
    return True


def main(label: str):
    """Everything after the upload. Each line of output is a JSON object for the window."""
    from . import ui
    folder = ui.clips() / label
    if sys.platform != "win32":
        os.nice(10)

    def tell(stage, part, **more):
        print(json.dumps({"stage": stage, "part": round(part, 3), **more}), flush=True)
    tell("listen", 0)
    while card.needs("voxcpm") and not card.take():  # it stays ours until this process ends
        time.sleep(.5)
    listener = _listener()
    clips = listen(folder, listener, tell)
    del listener
    langs = [lang for lang in LANGS if sum(c["secs"] for c in clips if c["lang"] == lang) >= 5]
    if not langs:
        raise SystemExit("Read4U could not find the script in these recordings. Were they read from the script, with a short pause after each number?")
    voice = {"engine": "voxcpm", **{lang: write_reference(folder, clips, lang) for lang in langs}}
    ui.edit(lambda doc: ui._table(doc, "voices").update({label: voice}))
    found = {lang: sum(c["lang"] == lang for c in clips) for lang in LANGS}
    trained = False
    if len(clips) >= ENOUGH and can_train():
        free()
        tell("train", 0, found=found)
        trained = train(folder, clips, tell)
        if trained:
            ui.edit(lambda doc: doc["voices"][label].update({"lora": str(folder / "trained")}))
    tell("done", 1, found=found, trained=trained)


if __name__ == "__main__":
    main(sys.argv[1])
