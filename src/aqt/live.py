"""Manual Windows duplex protocol. No driver is imported at module load."""

import os
import statistics
import sys
import time
from pathlib import Path

import numpy as np

from .audio import FS, fingerprint, load, read_wav, save_json, standard, write_wav
from .measure import analyze
from .process import render
from .report import verify

PADDING = FS // 2


def driver():
    if sys.platform != "win32":
        raise RuntimeError("Live acquisition requires native Windows")
    import sounddevice

    return sounddevice


def devices(backend=None):
    sd = backend or driver()
    apis = sd.query_hostapis()
    return [
        {
            "id": i,
            "name": d["name"],
            "api": apis[d["hostapi"]]["name"],
            "input": d["max_input_channels"],
            "output": d["max_output_channels"],
            "rate": d["default_samplerate"],
        }
        for i, d in enumerate(sd.query_devices())
    ]


def resolve_devices(sd, pair):
    available = devices(sd)
    if any(i < 0 or i >= len(available) for i in pair):
        raise ValueError("Device unavailable. Run aqt devices again.")
    mic, speaker = [available[i] for i in pair]
    if mic["api"] != speaker["api"] or mic["input"] < 1 or speaker["output"] < 1:
        raise ValueError("Select one input and one output on the same host API")
    for check, idx in zip((sd.check_input_settings, sd.check_output_settings), pair):
        check(device=idx, channels=1, dtype="float32", samplerate=FS)
    return mic, speaker


def validate_playback(reference, candidate):
    # Only an exact canonical waveform or a short zero insertion can reach the stream.
    clean, _ = standard()
    if not np.array_equal(reference, clean) or candidate.dtype != np.int16:
        raise ValueError("Use the generated PCM16 reference")
    extra = len(candidate) - len(clean)
    if (
        extra < 0
        or extra > 4800
        or np.abs(candidate.astype(float)).max() > 32768 * 10 ** (-24 / 20)
    ):
        raise ValueError("Unsafe level or duration")
    mismatch = np.flatnonzero(candidate[: len(clean)] != clean)
    start = int(mismatch[0]) if mismatch.size else len(clean)
    if not np.array_equal(candidate, np.insert(clean, start, np.zeros(extra, dtype=np.int16))):
        raise ValueError("Unrecognized playback waveform")


def duplex(sd, pair, signal, timeout=None):
    schedule = np.pad(signal.astype("float32") / 32768, (PADDING, PADDING))
    capture = np.zeros_like(schedule)
    cursor = 0
    flags = []

    def callback(indata, outdata, frames, timing, status):
        nonlocal cursor
        n = min(frames, len(schedule) - cursor)
        outdata.fill(0)
        outdata[:n, 0] = schedule[cursor : cursor + n]
        capture[cursor : cursor + n] = indata[:n, 0]
        if status and len(flags) < 16:
            flags.append((cursor, status))
        cursor += n
        if cursor == len(schedule):
            raise sd.CallbackStop

    stream = sd.Stream(
        device=pair,
        channels=(1, 1),
        dtype="float32",
        samplerate=FS,
        blocksize=480,
        callback=callback,
    )
    deadline = time.monotonic() + (timeout if timeout is not None else len(schedule) / FS + 4)
    timed_out = False
    try:
        rate = float(stream.samplerate)
        if abs(rate - FS) > 0.1:
            raise ValueError("Duplex sample rate is incompatible with 48 kHz")
        stream.start()
        while stream.active:
            if time.monotonic() > deadline:
                timed_out = True
                break
            time.sleep(0.01)
    finally:
        try:
            if stream.active:
                stream.abort()
        finally:
            stream.close()
    state = {
        "rate": rate,
        "frames": cursor,
        "complete": cursor == len(schedule),
        "timeout": timed_out,
        "flags": [{"frame": idx, "status": str(value)} for idx, value in flags],
    }
    return np.clip(np.rint(capture * 32768), -32768, 32767).astype("<i2"), state


