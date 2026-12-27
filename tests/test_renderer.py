"""Independent byte fixtures and black-box process failures."""

import json
import shutil
import struct
import subprocess
import sys
import time

import numpy as np
import psutil
import pytest

from aqt.audio import read_wav, write_wav
from aqt.measure import difference
from aqt.process import DLL, render, run_child


def test_external_copy_and_read_only_input(tmp_path):
    vendor = tmp_path / "外部 candidate"
    shutil.copytree(DLL.parent, vendor)
    x = np.arange(12813, dtype="<i2")
    source = tmp_path / "原始 file.wav"
    write_wav(source, x)
    source.chmod(0o444)
    try:
        for i, plan in enumerate(
            (
                {"maximum": 1},
                {"maximum": 3},
                {"maximum": 9599},
                {"gain": 2.5, "mute_start": 2, "mute_end": 5},
            )
        ):
            out = tmp_path / f"output {i}.wav"
            render(source, out, plan, executable=vendor / DLL.name)
            expected = x.copy()
            if "gain" in plan:
                expected = np.rint(x.astype(float) * 2.5).clip(-32768, 32767).astype("<i2")
                expected[2:5] = 0
            np.testing.assert_array_equal(read_wav(out), expected)
            with pytest.raises(FileExistsError):
                render(source, out, plan)
        np.testing.assert_array_equal(read_wav(source), x)
    finally:
        source.chmod(0o666)


@pytest.mark.parametrize("seed", range(20))
def test_blind_fragmentation(seed, tmp_path):
    rng = np.random.default_rng(seed)
    x = rng.integers(1, 32767, size=77013, dtype="<i2")
    source = tmp_path / f"{rng.integers(10000000)}.wav"
    write_wav(source, x)
    offset = int(rng.integers(1, 12)) * 9600
    limit = int(rng.integers(1, 4700)) * 2
    for build, plan in (
        ("fixed", {"seed": seed}),
        ("regressed", {"offset": offset, "limit": limit}),
    ):
        out = tmp_path / f"{rng.integers(10000000)}.wav"
        render(source, out, plan, build)
        y = read_wav(out)
        if build == "fixed":
            np.testing.assert_array_equal(y, x)
        else:
            at = (offset + limit) // 2
            n = (9600 - limit) // 2
            assert difference(x, y)["possible_edit_starts"] == [at, at]
            np.testing.assert_array_equal(y, np.insert(x, at, np.zeros(n, dtype="<i2")))
        trace = [
            json.loads(line) for line in out.with_suffix(".reads.jsonl").read_text().splitlines()
        ]
        assert trace[-1]["bytesRead"] == 2 * len(x)
        assert all(r["after"] - r["before"] == r["returned"] <= r["requested"] for r in trace[:-1])


def hand_wave(channels=1, payload=b"\x04\x00\x02\x00"):
    body = (
        b"WAVEJUNK"
        + struct.pack("<I", 3)
        + b"xyz\x00"
        + b"fmt "
        + struct.pack("<IHHIIHH", 16, 1, channels, 48000, 96000, 2, 16)
    )
    body += b"data" + struct.pack("<I", len(payload)) + payload + b"\0" * (len(payload) % 2)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def test_extra_chunk_and_malformed(tmp_path):
    for i, raw in enumerate(
        [
            hand_wave(),
            hand_wave(2),
            hand_wave()[:-1],
            b"",
            hand_wave(payload=b"abc"),
            hand_wave(payload=b""),
        ]
    ):
        src = tmp_path / f"input{i}.wav"
        out = tmp_path / f"candidate{i}.wav"
        src.write_bytes(raw)
        if i == 0:
            np.testing.assert_array_equal(read_wav(src), [4, 2])
            render(src, out, {})
            np.testing.assert_array_equal(read_wav(out), [4, 2])
        else:
            with pytest.raises(ValueError):
                read_wav(src)
            with pytest.raises(RuntimeError):
                render(src, out, {})
            assert not out.exists()
        assert src.read_bytes() == raw


def assert_stopped(pid, timeout=2.0):
    """Allow the OS to finish reaping a terminated child within a bounded interval."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            status = psutil.Process(pid).status()
        except psutil.NoSuchProcess:
            return
        if status == psutil.STATUS_ZOMBIE:
            return
        if time.monotonic() >= deadline:
            raise AssertionError(f"Child {pid} still present after cleanup, last state {status}")
        time.sleep(0.02)


def test_child_nonzero_timeout_and_retry(tmp_path):
    with pytest.raises(RuntimeError, match="exit 9"):
        run_child([sys.executable, "-c", "raise SystemExit(9)"])
    pid = tmp_path / "pid"
    code = "import subprocess,sys,time,pathlib; child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)']); pathlib.Path(sys.argv[1]).write_text(str(child.pid)); time.sleep(60)"
    with pytest.raises(subprocess.TimeoutExpired):
        run_child([sys.executable, "-c", code, str(pid)], timeout=2)
    assert_stopped(int(pid.read_text()))
    assert run_child([sys.executable, "-c", "print(42)"]) == "42"


def test_cleanup_check_handles_reaped_and_running_processes(monkeypatch):
    class ObservedProcess:
        def __init__(self, pid):
            self.pid = pid

        def status(self):
            if self.pid == 123:
                raise psutil.NoSuchProcess(self.pid)
            return psutil.STATUS_RUNNING

    monkeypatch.setattr(psutil, "Process", ObservedProcess)
    assert_stopped(123, timeout=0)
    with pytest.raises(AssertionError, match="124.*running"):
        assert_stopped(124, timeout=0)


def test_process_cancellation(monkeypatch):
    original = subprocess.Popen.communicate
    pids = []

    def interrupt(proc, *args, **kwargs):
        if not pids:
            pids.append(proc.pid)
            raise KeyboardInterrupt
        return original(proc, *args, **kwargs)

    monkeypatch.setattr(subprocess.Popen, "communicate", interrupt)
    with pytest.raises(KeyboardInterrupt):
        run_child([sys.executable, "-c", "import time; time.sleep(60)"])
    assert_stopped(pids[0])


def test_missing_output(monkeypatch, tmp_path):
    from aqt import process

    monkeypatch.setattr(process, "run_child", lambda cmd, timeout: '{"protocol":1}')
    with pytest.raises(RuntimeError, match="omitted"):
        render(tmp_path / "x.wav", tmp_path / "out.wav", {})
