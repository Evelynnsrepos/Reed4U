"""Sound effects for comics: BOOM, SLAM, KNOCK KNOCK. Made here from noise and tones, so there are no recordings to
ship or to ask permission for."""
import re

import numpy as np

# the words as they are lettered, English and German, with letters that repeat taken as one ("KABOOOM" is "kabom")
WORDS = {
    "boom": "boom kaboom bumm wumm wumms rumms kabumm krawumm kawumm",
    "bang": "bang peng blam bam pow pang ratatat bratatat krach",
    "slam": "slam wham thud thump whump bump bonk klonk smack whack plumps bums pardauz clunk klatsch slap zack",
    "crash": "crash smash krash klirr shatter clang clank schepper kracks crunch",
    "crack": "crack snap knack knacks knacken crackle knister",
    "whoosh": "whoosh woosh swoosh swish fwoosh wusch husch zisch hiss fshhh psshh vroom wroom brumm",
    "zap": "zap bzzt bzz pew piu zoom",
    "ring": "ring brring dring klingeling ding dong dingdong bimmel",
    "beep": "beep bip piep blip",
    "splash": "splash platsch splosh plop platscher blub drip tropf",
    "knock": "knock poch klopf tap tack tick tock",
    "roar": "roar grr groar rawr rumble grummel brüll knurr grollen growl",
}


def _bare(word: str) -> str:
    return re.sub(r"(.)\1+", r"\1", re.sub(r"[^a-zäöüß]", "", word.lower()))


_NAMES = {_bare(w): sound for sound, words in WORDS.items() for w in words.split()}


def name(text: str) -> str | None:
    """The sound that a lettering in the picture stands for, if it is nothing but that: "KNOCK! KNOCK!"."""
    words = [_NAMES.get(_bare(w)) for w in text.split() if _bare(w)]
    return words[0] if words and len(words) < 5 and None not in words and len(set(words)) == 1 else None


def times(text: str) -> int:
    return min(4, max(1, sum(1 for w in text.split() if _bare(w))))


def make(sound: str, rate: int, count: int = 1) -> np.ndarray:
    """The sound as audio, a little softer than the voice, `count` times in a row."""
    dice = np.random.default_rng(7)

    def t(seconds):
        return np.arange(int(seconds * rate)) / rate

    def noise(seconds, low, high):
        """Noise between two frequencies."""
        n = int(seconds * rate)
        f, spectrum = np.fft.rfftfreq(n, 1 / rate), np.fft.rfft(dice.standard_normal(n))
        x = np.fft.irfft(spectrum * (1 / (1 + (low / np.maximum(f, 1)) ** 4)) / (1 + (f / high) ** 4), n)
        return x / np.abs(x).max()

    def fade(seconds, half, attack=.003):
        """Falls to half its loudness every `half` seconds."""
        x = t(seconds)
        return np.minimum(x / attack, 1) * .5 ** (x / half) * np.minimum((seconds - x) / .03, 1)

    def tone(seconds, start, end=None):
        """A sine that glides from one pitch to another."""
        hz = np.geomspace(start, end or start, int(seconds * rate))
        return np.sin(2 * np.pi * np.cumsum(hz) / rate)
    match sound:
        case "boom":
            x = .9 * tone(1.5, 95, 32) * fade(1.5, .22) + .8 * noise(1.5, 30, 500) * fade(1.5, .2) + .35 * noise(1.5, 400, 4000) * fade(1.5, .05)
        case "bang":
            x = noise(.6, 150, 7000) * fade(.6, .035, .001) + .7 * tone(.6, 170, 50) * fade(.6, .06, .001)
        case "slam":
            x = tone(.5, 130, 55) * fade(.5, .06, .001) + .7 * noise(.5, 80, 1500) * fade(.5, .035, .001)
        case "crash":
            x = noise(1.1, 900, 9000) * fade(1.1, .13, .001) + .5 * noise(1.1, 80, 900) * fade(1.1, .06, .001)
            for at, hz in zip(dice.uniform(.02, .6, 14), dice.uniform(2200, 6500, 14)):  # the pieces
                i, piece = int(at * rate), .25 * tone(.25, hz) * fade(.25, .03, .001)
                x[i:i + len(piece)] += piece
        case "crack":
            x = noise(.25, 900, 8000) * fade(.25, .012, .001) + .5 * tone(.25, 700, 200) * fade(.25, .015, .001)
        case "whoosh":
            x = np.zeros(int(.8 * rate))
            for low, at in ((300, .25), (900, .4), (2200, .5)):  # goes past
                x += noise(.8, low, 2.2 * low) * np.exp(-((t(.8) - at) / .13) ** 2)
        case "zap":
            x = np.sign(tone(.35, 1900, 160)) * fade(.35, .12) * (.6 + .4 * np.sign(tone(.35, 55))) + .3 * noise(.35, 2000, 9000) * fade(.35, .08)
            x *= .5
        case "ring":
            x = sum(a * tone(.9, hz) * fade(.9, d) for hz, a, d in ((1320, .6, .2), (2640, .3, .12), (3570, .2, .08), (660, .3, .25)))
        case "beep":
            x = .5 * tone(.2, 980) * fade(.2, 9)
        case "splash":
            x = noise(.9, 500, 5000) * fade(.9, .13, .02) + .4 * noise(.9, 150, 700) * fade(.9, .07)
            for at in dice.uniform(.15, .7, 9):
                i, drop = int(at * rate), .3 * tone(.07, 500 + 900 * at, 1500 + 900 * at) * fade(.07, .02)
                x[i:i + len(drop)] += drop
        case "knock":
            x = tone(.2, 260, 170) * fade(.2, .02, .001) + .5 * noise(.2, 200, 2500) * fade(.2, .008, .001)
        case "roar":
            x = noise(1.2, 70, 900) * (.6 + .4 * np.sign(tone(1.2, 34, 26))) * np.sin(np.pi * t(1.2) / 1.2) ** .6
            x += .5 * np.sign(tone(1.2, 90, 62)) * noise(1.2, 60, 600) * np.sin(np.pi * t(1.2) / 1.2)
        case _:
            raise ValueError(sound)
    x = np.tile(np.concatenate([x, np.zeros(int(.06 * rate))]), count)
    return (x * min(.6 / np.abs(x).max(), .09 / np.sqrt(np.mean(x ** 2)))).astype(np.float32)
