"""Run lifecycle and decision policy, downstream of the independent measurements."""

import csv
import json
import platform
import re
import subprocess
import time
import uuid
import zipfile
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path

import numpy as np
from jsonschema import validate

from .audio import fingerprint, generate, load, read_wav, save_json, sha, standard
from .measure import analyze, decide
from .process import DLL, ROOT, render
from .report import figures, html_page, verify

PROFILE = ROOT / "profiles/digital-release.json"
SCHEMA = ROOT / "schemas/results-v1.json"
RUNS = Path("runs")
BASELINES = Path("baselines")


def utc():
    return datetime.now(UTC).isoformat()


def new_folder():
    folder = RUNS / (datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ_") + uuid.uuid4().hex[:8])
    folder.mkdir(parents=True, exist_ok=False)
    return folder


def named(root, name):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,99}", name):
        raise ValueError("Invalid local identifier")
    path = root / name
    if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("Invalid local path")
    return path


def source_id():
    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(ROOT), *args], stderr=subprocess.DEVNULL, timeout=8, text=True
        ).strip()

    try:
        version = git("rev-parse", "HEAD")
        dirty = bool(git("status", "--porcelain"))
    except (OSError, subprocess.SubprocessError):
        version, dirty = None, None
    files = [
        *ROOT.glob("src/aqt/*.py"),
        *ROOT.glob("dotnet/AudioRenderer/*.cs"),
        *ROOT.glob("tests/fixtures/*.cs"),
        PROFILE,
        SCHEMA,
    ]
    return {
        "commit": version,
        "dirty": dirty,
        "snapshot": fingerprint({f.name: sha(f) for f in files}),
    }


def row(
    build, test, metric, value, unit, status, reason, expected=None, tolerance=None, blocking=True
):
    return {
        "build_id": build,
        "test_id": test,
        "metric": metric,
        "value": value,
        "unit": unit,
        "status": status,
        "reason_code": reason,
        "expected": expected,
        "tolerance": tolerance,
        "blocking": blocking,
        "evidence": "results.json#/measurements",
    }


def assess(build, m, profile, expected_equal, plan):
    rows = []
    limits = profile["blocking"]

    def add(test, key, value, unit, expected=None, tol=None, reason=None, gate=False):
        status = "INFO"
        code = reason or "OBSERVED"
        if gate:
            status = (
                "INVALID" if value is None else "PASS" if abs(value - expected) <= tol else "FAIL"
            )
            code = {"PASS": "IN_LIMIT", "FAIL": "OUT_OF_LIMIT", "INVALID": reason or "NO_WINDOW"}[
                status
            ]
        rows.append(row(build, test, key, value, unit, status, code, expected, tol, gate))

    exploratory = m["mode"] == "exploratory"
    for key in (
        "reference_frames",
        "candidate_frames",
        "delta_frames",
        "prefix",
        "suffix",
        "first_difference",
    ):
        add("AQ-01", key, m[key], "frames", reason="IDENTICAL" if m[key] is None else None)
    if exploratory:
        add("AQ-10", "waveform_rms", m["difference_rms"], "PCM")
        add("AQ-10", "alignment", m["local_alignment"], "frames")
        for key in ("peak_reference", "peak_candidate"):
            add("AQ-10", key, m[key], "PCM")
        return rows
    add("AQ-02", "expected_pcm_match", int(expected_equal), "boolean", 1, 0, gate=True)
    for key in ("head_offset_ms", "tail_offset_ms", "span_delta_ms"):
        role = key.split("_")[0]
        add(
            "AQ-06",
            key,
            m[key],
            "ms",
            reason=m.get(role, {}).get("reason", "NO_MARKER") if m[key] is None else None,
        )
    transformed = bool(plan.get("mute_end") or plan.get("gain", 1) == 0)
    # A muted or zero-gain window is covered by the exact independent transform oracle.
    if plan.get("mute_end"):
        declared = [plan["mute_start"], plan["mute_end"]]
        for event in m.get("events") or []:
            if declared[0] <= event["start_frame"] and event["end_frame"] <= declared[1]:
                event["kind"] = "intentional mute"
        add("AQ-04", "configured_mute", declared, "frames", reason="DECLARED_MUTE")
    if not transformed:
        add(
            "AQ-05",
            "silence_count",
            len(m["events"]) if m["events"] is not None else None,
            "events",
            limits["max_events"],
            0,
            m.get("missing"),
            True,
        )
        add(
            "AQ-07",
            "level_db",
            m["level_db"],
            "dB",
            float(20 * np.log10(plan.get("gain", 1))),
            limits["level_db"],
            m.get("missing"),
            True,
        )
        add(
            "AQ-07",
            "frequency_hz",
            m["frequency_hz"],
            "Hz",
            1000,
            limits["frequency_hz"],
            m.get("missing"),
            True,
        )
        for hz in ("500", "1000", "2000", "4000"):
            add(
                "AQ-07",
                hz + " Hz normalized",
                (m["bands_db"] or {}).get(hz),
                "dB",
                0,
                limits["band_db"],
                m.get("missing"),
                True,
            )
    for key, unit in (
        ("tone_dbfs", "dBFS"),
        ("noise_dbfs", "dBFS"),
        ("tone_to_background_db", "dB"),
        ("snr_db", "dB"),
        ("thd_pct", "%"),
        ("rails", "fraction / frames"),
    ):
        reason = None
        if m[key] is None:
            reason = m.get("snr_state" if key == "snr_db" else "noise_state") or m.get(
                "missing", "NO_WINDOW"
            )
        add("AQ-08", key, m[key], unit, reason=reason)
    return rows


