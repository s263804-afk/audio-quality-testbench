"""Check hard release boundaries without importing a physical audio backend."""

import json
from pathlib import Path

import numpy as np
import pytest

from aqt.audio import load, standard
from aqt.cli import main
from aqt.engine import PROFILE, assess
from aqt.measure import analyze
from aqt.report import verify


@pytest.mark.parametrize("build", ["reference", "fixed"])
def test_normal_path_and_tamper_detection(tmp_path, monkeypatch, build):
    monkeypatch.chdir(tmp_path)
    assert main(["check", "--build", build]) == 0
    run = next(Path("runs").iterdir())
    result, manifest = verify(run)
    m = result["measurements"]
    assert m["edit"] == "identical" and m["events"] == []
    assert m["head_offset_ms"] == m["tail_offset_ms"] == 0
    assert manifest["files"]["reference.wav"] == manifest["files"]["candidate.wav"]
    assert "http://" not in (run / "report.html").read_text(encoding="utf-8")
    (run / "figures/detail.png").write_bytes(b"tamper")
    with pytest.raises(ValueError, match="Evidence mismatch"):
        verify(run)


def test_intentional_mute_identified_after_measurement():
    x, t = standard()
    y = x.copy()
    y[96480:100800] = 0
    p = load(PROFILE)
    measurements = analyze(x, y, t, p)
    assert measurements["events"][0]["kind"] == "unexpected silence"
    items = assess("alternate", measurements, p, True, {"mute_start": 96480, "mute_end": 100800})
    assert any(i["reason_code"] == "DECLARED_MUTE" for i in items)
    assert measurements["events"][0]["kind"] == "intentional mute"


def test_off_frequency_rejected_by_diagnostic():
    x, t = standard()
    y = x.copy()
    y[48000:86400] = np.rint(2000 * np.sin(2 * np.pi * 1020 * np.arange(38400) / 48000))
    p = load(PROFILE)
    results = assess("candidate", analyze(x, y, t, p), p, False, {})
    assert any(item["metric"] == "frequency_hz" and item["status"] == "FAIL" for item in results)


def test_live_rejection_preserves_digital_block(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CI", "1")
    assert (
        main(
            [
                "live",
                "--input",
                "10",
                "--output",
                "0",
                "--pair",
                "reference,regressed",
                "--combined",
            ]
        )
        == 1
    )
    result = load(next(Path("runs").glob("*/results.json")))
    assert result["decision"] == "BLOCK" and result["acoustic"]["state"] == "NOT_RUN"


def test_renderer_timeout_is_an_error(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["check", "--timeout", "0.000001"]) == 3
    result = load(next(Path("runs").glob("*/results.json")))
    assert result["decision"] == "INCONCLUSIVE" and "TimeoutExpired" in result["errors"][0]


def test_invalid_configuration_does_not_create_invalid_json(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["check", "--gain", "nan"]) == 3
    for p in Path("runs").glob("*/*.json"):
        json.loads(p.read_text(), parse_constant=lambda k: pytest.fail(k))
