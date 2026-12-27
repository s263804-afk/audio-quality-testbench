"""Check the edit using only the Python standard library and the raw trace."""

import json
import sys
import wave
from pathlib import Path


def recount(folder):
    def samples(name):
        with wave.open(str(folder / name), "rb") as f:
            assert f.getparams()[:3] == (1, 2, 48000)
            return f.readframes(f.getnframes())

    x = samples("reference.wav")
    y = samples("candidate.wav")
    reads = [
        json.loads(line) for line in (folder / "candidate.reads.jsonl").read_text().splitlines()
    ]
    row = next(r for r in reads if r.get("before") == 192000)
    at = row["after"]
    extra = len(y) - len(x)
    assert row["returned"] == 960 and row["requested"] == 9600
    assert extra == 8640 and at == 192960
    assert y == x[:at] + bytes(extra) + x[at:]
    print(
        f"PCM {len(x) // 2} -> {len(y) // 2}, +{extra // 2} frames, [{at // 2}, {(at + extra) // 2})"
    )


if __name__ == "__main__":
    recount(Path(sys.argv[1]))
