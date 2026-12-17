"""Opt-in CPU phone matching. No network, speaker identity or audio cache at inference.

Public checkpoint: AnySpeech ZIPA Small CR-CTC 300k, revision
2f458a4dd4102d49d2c7e54d9ccf69c660866256 (CC BY 4.0). See tools/materials/README.md
for the locally trained short-utterance head and evaluation protocol.
The phone inventory has no tones. Never interpret an acoustic match as a tone decision.
"""

import hashlib
import re
import subprocess
import unicodedata
from functools import lru_cache
from pathlib import Path

from config.public_materials import read_material

RATE = 16000
LIMIT_SECONDS = 5
MIN_SAMPLES = RATE // 10  # A short checked syllable can be under 160 ms.
MODEL_SHA = "8f0505173e4606b4afe041f19477b38d6a72a98a19863562749066dc496e86ae"
TOKENS_SHA = "f8e042a0c9130532b22d03ec7cae2f75a23fbec70c450c31a8efb51787b2b8fe"
FILES = {"model.int8.onnx": MODEL_SHA, "tokens.txt": TOKENS_SHA}
PXM_VERSION = "pxm-short-ctc-1"
PXM_FILES = read_material("phone-model.json", {})


class NoSignal(ValueError):
    pass


def decode(content, executable):
    # Only a bounded, in-memory media stream; no playlists, URLs, sidecars or
    # other files. Decode slightly beyond the limit to reject rather than crop.
    try:
        result = subprocess.run(
            [
                executable,
                "-hide_banner",
                "-nostdin",
                "-v",
                "error",
                "-max_alloc",
                "16777216",
                "-threads",
                "1",
                "-protocol_whitelist",
                "pipe",
                "-format_whitelist",
                "wav,ogg,mp3,matroska,webm,mov,mp4,m4a,3gp,3g2,mj2,aac",
                "-i",
                "pipe:0",
                "-map",
                "0:a:0",
                "-vn",
                "-sn",
                "-dn",
                "-t",
                str(LIMIT_SECONDS + 0.2),
                "-ac",
                "1",
                "-ar",
                str(RATE),
                "-f",
                "s16le",
                "pipe:1",
            ],
            input=content,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={"LANG": "C"},
            timeout=4,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise NoSignal("这段录音无法读取，请换一段短录音。") from exc
    if result.returncode or len(result.stdout) < MIN_SAMPLES * 2:
        raise NoSignal("录音太短或格式无法读取，请再录一次。")
    if len(result.stdout) > 2 * RATE * LIMIT_SECONDS:
        raise NoSignal("请只读一个字或一个词，录音不超过 5 秒。")
    return result.stdout


def speech_window(samples):
    """Keep a little context on both sides, including short checked releases.

    For recognition only. Do not trim the uploaded recording on disk and do
    not delete pauses or low-energy consonants inside an utterance.
    """
    import numpy as np

    if not MIN_SAMPLES <= len(samples) <= RATE * LIMIT_SECONDS:
        raise NoSignal("请读一个字或一个词，时长在 0.1 到 5 秒之间。")
    if not np.isfinite(samples).all() or np.mean(np.abs(samples) >= 0.999) > 0.12:
        raise NoSignal("录音过响或失真，请再试一次。")
    values = samples - samples.mean()
    size = RATE // 100
    rms = np.sqrt(
        np.mean(values[: len(values) // size * size].reshape(-1, size) ** 2, axis=1)
    )
    peak = float(np.percentile(rms, 98))
    if peak < 0.003:
        raise NoSignal("录音太轻，请靠近一点再读。")
    active = np.flatnonzero(
        rms >= max(peak * 0.05, min(peak * 0.2, np.percentile(rms, 12) * 2))
    )
    if len(active) < 5:
        raise NoSignal("只听到很短的声响，请读完整。")
    begin = max(0, int(active[0]) - 14) * size
    end = (int(active[-1]) + 15) * size
    signal = values[begin:end]
    signal = signal * min(
        12, 0.25 / max(peak, 1e-5), 0.975 / max(1e-5, float(np.abs(signal).max()))
    )
    pad = min(1600, (RATE * LIMIT_SECONDS - len(signal)) // 2)
    return np.pad(signal, (pad, pad)).astype("float32")


def log_mel(samples):
    """80-band log mel features, 25 ms Povey windows every 10 ms."""
    import numpy as np

    if not MIN_SAMPLES <= len(samples) <= RATE * LIMIT_SECONDS:
        raise NoSignal("录音需在 0.1 到 5 秒之间，请完整读出一个字词。")
    power = np.mean(samples**2)
    if not np.isfinite(power) or power < 1e-6:
        raise NoSignal("声音太轻，请靠近一点再读。")
    if np.mean(np.abs(samples) >= 0.999) > 0.12:
        raise NoSignal("声音过响，请离麦克风稍远一点。")
    padded = np.pad(samples, (120, 200), mode="symmetric")
    frames = np.lib.stride_tricks.sliding_window_view(padded, 400)[::160]
    centred = frames - frames.mean(axis=1, keepdims=True)
    waves = centred.copy()
    waves[:, 1:] -= 0.97 * centred[:, :-1]
    waves[:, 0] *= 0.03
    waves *= np.hanning(400) ** 0.85
    spectrum = np.abs(np.fft.rfft(waves, n=512)) ** 2
    axis = 1127 * np.log1p(np.fft.rfftfreq(512, d=1 / RATE) / 700)
    lo, hi = 1127 * np.log1p(np.array([20, 7600]) / 700)
    centres = np.linspace(lo, hi, 82)
    weights = np.maximum(
        0, 1 - np.abs((axis[:, None] - centres[1:-1]) / (centres[1] - centres[0]))
    )
    return np.log(np.maximum(spectrum @ weights, np.finfo("float32").eps)).astype(
        "float32"
    )


_TONES = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
_SYLLABLE = re.compile(r"([^\d\s]+)(?:0|[1-5]{1,3})\s*")
_SEGMENTS = re.compile(
    r"(?:tsʰ?|[ptk]ʰ|[ptkhmnŋlɬθβszɣbdgfwʔ])?"
    r"(?:(?:[iyeøɛœæaɑɒɔouəɐɤ]̃?){1,3}|[ŋmn]̩?)[ŋmnʔptk]?"
)


def reading_syllables(ipa):
    """Split source contours before touching segment notation or word boundaries."""
    if not isinstance(ipa, str) or not 0 < len(ipa) <= 160:
        return ()
    text = unicodedata.normalize("NFD", ipa.translate(_TONES)).strip()
    if re.fullmatch(r"[^\d\s]+", text):
        return (text,)  # Some legacy single-character records have no pitch.
    parts = []
    offset = 0
    while offset < len(text):
        match = _SYLLABLE.match(text, offset)
        if not match:
            return ()
        parts.append(match[1])
        offset = match.end()
    return tuple(parts)


def source_segments(ipa):
    parts = []
    for segment in reading_syllables(ipa):
        # Archive conventions are onset-specific. Never erase [ø], nasal
        # marks, aspiration, syllabicity, checked codas or intervocalic /h/.
        segment = re.sub(r"^(?:Ø\u0301?|∅)", "", segment).replace("ʦ", "ts")
        segment = re.sub(r"^(ts|[ptk])h", r"\1ʰ", segment)
        segment = segment.replace("ɡ", "g").replace("̍", "̩")
        if not _SEGMENTS.fullmatch(segment):
            return ()
        parts.append(segment)
    return tuple(parts)


def phones(ipa, symbols):
    text = "".join(source_segments(ipa))
    if not 1 <= len(text) <= 24 or any(sym not in symbols for sym in text):
        return ()
    return tuple(symbols[sym] for sym in text)


def phone_runs(probs):
    """Greedy CTC runs, with the peak posterior anywhere inside each run."""
    import numpy as np

    top = probs.argmax(axis=1)
    starts = np.r_[0, np.flatnonzero(top[1:] != top[:-1]) + 1]
    peaks = np.maximum.reduceat(probs[np.arange(len(top)), top], starts)
    return [(int(top[i]), float(peak)) for i, peak in zip(starts, peaks) if top[i]]


def ctc_ranking(posterior, candidates):
    """Marginalize all blank/repetition alignments, including repeated phones."""
    import numpy as np

    best = []
    # Small batches cap work space even if many orthographies share phones.
    for start in range(0, len(candidates), 512):
        batch = candidates[start : start + 512]
        ends = np.array([2 * len(row) for row in batch])
        length = int(ends.max()) + 1
        labels = np.zeros((len(batch), length), dtype=np.int32)
        for j, tokens in enumerate(batch):
            labels[j, 1 : 2 * len(tokens) : 2] = tokens
        skip = (labels[:, 2:] != 0) & (labels[:, 2:] != labels[:, :-2])
        scores = np.zeros(labels.shape, dtype=np.float64)
        scores[:, 0] = 1
        # float64 suffices for these short prompts if scaled after each frame.
        log_scale = np.zeros(len(batch), dtype=np.float64)
        for frame in posterior:
            step = scores.copy()
            step[:, 1:] += scores[:, :-1]
            step[:, 2:] += scores[:, :-2] * skip
            scores = step * frame[labels]
            scale = np.maximum(scores.max(axis=1), 1e-300)
            scores /= scale[:, None]
            log_scale += np.log(scale)
        idx = np.arange(len(batch))
        totals = scores[idx, ends] + scores[idx, ends - 1]
        log_likelihood = np.log(np.maximum(totals, 1e-300)) + log_scale
        best.extend((float(log_likelihood[j]), batch[j]) for j in idx if totals[j] > 0)
    best.sort(key=lambda item: item[0], reverse=True)
    return best


def _ort_call(func, *args, **kwargs):
    """Normalize native ORT exceptions without importing ORT in text-only builds."""
    try:
        return func(*args, **kwargs)
    except Exception as exc:
        if type(exc).__module__.startswith("onnxruntime."):
            raise RuntimeError("Phone runtime unavailable") from exc
        raise


class PhoneEngine:
    def __init__(self, root):
        import onnxruntime as ort

        root = Path(root)
        self.adapted = (root / "puxian-ctc.onnx").exists()
        manifest = PXM_FILES if self.adapted else FILES
        expected = {
            "puxian-ctc.onnx" if self.adapted else "model.int8.onnx",
            "tokens.txt",
        }
        if manifest.keys() != expected:
            raise ValueError("Phone model checksum manifest is missing")
        for filename, digest in manifest.items():
            with (root / filename).open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    raise ValueError("Unexpected phone model digest")
        self.symbols = {}
        for line in (root / "tokens.txt").read_text(encoding="utf8").splitlines():
            label, index = line.split()
            self.symbols[label] = int(index)
        if self.symbols.get("<blk>") != 0 or len(self.symbols) != 127:
            raise ValueError("Unexpected phone inventory")
        self.labels = {index: key for key, index in self.symbols.items()}
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        options.enable_cpu_mem_arena = False
        self.session = _ort_call(
            ort.InferenceSession,
            str(root / ("puxian-ctc.onnx" if self.adapted else "model.int8.onnx")),
            options,
            providers=["CPUExecutionProvider"],
        )

    def infer(self, pcm):
        import numpy as np

        signal = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        bank = log_mel(speech_window(signal) if self.adapted else signal)
        output, lengths = _ort_call(
            self.session.run,
            None,
            {
                "x": bank[None],
                "x_lens": np.array([len(bank)], dtype=np.int64),
            },
        )
        probs = np.exp(output[0, : int(lengths[0])].astype(np.float64))
        if (
            not len(probs)
            or probs.shape[1] != len(self.symbols)
            or not np.allclose(probs.sum(axis=1), 1.0, atol=1e-4)
        ):
            raise ValueError("Invalid phone output")
        probs[:, 0] += probs[:, 1:4].sum(axis=1)
        probs[:, 1:4] = 0
        runs = phone_runs(probs)
        if not runs or max(peak for _, peak in runs) < 0.5:
            raise NoSignal("没有听到足够清楚的音节，请避开环境声再试。")
        rough = "".join(self.labels[token] for token, peak in runs if peak >= 0.28)
        if (
            not any(char in "aeiouyœøɔɑəɐɒɛɯɤɨʊɪæɜʌŋ" for char in rough)
            and "m̩" not in rough
        ):
            raise NoSignal("没听清韵母，请完整地读一遍。")
        return probs, rough


@lru_cache(maxsize=1)
def engine(folder):
    return PhoneEngine(folder)
