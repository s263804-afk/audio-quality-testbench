import json
import zipfile
from pathlib import Path

import pytest

from aqt.audio import load, save_json, standard, write_wav
from aqt.cli import main


def latest():
    return max(Path("runs").iterdir(), key=lambda p: p.name)


@pytest.mark.parametrize("build,code", [("reference", 0), ("regressed", 1), ("fixed", 0)])
def test_release_evidence(tmp_path, monkeypatch, build, code):
    monkeypatch.chdir(tmp_path)
    assert main(["check", "--build", build, "--scenario", "short-read"]) == code
    path = latest()
    result = load(path / "results.json")
    assert result["decision"] == ("BLOCK" if code else "PASS")
    assert result["measurements"]["span_delta_ms"] == (90 if code else 0)
    assert main(["report", "--run", path.name]) == 0
    assert main(["export", "--run", path.name, "--public-safe"]) == 0
    archive = next(path.glob("*.zip"))
    with zipfile.ZipFile(archive) as z:
        assert not any(n.endswith(".wav") for n in z.namelist())
        assert "report.html" in z.namelist()


def test_exploratory_and_malformed(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    x, _ = standard()
    write_wav("talk.wav", x[:5000])
    args = ["compare", "--reference", "talk.wav", "--candidate", "talk.wav"]
    assert main(args) == 2
    assert load(latest() / "results.json")["measurements"]["events"] is None
    Path("talk.wav").write_bytes(b"bad")
    assert main(args) == 3


def test_html_and_export_are_safe(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    from aqt.report import html_page

    assert main(["check"]) == 0
    folder = latest()
    results = load(folder / "results.json")
    results["build_id"] = "<script>alert(1)</script>"
    page = html_page(results, load(folder / "manifest.json"))
    assert "<script>" not in page and "&lt;script&gt;" in page
    with (folder / "trace.jsonl").open("a") as f:
        f.write(
            json.dumps({"device": "SECRET_DEVICE", "log": r"C:\Users\PrivateUser\secret"}) + "\n"
        )
    save_json(folder / "secret.json", {"credential": "SECRET"})
    assert main(["export", "--run", folder.name, "--public-safe"]) == 0
    with zipfile.ZipFile(next(folder.glob("*.zip"))) as z:
        assert all(
            b"SECRET" not in z.read(n) and b"PrivateUser" not in z.read(n) for n in z.namelist()
        )
