"""Offline visual evidence. Plot original sample coordinates before any alignment."""

import html
import json
import os
from pathlib import Path

import numpy as np

from .audio import FS, load, sha


def figures(folder, x, y, m):
    os.environ.setdefault("MPLCONFIGDIR", str(Path(".cache/matplotlib").resolve()))
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib import pyplot as plt
    from scipy.signal import spectrogram

    target = folder / "figures"
    target.mkdir()

    def finish(fig, name):
        fig.tight_layout()
        fig.savefig(target / name, dpi=100)
        plt.close(fig)

    fig, axes = plt.subplots(3, 1, figsize=(10, 6))
    head = m.get("head", {}).get("offset")
    for data, color, label, style in [
        (x, "#126d76", "Reference", "-"),
        (y, "#cb5131", "Candidate", "--"),
    ]:
        width = max(1, len(data) // 1600)
        n = len(data) // width
        clipped = data[: n * width].astype(float).reshape(-1, width)
        t = np.arange(n) * width / FS
        axes[0].plot(t, np.max(np.abs(clipped), axis=1), style, color=color, label=label, lw=1)
        axes[1].plot(t, (np.mean(clipped**2, axis=1)) ** 0.5, style, color=color, label=label, lw=1)
        if head is not None:
            shift = head if label == "Candidate" else 0
            start = 19200 + shift
            if start >= 0:
                v = data[start : start + 480]
                axes[2].plot(np.arange(len(v)) / 48, v, style, color=color, label=label, lw=1)
    for i, axis in enumerate(axes):
        if i < 2:
            for event in m.get("events") or []:
                axis.axvspan(event["start_s"], event["end_s"], color="#f5ba40", alpha=0.6)
            axis.set_xlabel("Original time (s)")
        elif head is None:
            axis.text(0.5, 0.5, "Aligned waveform unavailable: no trusted head marker", ha="center")
            axis.set_axis_off()
            continue
        else:
            axis.set_xlabel("Time from aligned head marker (ms)")
        axis.set_ylabel(["Peak |PCM|", "RMS (PCM)", "PCM"][i])
        axis.legend(loc="upper right", fontsize=8, ncol=2)
    finish(fig, "overview.png")
    event = next(iter(m.get("events") or []), None)
    center = event["start_frame"] if event else m.get("first_difference")
    if center is None:
        center = min(2 * FS, len(y) // 2)
    a = max(0, center - 1440)
    b = min(max(len(x), len(y)), (event["end_frame"] if event else center) + 1440)
    fig, ax = plt.subplots(figsize=(10, 2.7))
    for data, label, style, c in [
        (x, "Reference", "-", "#126d76"),
        (y, "Candidate", "--", "#cb5131"),
    ]:
        v = data[a:b]
        ax.plot((np.arange(len(v)) + a) / FS, v, style, lw=0.8, color=c, label=label)
    if event:
        ax.axvspan(
            event["start_s"], event["end_s"], color="#f5ba40", alpha=0.28, label="Low energy"
        )
    ax.set(
        xlabel="Original time (s)",
        ylabel="PCM",
        title="First low-energy event" if event else "PCM detail",
    )
    ax.legend(loc="upper right", ncol=3, fontsize=8)
    finish(fig, "detail.png")
    if len(y) >= 512:
        fig, ax = plt.subplots(figsize=(10, 2.8))
        hop = max(128, len(y) // 1500)
        freq, time, power = spectrogram(y.astype(float) / 32768, FS, nperseg=512, noverlap=384)
        stride = max(1, hop // 128)
        image = ax.pcolormesh(
            time[::stride],
            freq[:76],
            10 * np.log10(np.maximum(power[:76, ::stride], 1e-14)),
            shading="auto",
            cmap="viridis",
            vmin=-120,
            vmax=-35,
        )
        fig.colorbar(image, ax=ax, label="PSD (dBFS/Hz)")
        ax.set(xlabel="Original time (s)", ylabel="Frequency (Hz)", title="Candidate spectrum")
        finish(fig, "spectrum.png")


def show(value):
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.5g}"
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def esc(value):
    return html.escape(show(value), quote=True)


def html_page(result, manifest):
    m = result["measurements"]
    items = result["items"]
    bad = [i for i in items if i["blocking"] and i["status"] != "PASS"]
    missing = sum(i["status"] in ("NOT_RUN", "INVALID", "ERROR") for i in items)
    event = next((e for e in m.get("events") or [] if e["kind"] == "unexpected silence"), None)
    positions = [
        v
        for v in (event["start_frame"] if event else None, m.get("first_difference"))
        if v is not None
    ]
    stamp = min(positions) if positions else None
    first = f"{stamp} · {stamp / FS:.6f} s" if stamp is not None else "None established"
    decision = result["decision"]
    reasons = " · ".join(i["metric"] + " / " + i["reason_code"] for i in bad)
    rows = "".join(
        "<tr>"
        + "".join(
            "<td>" + esc(i[k]) + "</td>"
            for k in (
                "test_id",
                "metric",
                "value",
                "unit",
                "expected",
                "tolerance",
                "status",
                "reason_code",
            )
        )
        + "</tr>"
        for i in items
    )
    images = "".join(
        f'<img src="figures/{name}" alt="{name}">'
        for name in ("overview.png", "detail.png", "spectrum.png")
        if "figures/" + name in manifest.get("files", {})
    )
    scope = result["scope"]
    title = "Digital path only" if scope == "digital-release" else scope
    if manifest.get("mode") == "simulated":
        title += " · SIMULATED CAPTURE"
    if result["build_id"] == "regressed":
        title += " · AQ-001 controlled regression"
    if m.get("events") and any(e["kind"] == "intentional mute" for e in m["events"]):
        title += " · Declared mute control"
    action = {
        "PASS": "Review the tested scope before release.",
        "BLOCK": "Hold this build and inspect the first mismatch.",
        "INCONCLUSIVE": "Resolve missing or invalid evidence and repeat.",
    }[decision]
    color = {"PASS": "#17705d", "BLOCK": "#b94728", "INCONCLUSIVE": "#8c641b"}[decision]
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Audio quality · {esc(decision)}</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#f3f5f7;color:#142942;font:15px/1.5 system-ui,sans-serif}}
main{{max-width:1120px;padding:24px;margin:auto}}header,section{{background:white;padding:22px;margin-bottom:16px;border:1px solid #dce2e7;border-radius:12px}}
header{{border-top:6px solid {color}}}
h1{{font-size:34px;margin:6px 0}}h2{{font-size:20px}}small{{color:#4b6176}}strong{{display:block;font-size:19px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:18px}}
table{{border-collapse:collapse;width:100%;font-size:13px}}td,th{{text-align:left;padding:9px;border-bottom:1px solid #dce2e7}}
th{{background:#edf3f7}}img{{width:100%;height:auto}}section{{overflow:auto}}pre{{white-space:pre-wrap;overflow-wrap:anywhere}}
</style><main><header><small>AUDIO QUALITY TESTBENCH &nbsp; / &nbsp; {esc(title)} &nbsp; / &nbsp; {esc(result["build_id"])}</small>
<h1>{esc(decision)}</h1>{esc(action)}<p>{esc(reasons)}</p><div class="grid">
<div>First event or PCM difference<strong>{esc(first)}</strong></div>
<div>Frames vs reference<strong>{esc(m.get("delta_frames"))}</strong></div>
<div>Marker span change (ms)<strong>{esc(m.get("span_delta_ms"))}</strong></div>
<div>Available / missing<strong>{len(items) - missing} / {missing}</strong></div></div>
<p>Digital · {esc(result.get("digital_decision", "Unavailable"))} &nbsp; | &nbsp; Acoustic evidence · {esc(result["acoustic"]["state"])} &nbsp; | &nbsp; {esc(manifest.get("baseline", "Direct PCM contract"))}</p>
<small>{esc(manifest.get("started_utc"))} · {esc(manifest.get("run_id"))}</small></header>
<section><h2>Timeline and spectrum</h2>{images or "No waveform evidence available."}
<pre>{esc(m.get("events"))}</pre></section>
<section><h2>Measurements and limits</h2><table><tr><th>ID</th><th>Metric</th><th>Value</th><th>Unit</th><th>Target</th><th>±</th><th>Status</th><th>Reason</th></tr>{rows}</table>
<p>Four points relative to 1 kHz (dB) · {esc(m.get("bands_db"))}</p>
<p>File offsets use the unwarped sample clock. See docs/measurement-contract.md for formulas and applicability.</p>
<details><summary>Window, alignment and acquisition evidence</summary><pre>{esc(m)}\n{esc(result["acoustic"])}</pre></details>
<pre>{esc(result["errors"])}</pre></section><section><h2>Reproduction</h2><pre>{esc(manifest.get("command"))}</pre>
<details><summary>Build, parameters and checksums</summary><pre>{esc(json.dumps(manifest, indent=2))}</pre></details></section></main></html>"""


def verify(folder):
    manifest = load(folder / "manifest.json")
    required = {"results.json", "profile.snapshot.json", "events.csv", "reproduce.txt"}
    if not required.issubset(manifest["files"]):
        raise ValueError("Missing mandatory evidence")
    for name, digest in manifest["files"].items():
        path = (folder / name).resolve()
        if not path.is_relative_to(folder.resolve()) or sha(path) != digest:
            raise ValueError(f"Evidence mismatch: {name}")
    result = load(folder / "results.json")
    if manifest["mode"] in ("check", "live") and not result["errors"]:
        needed = {
            "candidate.wav",
            "reference.wav",
            "candidate.reads.jsonl",
            "candidate.plan.json",
            "stimulus.json",
        }
        if not needed.issubset(manifest["files"]):
            raise ValueError("Missing renderer evidence")
    if (folder / "report.html").read_text(encoding="utf-8") != html_page(result, manifest):
        raise ValueError("HTML differs from the measured result")
    return result, manifest
