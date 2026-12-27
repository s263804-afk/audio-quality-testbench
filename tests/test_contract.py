"""The same assertion runs against any renderer selected by AQT_CONTRACT_BUILD."""

import os

import numpy as np


def test_transparent_pcm(tmp_path):
    from aqt.audio import read_wav, standard, write_wav
    from aqt.process import render

    reference, _ = standard()
    source = tmp_path / "输入 audio.wav"
    write_wav(source, reference)
    build = os.getenv("AQT_CONTRACT_BUILD", "fixed")
    output = tmp_path / "result.wav"
    render(source, output, {"offset": 192000, "limit": 960}, build)
    actual = read_wav(output)
    assert len(actual) == len(reference), f"PCM frame delta {len(actual) - len(reference):+d}"
    np.testing.assert_array_equal(actual, reference)


def test_doctor_is_offline():
    import subprocess
    import sys

    probe = "from aqt.cli import doctor; import sys; assert doctor()==0; assert 'sounddevice' not in sys.modules"
    subprocess.run([sys.executable, "-c", probe], check=True, timeout=20)
