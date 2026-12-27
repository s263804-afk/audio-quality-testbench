import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from aqt.audio import load, read_wav, standard, write_wav
from aqt.cli import main
from aqt.measure import analyze
from aqt.process import ROOT


def test_concurrent_evidence_and_explicit_approval(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def run():
        return subprocess.run(
            check=False,
            args=[sys.executable, "-m", "aqt", "check"],
            cwd=tmp_path,
            timeout=60,
            capture_output=True,
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: run(), range(2)))
    assert all(r.returncode == 0 for r in results), results
    paths = list(Path("runs").iterdir())
    assert len(paths) == 2
    assert load(paths[0] / "results.json") == load(paths[1] / "results.json")
    assert not Path("baselines").exists()
    approve = ["baseline", "approve", "--run", paths[0].name, "--name", "control"]
    assert main(approve) == 0 and main(approve) == 3
    assert main(["check", "--baseline", "control"]) == 0
    assert main(["check", "--baseline", "control", "--gain", "0.5"]) == 3
    assert main(["check", "--gain", str(10 ** (-6 / 20))]) == 0
    assert main(["check", "--mute", "96480", "100800"]) == 0
    record = Path("baselines/control.json")
    value = load(record)
    value["build"]["binary_sha256"] = "changed"
    record.write_text(json.dumps(value))
    assert main(["baseline", "show", "--name", "control"]) == 3
    (paths[1] / "profile.snapshot.json").write_text("{}")
    assert main(["report", "--run", paths[1].name]) == 3


def test_blind_file_names_and_invalid_marker(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    x, t = standard()
    y = x.copy()
    y[96480:100800] = 0
    write_wav("control.wav", x)
    p = load(ROOT / "profiles/digital-release.json")
    observed = []
    for name in ("regressed.wav", "fixed.wav"):
        write_wav(name, y)
        observed.append(analyze(x, read_wav(name), t, p))
    assert observed[0] == observed[1]
    write_wav("empty.wav", np.zeros_like(x))
    assert (
        main(
            [
                "compare",
                "--reference",
                "control.wav",
                "--candidate",
                "empty.wav",
                "--profile",
                "speech_path_v1",
            ]
        )
        == 1
    )
    result = load(next(Path("runs").glob("*/results.json")))
    assert result["decision"] == "BLOCK" and result["measurements"]["head_offset_ms"] is None


def test_clean_rejection_and_partial_evidence(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["generate", "--out", "folder with 中文"]) == 0
    assert main(["generate", "--out", "folder with 中文"]) == 3
    assert main(["check", "--renderer", "missing.dll"]) == 3
    assert load(next(Path("runs").glob("*/results.json")))["decision"] == "INCONCLUSIVE"
    assert main(["check"]) == 0
    ok = max(Path("runs").iterdir(), key=lambda d: d.name)
    (ok / "results.json").unlink()
    assert main(["report", "--run", ok.name]) == 3
