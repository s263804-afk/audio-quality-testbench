"""Materialize small, reviewable excerpts from an actual completed synthetic demo."""

import json
import re
import shutil
import sys
from pathlib import Path

from aqt.audio import FS, load, read_wav, save_json, sha
from aqt.report import verify


def comparison(sets, out):
    import matplotlib

    matplotlib.use("Agg")
    import numpy as np
    from matplotlib import pyplot as plt

    fig, axes = plt.subplots(3, 2, figsize=(11, 5.2), sharex="col", layout="constrained")
    fig.suptitle(
        "AQ-001    /    A gap and a time shift are different observations",
        x=0.06,
        ha="left",
        weight="bold",
    )
    for row, (name, color, label) in enumerate(
        [
            ("regressed", "#b54826", "Controlled regression"),
            ("muted", "#3b589c", "In-place mute"),
            ("fixed", "#08736a", "Fixed renderer"),
        ]
    ):
        folder = sets[name]
        data = read_wav(folder / "candidate.wav").astype(float)
        m = load(folder / "results.json")["measurements"]
        for col, (start, end) in enumerate(((1.95, 2.16), (7.22, 7.66))):
            a, b = round(start * FS), round(end * FS)
            cut = data[a:b].reshape(-1, 48)
            level = np.sqrt(np.mean(cut**2, axis=1))
            axis = axes[row, col]
            axis.plot(np.arange(len(level)) / 1000 + start, level, lw=2, color=color)
            axis.set_ylim(-100, 1900)
            axis.spines[["top", "right"]].set_visible(False)
            axis.set_ylabel("RMS (PCM)")
            if not col:
                axis.set_title(label, loc="left", fontsize=10, color=color, weight="bold")
                for event in m["events"]:
                    axis.axvspan(event["start_s"], event["end_s"], color=color, alpha=0.12)
            else:
                axis.axvline(7.3, ls="--", color="#444", lw=1)
                axis.set_title(
                    f"Tail marker {m['tail_offset_ms']:+.0f} ms  /  {m['delta_frames']:+,} frames",
                    loc="left",
                    fontsize=10,
                )
            if row == 2:
                axis.set_xlabel("Candidate time (s)")
    fig.savefig(out / "comparison.png", dpi=140)
    plt.close(fig)


def materialize(index, out):
    summary = load(index)
    folders = {}
    out.mkdir(parents=True, exist_ok=False)
    for name in ("reference", "regressed", "fixed", "invalid", "muted"):
        key = summary[name]
        if not re.fullmatch(r"[0-9TZ_]+[0-9a-f]{8}", key):
            raise ValueError("Invalid run ID")
        folder = index.parents[1] / key
        folders[name] = folder
        result, manifest = verify(folder)
        if result["errors"] or manifest["mode"] != ("simulated" if name == "invalid" else "check"):
            raise ValueError("Use only an unmodified offline demo")
        target = out / name
        target.mkdir()
        for relative in (
            "results.json",
            "events.csv",
            "report.html",
            "manifest.json",
            "profile.snapshot.json",
        ):
            shutil.copyfile(folder / relative, target / relative)
        if (folder / "figures").is_dir():
            shutil.copytree(folder / "figures", target / "figures")
        if name == "regressed":
            trace = (folder / "candidate.reads.jsonl").read_text().splitlines()
            save_json(target / "read-excerpt.json", [json.loads(line) for line in trace[19:22]])
        if name == "reference":
            shutil.copyfile(folder / "stimulus.json", target / "stimulus.json")
        for file in target.glob("*.*"):
            if re.search(
                r"(?i)([a-z]:[\\/]|/home/|/users/|password=|<script)",
                file.read_text(encoding="utf-8"),
            ):
                raise ValueError("Review local-only content")
    comparison(folders, out)
    save_json(
        out / "checksums.json",
        {path.relative_to(out).as_posix(): sha(path) for path in out.rglob("*") if path.is_file()},
    )


if __name__ == "__main__":
    materialize(Path(sys.argv[1]), Path(sys.argv[2]))