def baseline_record(folder):
    result, manifest = verify(folder)
    if (
        result["decision"] != "PASS"
        or result["scope"] != "digital-release"
        or manifest["mode"] != "check"
    ):
        raise ValueError("Approval requires a reviewed passing digital run")
    return {
        "run_id": folder.name,
        "contract": manifest["contract"],
        "build": manifest["build"],
        "reference": manifest["files"]["reference.wav"],
        "candidate": manifest["files"]["candidate.wav"],
    }


def approve(folder, name):
    record = baseline_record(folder)
    BASELINES.mkdir(exist_ok=True)
    save_json(named(BASELINES, name + ".json"), record)


def show_baseline(name):
    record = load(named(BASELINES, name + ".json"))
    if record != baseline_record(named(RUNS, record["run_id"])):
        raise ValueError("Baseline changed since approval")
    return record


def plan_for(args):
    plan = {}
    if args.scenario == "short-read":
        plan.update(offset=192000, limit=960)
    if args.scenario == "random":
        plan["seed"] = args.seed
    if args.gain != 1:
        plan["gain"] = args.gain
    if args.mute:
        plan.update(mute_start=args.mute[0], mute_end=args.mute[1])
    return plan


def expected_pcm(x, plan):
    samples = np.clip(np.rint(x.astype(float) * plan.get("gain", 1)), -32768, 32767).astype("<i2")
    samples[plan.get("mute_start", 0) : plan.get("mute_end", 0)] = 0
    return samples


def finish(folder, start, manifest, result):
    m = result["measurements"]
    with (folder / "events.csv").open("x", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "start_frame",
                "end_frame",
                "start_s",
                "end_s",
                "duration_ms",
                "kind",
                "confidence",
                "deepest_drop_db",
                "depth_status",
            ],
        )
        writer.writeheader()
        writer.writerows(m.get("events") or [])
    verdict, code = decide([r["status"] for r in result["items"] if r["blocking"]])
    if result.pop("cancelled", False):
        code = 130
    result.update(decision=verdict, exit_code=code)
    validate(result, load(SCHEMA))
    save_json(folder / "results.json", result)
    (folder / "reproduce.txt").write_text(manifest["command"] + "\n", encoding="utf-8")
    with (folder / "trace.jsonl").open("a", encoding="utf-8") as trail:
        trail.write(
            json.dumps({"utc": utc(), "state": verdict, "code": code, "errors": result["errors"]})
            + "\n"
        )
    manifest.update(ended_utc=utc(), duration_s=round(time.monotonic() - start, 5))
    manifest["files"] = {
        p.relative_to(folder).as_posix(): sha(p)
        for p in folder.rglob("*")
        if p.is_file() and p.name != "trace.jsonl"
    }
    manifest["trace_sha256"] = sha(folder / "trace.jsonl")
    save_json(folder / "manifest.json", manifest)
    (folder / "report.html").write_text(html_page(result, manifest), encoding="utf-8")
    print(f"{verdict} exit={code} {folder / 'report.html'}")
    for error in result["errors"]:
        print(error)
    return code


