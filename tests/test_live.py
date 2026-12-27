"""No audio driver is imported. A virtual cable feeds scheduled output into input."""

from types import SimpleNamespace

import numpy as np
import pytest

from aqt.audio import load, standard
from aqt.cli import main
from aqt.live import acquire, duplex, observe, resolve_devices, validate_playback
from aqt.process import ROOT

X, T = standard()
P = load(ROOT / "profiles/digital-release.json")


class Done(Exception):
    pass


class Cable:
    CallbackStop = Done

    def __init__(self, mode="ok"):
        self.mode = mode
        self.closed = False
        self.count = 0

    def query_devices(self):
        return [
            {
                "name": "virtual input",
                "hostapi": 0,
                "max_input_channels": 1,
                "max_output_channels": 0,
                "default_samplerate": 48000,
            },
            {
                "name": "virtual output",
                "hostapi": 1 if self.mode == "mismatch" else 0,
                "max_input_channels": 0,
                "max_output_channels": 2,
                "default_samplerate": 48000,
            },
        ]

    def query_hostapis(self):
        return [{"name": "mock"}, {"name": "other"}]

    def check_input_settings(self, **kwargs):
        if self.mode == "unsupported":
            raise ValueError("unsupported")

    def check_output_settings(self, **kwargs):
        pass

    def Stream(self, **kwargs):
        self.callback = kwargs["callback"]
        self.samplerate = kwargs["samplerate"]
        self.blocksize = kwargs["blocksize"]
        self.active = False
        self.count += 1
        return self

    def start(self):
        self.active = True
        if self.mode == "timeout":
            return
        if self.mode == "cancel":
            raise KeyboardInterrupt
        block = np.zeros((480, 1), dtype=np.float32)
        flag = "input overflow" if self.mode == "overflow" else ""
        for _ in range(1200):
            previous = block.copy() if self.mode != "silent" else np.zeros_like(block)
            try:
                self.callback(previous, block, 480, None, flag)
            except Done:
                self.active = False
                return
        raise AssertionError("unbounded callback")

    def abort(self):
        self.active = False

    def close(self):
        self.closed = True


def test_virtual_cable_observed_delay():
    sd = Cable()
    audio, state = duplex(sd, (0, 1), X)
    assert sd.closed and state["complete"]
    result = observe(X, audio, T, P, state)
    assert result["valid"] and result["observed_offset_ms"] == 10
    assert result["span_delta_ms"] == 0


@pytest.mark.parametrize("mode", ["overflow", "silent", "timeout"])
def test_invalid_capture(mode):
    sd = Cable(mode)
    audio, state = duplex(sd, (0, 1), X, timeout=0.001 if mode == "timeout" else 3)
    assert sd.closed and not observe(X, audio, T, P, state)["valid"]


def test_cancel_closes_stream():
    sd = Cable("cancel")
    with pytest.raises(KeyboardInterrupt):
        duplex(sd, (0, 1), X)
    assert sd.closed


def test_device_checks_and_safe_stimulus():
    for mode, pair in (
        ("mismatch", (0, 1)),
        ("unsupported", (0, 1)),
        ("ok", (-1, 1)),
        ("ok", (1, 0)),
    ):
        with pytest.raises(ValueError):
            resolve_devices(Cable(mode), pair)
    with pytest.raises(ValueError):
        validate_playback(X, np.full_like(X, 32767))
    with pytest.raises(ValueError):
        validate_playback(X, np.roll(X, 1))


def test_no_live_in_ci(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CI", "1")
    assert main(["live", "--input", "0", "--output", "1"]) == 2
    from pathlib import Path

    result = load(next(Path("runs").glob("*/results.json")))
    assert result["acoustic"]["state"] == "NOT_RUN"
    assert result["decision"] == "INCONCLUSIVE"


def test_mock_alternating_pairs_and_invalid_preflight(tmp_path):
    args = SimpleNamespace(
        input=0,
        output=1,
        conditions="quiet",
        device_profile=None,
        repeats=3,
        save_recording=False,
        combined=False,
        build="fixed",
    )
    for mode in ("ok", "silent"):
        result = {"items": [], "build_id": "fixed", "acoustic": {}}
        sd = Cable(mode)
        acquire(args, tmp_path, X, X, T, P, result, {}, backend=sd, confirm=lambda: True)
        a = result["acoustic"]
        assert a["simulated"]
        if mode == "silent":
            assert a["state"] == "INVALID" and sd.count == 1
        else:
            assert a["state"] == "EXPLORATORY" and sd.count == 7
            assert "".join(r["side"] for r in a["trials"]) == "ABBAAB"
            assert a["summary"]["A"]["valid"] == 3
    assert not list(tmp_path.rglob("*.wav"))
