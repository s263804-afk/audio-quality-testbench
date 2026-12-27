"""RIFF validation, deterministic synthesis and immutable evidence primitives."""

import hashlib
import json
import struct
import wave
from pathlib import Path

import numpy as np
from scipy.signal import chirp

FS = 48000
FADE = 240
MAX_BYTES = 32 * 1024 * 1024


def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, allow_nan=False).encode()).hexdigest()


def save_json(path, obj):
    content = json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False)
    with Path(path).open("x", encoding="utf-8") as f:
        f.write(content + "\n")


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def read_wav(path):
    path = Path(path)
    if not 44 <= path.stat().st_size <= MAX_BYTES:
        raise ValueError("Unsupported WAV size")
    with path.open("rb") as f:
        data = f.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES or struct.unpack_from("<4sI4s", data) != (
        b"RIFF",
        len(data) - 8,
        b"WAVE",
    ):
        raise ValueError("Invalid RIFF/WAVE length or signature")
    pos = 12
    fmt = pcm = None
    while pos < len(data):
        if pos + 8 > len(data):
            raise ValueError("Short chunk header")
        tag, n = struct.unpack_from("<4sI", data, pos)
        pos += 8
        end = pos + n + (n % 2)
        if end > len(data):
            raise ValueError("Truncated chunk")
        if tag == b"fmt ":
            if fmt is not None or n < 16:
                raise ValueError("Invalid fmt block")
            fmt = struct.unpack_from("<HHIIHH", data, pos)
        if tag == b"data":
            if pcm is not None or not n or n % 2:
                raise ValueError("Invalid PCM extent")
            pcm = np.frombuffer(data, dtype="<i2", count=n // 2, offset=pos)
        pos = end
    if fmt != (1, 1, FS, FS * 2, 2, 16) or pcm is None:
        raise ValueError("Expected mono, 48 kHz, little-endian PCM16")
    return pcm


def write_wav(path, pcm):
    with Path(path).open("xb") as f, wave.open(f, "wb") as w:
        w.setparams((1, 2, FS, 0, "NONE", "not compressed"))
        w.writeframes(np.asarray(pcm, dtype="<i2").tobytes())


def standard():
    segments = [
        (0, 400, "background", None),
        (400, 600, "head", (600, 4200)),
        (600, 800, "guard", None),
        (800, 3800, "steady", 1000),
        (3800, 4100, "planned silence", None),
        (4100, 4500, "band", 500),
        (4500, 4900, "band", 1000),
        (4900, 5300, "band", 2000),
        (5300, 5700, "band", 4000),
        (5700, 7100, "sweep", (300, 6000)),
        (7100, 7300, "guard", None),
        (7300, 7500, "tail", (4200, 600)),
        (7500, 8000, "background", None),
    ]
    signal = np.zeros(8 * FS)
    envelope = np.sin(np.linspace(0, np.pi / 2, FADE)) ** 2
    table = []
    for start, end, role, hz in segments:
        a, b = start * 48, end * 48
        if a != (table[-1]["end"] if table else 0):
            raise ValueError("Timeline discontinuity")
        table.append({"start": a, "end": b, "role": role, "hz": hz})
        if hz is None:
            continue
        t = np.arange(b - a) / FS
        if isinstance(hz, tuple):
            v = chirp(
                t, hz[0], len(t) / FS, hz[1], method="logarithmic" if role == "sweep" else "linear"
            )
        else:
            v = np.sin(2 * np.pi * hz * t)
        v[:FADE] *= envelope
        v[-FADE:] *= envelope[::-1]
        signal[a:b] = v
    pcm = np.rint(signal * np.floor(32768 * 10 ** (-24 / 20))).astype("<i2")
    if table[-1]["end"] != len(pcm):
        raise ValueError("Timeline length mismatch")
    return pcm, {
        "name": "speech_path_v1",
        "fs": FS,
        "frames": len(pcm),
        "peak_pcm": int(abs(pcm).max()),
        "envelope": "sin² edges",
        "fade_frames": FADE,
        "segments": table,
        "windows": {
            "dropout": [43200, 177600],
            "tone": [48000, 86400],
            "background": [2400, 16800],
            "band_inset": 4800,
        },
    }


def generate(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    pcm, table = standard()
    write_wav(folder / "reference.wav", pcm)
    table["sha256"] = sha(folder / "reference.wav")
    save_json(folder / "stimulus.json", table)
    return table