def execute(args, command):
    from_file = args.action == "compare"
    build = "import" if from_file else args.build
    exploratory = from_file and args.profile == "explore"
    start = time.monotonic()
    stamp = utc()
    folder = new_folder()
    profile = load(PROFILE)
    save_json(folder / "profile.snapshot.json", profile)
    manifest = {
        "run_id": folder.name,
        "started_utc": stamp,
        "source": source_id(),
        "platform": platform.platform(),
        "command": command,
        "python": platform.python_version(),
        "mode": args.action,
        "profile_sha256": fingerprint(profile),
        "limits": profile,
        "dependencies": {
            p: metadata.version(p)
            for p in ("numpy", "scipy", "sounddevice", "matplotlib", "jsonschema", "psutil")
        },
    }
    result = {
        "schema_version": "1.0",
        "build_id": build,
        "scope": "file-exploration" if exploratory else "digital-release",
        "items": [],
        "measurements": {},
        "acoustic": {"state": "NOT_RUN"},
        "errors": [],
    }
    rows = result["items"]
    with (folder / "trace.jsonl").open("x", encoding="utf-8") as f:
        f.write(json.dumps({"utc": stamp, "state": "started", "mode": args.action}) + "\n")
    try:
        if args.action == "live":
            result["scope"] = "combined" if args.combined else "desktop-acoustic"
        plan = {}
        if from_file:
            source, output = Path(args.reference), Path(args.candidate)
            x, y = read_wav(source), read_wav(output)
            manifest["import_sha256"] = [sha(source), sha(output)]
            table = None
            if not exploratory:
                ref, table = standard()
                if not np.array_equal(x, ref):
                    raise ValueError(
                        "Reference does not match speech_path_v1. Use --profile explore."
                    )
                save_json(folder / "stimulus.json", table)
        else:
            generated = folder / "input"
            table = generate(generated)
            for name in ("reference.wav", "stimulus.json"):
                (generated / name).rename(folder / name)
            generated.rmdir()
            source, output = folder / "reference.wav", folder / "candidate.wav"
            x = read_wav(source)
            if not np.isfinite(args.gain) or not np.isfinite(args.timeout) or args.timeout <= 0:
                raise ValueError("Gain must be finite and timeout must be finite and positive")
            plan = plan_for(args)
            manifest["read_plan"] = plan
            manifest["build"] = render(
                source, output, plan, build, args.renderer or DLL, args.timeout
            )
            if sha(source) != table["sha256"]:
                raise RuntimeError("Renderer modified the reference")
            y = read_wav(output)
        manifest["contract"] = {
            "profile": fingerprint(profile),
            "reference": sha(source),
            "schedule": fingerprint(table),
            "algorithm": fingerprint(
                [sha(ROOT / f"src/aqt/{part}.py") for part in ("measure", "engine", "audio")]
            ),
            "transforms": [plan.get("gain", 1), plan.get("mute_start", 0), plan.get("mute_end", 0)],
        }
        baseline = getattr(args, "baseline", None)
        if baseline:
            record = show_baseline(baseline)
            changes = [k for k, v in manifest["contract"].items() if v != record["contract"].get(k)]
            if changes:
                raise ValueError("Re-review baseline after changes to " + ", ".join(changes))
            manifest["baseline"] = f"{baseline} / {record['run_id']}"
        m = analyze(x, y, table, profile)
        result["measurements"] = m
        rows.extend(assess(build, m, profile, np.array_equal(expected_pcm(x, plan), y), plan))
        result["digital_decision"] = decide([r["status"] for r in rows if r["blocking"]])[0]
        if table:
            manifest["measurement_windows"] = table["windows"]
        if args.action == "live":
            from .live import acquire

            acquire(args, folder, x, y, table, profile, result, manifest)
        figures(folder, x, y, m)
    except KeyboardInterrupt:
        result["cancelled"] = True
        result["errors"].append("Cancelled by operator")
        rows.append(row(build, "AQ-12", "execution", None, "state", "INVALID", "CANCELLED"))
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError, KeyError) as error:
        result["errors"].append(f"{type(error).__name__}: {error}")
        rows.append(row(build, "AQ-12", "execution", None, "state", "ERROR", "RUN_ERROR"))
    return finish(folder, start, manifest, result)


def export(folder):
    """Build a new allowlisted summary. No source paths, raw logs, audio or user strings."""
    result, manifest = verify(folder)
    validate(result, load(SCHEMA))
    m = result["measurements"]
    safe = {
        k: m[k]
        for k in (
            "reference_frames",
            "candidate_frames",
            "delta_frames",
            "head_offset_ms",
            "tail_offset_ms",
            "span_delta_ms",
            "first_difference",
            "level_db",
            "frequency_hz",
            "thd_pct",
        )
        if type(m.get(k)) in (int, float)
    }
    verdict = result["decision"]
    content = json.dumps({"decision": verdict, "metrics": safe}, indent=2, allow_nan=False)
    out = folder / "public-safe.zip"
    with zipfile.ZipFile(out, "x", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("results.json", content)
        z.writestr(
            "report.html",
            f'<!doctype html><meta charset="utf-8"><title>Measured summary</title><h1>{verdict}</h1><pre>{content}</pre>',
        )
        if (
            manifest["mode"] == "check"
            and not result["errors"]
            and manifest["build"]["implementation"] in ("reference", "regressed", "fixed")
        ):
            plan = manifest["read_plan"]
            if all(type(v) in (float, int) for v in plan.values()):
                implementation = manifest["build"]["implementation"]
                scenario = (
                    "short-read" if "offset" in plan else "random" if "seed" in plan else "normal"
                )
                cmd = f"aqt check --build {implementation} --scenario {scenario}"
                if "seed" in plan:
                    cmd += f" --seed {plan['seed']}"
                if "gain" in plan:
                    cmd += f" --gain {plan['gain']}"
                if "mute_end" in plan:
                    cmd += f" --mute {plan['mute_start']} {plan['mute_end']}"
                z.writestr("reproduce.txt", cmd + "\nUse the reviewed renderer locally.\n")
    print(out)