def observe(x, y, table, profile, state):
    limits = profile["acoustic"]
    trial = {"stream": state, "valid": False}
    if not state["complete"] or state["timeout"] or state["flags"]:
        return dict(trial, reason="STREAM_INVALID")
    config = {**profile, "sync": {**profile["sync"], "radius": FS, "window_slack_frames": 480}}
    m = analyze(x, y, table, config)
    trial.update(
        head=m["head"],
        tail=m["tail"],
        level_db=m["level_db"],
        span_delta_ms=m["span_delta_ms"],
        tone_dbfs=m["tone_dbfs"],
        noise_dbfs=m["noise_dbfs"],
        events=m["events"],
        tone_to_background_db=m["tone_to_background_db"],
        bands_db=m["bands_db"],
        rails=m["rails"],
        frequency_hz=m["frequency_hz"],
        thd_pct=m["thd_pct"],
    )
    if any(m[k]["offset"] is None for k in ("head", "tail")):
        return dict(trial, reason="UNTRUSTED_MARKERS")
    if m["tone_dbfs"] is None or m["tone_dbfs"] < limits["minimum_rms_dbfs"]:
        return dict(trial, reason="WEAK_OR_UNRESOLVED_TONE")
    if (
        sum(m["rails"][k + "_fraction"] for k in ("positive", "negative"))
        >= limits["max_rail_fraction"]
    ):
        return dict(trial, reason="SATURATED_INPUT")
    return dict(
        trial, valid=True, reason="OK", observed_offset_ms=m["head_offset_ms"] - PADDING / 48
    )


def summary(trials, side):
    valid = [r for r in trials if r["side"] == side and r["valid"]]
    result = {"valid": len(valid)}
    for key in ("level_db", "span_delta_ms", "observed_offset_ms"):
        values = [r[key] for r in valid]
        if values:
            result[key] = {"median": statistics.median(values), "range": max(values) - min(values)}
    return result


def freeze(folder, name):
    from .engine import BASELINES, named

    result, manifest = verify(folder)
    a = result["acoustic"]
    limits = load(folder / "profile.snapshot.json")["acoustic"]
    if (
        a.get("simulated", True)
        or a["state"] != "EXPLORATORY"
        or a["summary"]["A"]["valid"] < limits["minimum_pairs"]
    ):
        raise ValueError("Review three valid hardware controls first")
    control = a["summary"]["A"]
    if (
        control["level_db"]["range"] > limits["control_range_db"]
        or control["span_delta_ms"]["range"] > limits["control_span_ms"]
    ):
        raise ValueError("Unstable controls. Repeat in a quiet environment.")
    BASELINES.mkdir(exist_ok=True)
    save_json(
        named(BASELINES, name + ".device.json"),
        {
            "source": folder.name,
            "identity": a["identity"],
            "control": control,
            "limits": limits,
            "source_hash": fingerprint(manifest),
        },
    )


