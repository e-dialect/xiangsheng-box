"""Small source-filter synthesizer for explicitly transcribed Puxian examples.

All excitation and resonances are generated here. Formant frequencies and pitch
range are illustrative parameters, not speaker measurements. The parser rejects
unsupported symbols rather than deleting them from the sound.
"""

import io
import re
import unicodedata
import wave
from dataclasses import dataclass

import numpy as np

RATE = 16000
# Relative articulatory targets for this synthesizer, in Hz.
FORMANTS = {
    "i": (285, 2290, 3030),
    "y": (300, 1760, 2380),
    "e": (420, 2060, 2810),
    "ø": (425, 1510, 2220),
    "ɛ": (580, 1850, 2630),
    "œ": (570, 1430, 2250),
    "æ": (720, 1730, 2520),
    "a": (790, 1390, 2520),
    "ɑ": (735, 1100, 2440),
    "ɒ": (665, 980, 2380),
    "ɔ": (535, 950, 2410),
    "o": (440, 880, 2380),
    "u": (310, 790, 2270),
    "ə": (485, 1430, 2490),
    "ɐ": (640, 1410, 2500),
    "ɤ": (440, 1190, 2380),
    "ŋ": (260, 1050, 2050),
    "m": (250, 910, 1970),
}
DIGITS = str.maketrans("¹²³⁴⁵", "12345")
NUCLEUS = "(?:[" + "".join(FORMANTS.keys() - {"ŋ", "m"}) + "]̃?){1,3}"
IPA = re.compile(
    r"(tsʰ|ts|[ptk]ʰ|[ptkhmnŋlɬθβszɣbdɡ])?"
    + "("
    + NUCLEUS
    + r"|[ŋm][̩̍]?)([ŋmnʔptk]?)([1-5]{1,3})"
)


@dataclass(frozen=True)
class Syllable:
    onset: str
    nucleus: str
    coda: str
    tone: str


def normalize(value):
    # Book notation uses Ø/Ǿ for a zero onset, 'h' for aspiration after
    # stops and the ligature ʦ. Preserve their meaning, including real /h/.
    value = re.sub(r"(?<![^1-5\s])[ǾØ]", "", value.translate(DIGITS))
    value = value.replace("ʦ", "ts")
    value = re.sub(r"(ts|[ptk])h", r"\1ʰ", value)
    value = re.sub(r"(?<=[1-5])(?=[^1-5\s])", " ", value)
    return " ".join(unicodedata.normalize("NFC", value).split())


def parse(ipa):
    value = unicodedata.normalize("NFD", normalize(ipa))
    offset = 0
    parts = []
    while offset < len(value):
        match = IPA.match(value, offset)
        if match is None:
            raise ValueError("含暂未建模的音段或调值")
        onset, nucleus, coda, tone = match.groups()
        parts.append(Syllable(onset or "", nucleus, coda, tone))
        offset = match.end()
        while offset < len(value) and value[offset].isspace():
            offset += 1
    if not 1 <= len(parts) <= 24:
        raise ValueError("试音限 1 至 24 个音节")
    return parts


def frication(rng, size, center, width):
    # Short, band-limited noise with a place-dependent spectral maximum.
    noise = rng.normal(0, 1, size)
    frequencies = np.fft.rfftfreq(size, 1 / RATE)
    gain = np.exp(-0.5 * ((frequencies - center) / width) ** 2)
    shaped = np.fft.irfft(np.fft.rfft(noise) * gain, n=size)
    return shaped / max(0.001, np.sqrt(np.mean(shaped**2)))