def acquire(args, folder, x, y, table, profile, result, manifest, backend=None, confirm=None):
    from .engine import BASELINES, RUNS, named, row

    simulated = backend is not None
    a = result["acoustic"] = {
        "state": "NOT_RUN",
        "simulated": simulated,
        "trials": [],
        "preview": args.repeats == 1,
    }
    result["scope"] = "combined" if args.combined else "desktop-acoustic"

    def end(state, reason, status):
        a.update(state=state, reason=reason)
        result["items"].append(
            row(
                args.build,
                "AQ-15",
                "paired_acquisition",
                a.get("summary"),
                "trials",
                status,
                reason,
            )
        )

    if not simulated and (os.getenv("CI") or not sys.stdin.isatty() or not sys.stdout.isatty()):
        return end("NOT_RUN", "INTERACTIVE_TERMINAL_REQUIRED", "NOT_RUN")
    try:
        validate_playback(x, y)
        pair = (args.input, args.output)
        sd = backend or driver()
        mic, speaker = resolve_devices(sd, pair)
        identity = fingerprint(
            {
                "devices": [mic, speaker],
                "profile": profile,
                "conditions": args.conditions,
                "stimulus": table,
            }
        )
        a["identity"] = identity
        limits = profile["acoustic"]
        frozen = None
        if args.device_profile:
            frozen = load(named(BASELINES, args.device_profile + ".device.json"))
            reviewed, source = verify(named(RUNS, frozen["source"]))
            if (
                frozen["identity"] != identity
                or frozen["source_hash"] != fingerprint(source)
                or frozen["control"] != reviewed["acoustic"]["summary"]["A"]
                or reviewed["acoustic"]["identity"] != identity
                or frozen["limits"] != limits
                or reviewed["acoustic"].get("simulated", True)
            ):
                return end("INVALID", "CONTROL_CHANGED_REVIEW_REQUIRED", "INVALID")
        baseline = x
        if not simulated:
            output = folder / "control.wav"
            manifest["control_build"] = render(folder / "reference.wav", output, {}, "reference")
            baseline = read_wav(output)
            if not np.array_equal(baseline, x):
                return end("INVALID", "DIGITAL_CONTROL_MISMATCH", "INVALID")
            print(
                f"Input {mic} | Output {speaker}\nUse built-in speakers at LOW volume in a quiet room without conversation. Avoid headphones."
            )
            print(
                f"Sweeps and tones at <= -24 dBFS, one preflight + {args.repeats} A/B pairs, 9.0–9.1 s each including padding. Ctrl+C stops."
            )
            print("Raw capture:", "private folder" if args.save_recording else "memory only")
        allowed = confirm() if simulated else input("Type PLAY to start: ").strip() == "PLAY"
        if not allowed:
            return end("NOT_RUN", "DECLINED", "NOT_RUN")

        def take(signal, index):
            if resolve_devices(sd, pair) != (mic, speaker):
                raise ValueError("Device configuration changed")
            capture, state = duplex(sd, pair, signal)
            if args.save_recording:
                private = Path("private") / folder.name
                private.mkdir(parents=True, exist_ok=True)
                write_wav(private / f"{index}.wav", capture)
            return observe(x, capture, table, profile, state)

        a["preflight"] = take(baseline, "preflight")
        if not a["preflight"]["valid"]:
            return end("INVALID", a["preflight"]["reason"], "INVALID")
        for i in range(args.repeats):
            for side in "AB" if i % 2 == 0 else "BA":
                trial = take(baseline if side == "A" else y, f"{i}-{side}")
                a["trials"].append(dict(trial, side=side, pair=i))
        a["summary"] = {side: summary(a["trials"], side) for side in "AB"}
        matched = [
            t for t in a["trials"] if all(s["valid"] for s in a["trials"] if s["pair"] == t["pair"])
        ]
        first, second = (summary(matched, side) for side in "AB")
        valid_pairs = sum(
            all(t["valid"] for t in a["trials"][i : i + 2]) for i in range(0, len(a["trials"]), 2)
        )
        a["valid_pairs"] = valid_pairs
        if valid_pairs == 0:
            return end("INVALID", "NO_VALID_PAIRS", "INVALID")
        if not frozen or simulated or valid_pairs < limits["minimum_pairs"] or not args.combined:
            return end(
                "EXPLORATORY",
                "DIAGNOSTIC_ONLY" if not args.combined else "NO_QUALIFIED_HARDWARE_CONTROL",
                "INVALID",
            )
        for key, bound in (("level_db", "control_range_db"), ("span_delta_ms", "control_span_ms")):
            if (
                first[key]["range"] > limits[bound]
                or abs(first[key]["median"] - frozen["control"][key]["median"]) > limits[bound]
            ):
                return end("INVALID", "CONTROL_OUTSIDE_FROZEN_RANGE", "INVALID")
        passed = all(
            abs(first[key]["median"] - second[key]["median"]) <= limits[bound]
            for key, bound in (
                ("level_db", "control_range_db"),
                ("span_delta_ms", "control_span_ms"),
            )
        )
        return end(
            "MEASURED",
            "PAIRED_IN_LIMIT" if passed else "PAIRED_OUT_OF_LIMIT",
            "PASS" if passed else "FAIL",
        )
    except (OSError, ValueError, RuntimeError, ImportError, EOFError) as error:
        a["diagnostic"] = str(error)
        return end("INVALID", "DEVICE_OR_CONFIGURATION_UNAVAILABLE", "INVALID")
    except Exception as error:
        if type(error).__name__ != "PortAudioError":
            raise
        a["diagnostic"] = str(error)
        return end("INVALID", "DUPLEX_UNAVAILABLE", "INVALID")