def render_syllable(unit, rng, connected):
    onset, nucleus, coda, tone = unit.onset, unit.nucleus, unit.coda, unit.tone
    nuclei = re.findall(r"[^̩̃̍]̃?", nucleus)
    # Checked syllables retain an abrupt glottal/oral closure.
    checked = coda in ("ʔ", "p", "t", "k")
    duration = (0.135 if checked else 0.27) * (0.84 if connected else 1.0)
    duration += 0.02 * (len(nuclei) - 1)
    size = round(RATE * duration)
    x = np.linspace(0, 1, size)
    # Equal log-frequency steps for five-degree tone values.
    levels = np.array([int(digit) for digit in tone])
    contour = np.interp(x, np.linspace(0, 1, len(levels)), levels)
    f0 = 105 * np.exp2((contour - 1) * 2.4 / 12)
    phase = np.cumsum(f0 / RATE)
    # Time since the glottal pulse excites damped parallel vocal-tract resonances.
    since_pulse = (phase % 1) / f0
    anchors = np.linspace(0.12, 0.86, len(nuclei))
    targets = np.array([FORMANTS[v[0]] for v in nuclei])
    nasal = np.interp(x, anchors, [float("̃" in v or v[0] in "mŋ") for v in nuclei])
    if onset in ("n", "m", "ŋ"):
        nasal = np.maximum(nasal, np.clip(1 - x * 5, 0, 1))
    nasal_coda = coda in ("ŋ", "n", "m")
    if nasal_coda:
        nasal = np.maximum(nasal, np.clip((x - 0.67) / 0.2, 0, 1))
    place = onset[:1]
    vowel = np.zeros(size)
    for index, (bandwidth, weight) in enumerate(((83, 1.0), (111, 0.55), (158, 0.27))):
        track = np.interp(x, anchors, targets[:, index])
        if index == 1:
            locus = {
                "p": 820,
                "b": 820,
                "m": 920,
                "t": 1750,
                "n": 1650,
                "l": 1400,
                "k": 1900,
                "ɡ": 1900,
                "ŋ": 1650,
            }.get(place)
            if locus:
                track += (locus - track) * np.exp(-x * 22) * 0.65
            if coda in ("ŋ", "n", "m", "p", "t", "k"):
                ending = {
                    "ŋ": 1450,
                    "n": 1740,
                    "m": 900,
                    "p": 820,
                    "t": 1740,
                    "k": 1900,
                }[coda]
                track += (ending - track) * np.clip((x - 0.68) * 2.8, 0, 1)
        ring = np.sin(2 * np.pi * track * since_pulse)
        ring *= np.exp(-np.pi * (bandwidth + 40 * nasal) * since_pulse)
        vowel += weight * ring * (1 - (0.48 if index == 0 else 0.28) * nasal)
    vowel += (
        nasal
        * 0.45
        * np.sin(2 * np.pi * 260 * since_pulse)
        * np.exp(-220 * since_pulse)
    )
    envelope = np.minimum(x * 17, 1) * np.minimum((1 - x) * (54 if checked else 7), 1)
    vowel *= envelope * (0.95 - 0.30 * x)
    if onset in ("l", "m", "n", "ŋ"):
        vowel *= 0.35 + 0.65 * np.clip(x * 7, 0, 1)
    if not onset or onset in ("l", "m", "n", "ŋ"):
        return vowel

    stop = onset.startswith(("p", "t", "k", "b", "d", "ɡ"))
    affricate = onset.startswith("ts")
    aspirated = "ʰ" in onset
    if affricate or not stop:
        centers = {
            "ɬ": 3170,
            "θ": 5210,
            "s": 6070,
            "z": 5340,
            "h": 1460,
            "β": 960,
            "ɣ": 1350,
        }
        center = 5940 if affricate else centers[onset]
        duration = 0.064 if affricate else 0.083
    else:
        center = {"p": 1020, "b": 1020, "t": 3810, "d": 3810, "k": 2040, "ɡ": 2040}[
            place
        ]
        duration = 0.013
    n = round(RATE * duration)
    hiss = frication(rng, n, center, 950 if center > 2500 else 560)
    env = np.sin(np.linspace(0, np.pi, n)) ** 0.7
    prefix = 0.15 * hiss * env
    if onset in ("β", "ɣ", "z", "b", "d", "ɡ"):
        prefix += 0.09 * np.sin(2 * np.pi * f0[0] * np.arange(n) / RATE) * env
    if aspirated:
        n = round(RATE * 0.052)
        breath = frication(rng, n, targets[0, 1], 1000)
        prefix = np.concatenate((prefix, 0.12 * breath * np.hanning(n)))
    return np.concatenate((prefix, vowel))


def synthesize(units, *, connected):
    rng = np.random.default_rng(20261215)
    pieces = []
    for unit in units:
        if pieces:
            # Explicit pauses for citation. Connected forms already contain
            # the book's surface contours and must never receive new sandhi.
            pieces.append(np.zeros(round((0.012 if connected else 0.120) * RATE)))
        pieces.append(render_syllable(unit, rng, connected))
    signal = np.concatenate(pieces)
    pcm = np.round(signal * (24000 / max(np.max(np.abs(signal)), 0.001))).astype("<i2")
    stream = io.BytesIO()
    with wave.open(stream, "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        wav.writeframes(pcm.tobytes())
    return stream.getvalue()
