"""Pure measurements. No path, variant, injection plan, expected fault or trace enters here."""

import math

import numpy as np
from scipy.signal import correlate

from .audio import FS


def decide(required):
    if "FAIL" in required:
        return "BLOCK", 3 if "ERROR" in required else 1
    if "ERROR" in required:
        return "INCONCLUSIVE", 3
    if not required or any(status != "PASS" for status in required):
        return "INCONCLUSIVE", 2
    return "PASS", 0


def rms(x):
    return float(np.sqrt(np.mean(np.square(x, dtype=float)))) if len(x) else 0.0


def ratio(a, b):
    return 20 * math.log10(a / b) if a > 1e-12 and b > 1e-12 else None


def power_db(x):
    return ratio(rms(x), 32768)


def difference(x, y):
    n = min(len(x), len(y))
    unequal = np.flatnonzero(x[:n] != y[:n])
    prefix = int(unequal[0]) if unequal.size else n
    suffix = 0
    if n:
        mismatched = np.flatnonzero(x[-n:][::-1] != y[-n:][::-1])
        suffix = int(mismatched[0]) if mismatched.size else n
    delta = len(y) - len(x)
    kind = "identical" if not delta and prefix == n else "replacement"
    interval = None
    if delta:
        kind = "complex"
        if prefix + suffix >= n:
            kind = "insertion" if delta > 0 else "deletion"
            interval = [n - suffix, prefix]
    return {
        "reference_frames": len(x),
        "candidate_frames": len(y),
        "delta_frames": delta,
        "prefix": prefix,
        "suffix": suffix,
        "first_difference": None if kind == "identical" else prefix,
        "edit": kind,
        "possible_edit_starts": interval,
    }


def locate(y, marker, start, cfg):
    """Absolute normalized correlation with local DC removal and sidelobe exclusion."""
    a = max(0, start - cfg["radius"])
    b = min(len(y), start + len(marker) + cfg["radius"])
    z = y[a:b].astype(float)
    ref = marker.astype(float) - np.mean(marker)
    n = len(ref)
    if len(z) < n or rms(ref) < 1e-9:
        return {
            "offset": None,
            "reason": "NO_WINDOW",
            "peak": None,
            "second": None,
            "position": None,
        }

    def sums(values):
        c = np.r_[0, np.cumsum(values)]
        return c[n:] - c[:-n]

    energy = np.maximum(0, sums(z * z) - sums(z) ** 2 / n)
    norm = np.sqrt(energy * np.dot(ref, ref))
    scores = np.divide(
        np.abs(correlate(z, ref, "valid", method="fft")),
        norm,
        out=np.zeros_like(norm),
        where=norm > 1e-8,
    )
    index = int(np.argmax(scores))
    peak = min(1.0, float(scores[index]))
    scores[max(0, index - cfg["exclude_frames"]) : index + cfg["exclude_frames"] + 1] = 0
    second = float(scores.max())
    reason = "OK"
    if peak < cfg["min_corr"]:
        reason = "WEAK_MARKER"
    elif peak - second < cfg["min_margin"]:
        reason = "AMBIGUOUS_MARKER"
    return {
        "offset": index + a - start if reason == "OK" else None,
        "reason": reason,
        "peak": peak,
        "second": second,
        "position": index + a,
        "margin": peak - second,
    }


def runs(mask):
    return np.flatnonzero(np.diff(np.r_[False, mask, False])).reshape(-1, 2)


def rails(y):
    result = {}
    for name, value in (("positive", 32767), ("negative", -32768)):
        mask = y == value
        result[name + "_fraction"] = float(np.mean(mask))
        result[name + "_longest"] = max((int(b - a) for a, b in runs(mask)), default=0)
    return result


def events(reference, candidate, start, profile):
    cfg = profile["silence"]
    width = cfg["window_frames"]
    n = min(len(reference), len(candidate)) // width
    if not n:
        return []

    def levels(samples):
        frames = samples[: n * width].astype(float).reshape(n, width)
        return np.sqrt(np.mean(frames**2, axis=1))

    x, y = levels(reference), levels(candidate)
    drop = 20 * np.log10(np.maximum(x, 1e-12) / np.maximum(y, 1e-12))
    result = []
    for i, j in runs((x > 1e-9) & (drop >= cfg["drop_db"])):
        length = int(j - i) * width
        if length * 1000 >= cfg["minimum_ms"] * FS:
            a = int(start + i * width)
            result.append(
                {
                    "start_frame": a,
                    "end_frame": a + length,
                    "start_s": a / FS,
                    "end_s": (a + length) / FS,
                    "duration_ms": length / 48,
                    "kind": "unexpected silence",
                    "confidence": "energy threshold",
                    "deepest_drop_db": None if np.min(y[i:j]) == 0 else float(drop[i:j].max()),
                    "depth_status": "ZERO_ENERGY" if np.min(y[i:j]) == 0 else "MEASURED",
                }
            )
    return result


def spectrum(samples, profile):
    result = {"frequency_hz": None, "thd_pct": None, "window_frames": len(samples), "bin_hz": None}
    if len(samples) < FS // 10 or rms(samples) < 1e-9:
        return result
    y = samples.astype(float)
    amp = np.abs(np.fft.rfft((y - y.mean()) * np.hanning(len(y))))
    cfg = profile["diagnostics"]
    k = int(np.argmax(amp))
    if k < 2 or k >= len(amp) - 2 or amp[k] ** 2 < cfg["min_peak_share"] * np.dot(amp, amp):
        return result
    left, center, right = np.log(np.maximum(amp[k - 1 : k + 2], 1e-15))
    offset = 0.5 * (left - right) / (left - 2 * center + right)
    step = FS / len(y)
    result.update(frequency_hz=float((k + offset) * step), bin_hz=step)
    width = cfg["half_width_bins"]

    def power(order):
        i = round((k + offset) * order)
        return float(np.sum(amp[i - width : i + width + 1] ** 2))

    if (k + offset) * cfg["harmonics"] + width < len(amp) and k > 2 * width:
        harmonics = sum(power(h) for h in range(2, cfg["harmonics"] + 1))
        result["thd_pct"] = 100 * math.sqrt(harmonics / power(1))
    return result


def analyze(x, y, table, profile):
    if not len(x) or not len(y):
        raise ValueError("Empty PCM")
    m = difference(x, y)
    m.update(
        peak_reference=int(np.abs(x.astype(float)).max()),
        peak_candidate=int(np.abs(y.astype(float)).max()),
        rails=rails(y),
        events=None,
        mode="exploratory" if table is None else "scheduled",
    )
    if table is None:
        n = min(len(x), len(y))
        m["difference_rms"] = rms(x[:n].astype(float) - y[:n])
        width = min(n // 2, 9600)
        if width >= 480:
            # One local anchor cannot establish a global time map for arbitrary audio.
            index = int(np.argmax(np.abs(x[:n].astype(float))))
            start = min(max(0, index - width // 2), n - width)
            m["local_alignment"] = locate(y, x[start : start + width], start, profile["sync"])
        else:
            m["local_alignment"] = {"reason": "TOO_SHORT", "offset": None}
        return m
    if len(x) != table["frames"]:
        raise ValueError("Reference length differs from the schedule")
    positions = []
    for role in ("head", "tail"):
        part = next(s for s in table["segments"] if s["role"] == role)
        a, b = part["start"], part["end"]
        hit = locate(y, x[a:b], a, profile["sync"])
        m[role] = hit
        positions.append(hit["offset"])
        m[role + "_offset_ms"] = hit["offset"] / 48 if hit["offset"] is not None else None
    h, t = positions
    m["span_delta_ms"] = (t - h) / 48 if None not in positions else None
    m.update(
        level_db=None,
        tone_dbfs=None,
        noise_dbfs=None,
        tone_to_background_db=None,
        snr_db=None,
        frequency_hz=None,
        thd_pct=None,
        bands_db=None,
        raw_bands_db=None,
    )
    if len(y) == len(x):
        m["snr_db"] = ratio(rms(x), rms(y.astype(float) - x))
        m["snr_state"] = "ZERO_ERROR" if m["edit"] == "identical" else "MEASURED"
    if h is None:
        m["missing"] = "HEAD_" + m["head"]["reason"]
        return m
    windows = table["windows"]
    a, b = windows["dropout"]
    if 0 <= a + h < b + h <= len(y):
        end = b
        if t is not None and t < h:
            end = max(a, b + t - h)
        m["events"] = events(x[a:end], y[a + h : end + h], a + h, profile)
    a, b = windows["background"]
    if 0 <= a + h < b + h <= len(y):
        m["noise_dbfs"] = power_db(y[a + h : b + h])
        m["noise_state"] = "ZERO_NOISE" if m["noise_dbfs"] is None else "MEASURED"
    a, b = windows["tone"]
    shifted = t is None or abs(t - h) > profile["sync"].get("window_slack_frames", 0)
    boundary = m["possible_edit_starts"]
    if 0 <= a + h < b + h <= len(y) and (not shifted or (boundary and boundary[0] >= b)):
        tone = y[a + h : b + h]
        m.update(spectrum(tone, profile))
        m["tone_dbfs"] = power_db(tone)
        m["level_db"] = ratio(rms(tone), rms(x[a:b]))
        if m["tone_dbfs"] is not None and m["noise_dbfs"] is not None:
            m["tone_to_background_db"] = m["tone_dbfs"] - m["noise_dbfs"]
    if t is not None and (not shifted or (boundary and boundary[1] <= 4.1 * FS)):
        bands = {}
        inset = windows["band_inset"]
        for s in table["segments"]:
            if s["role"] == "band":
                a, b = s["start"] + inset, s["end"] - inset
                if 0 <= a + t < b + t <= len(y):
                    bands[str(s["hz"])] = ratio(rms(y[a + t : b + t]), rms(x[a:b]))
        if len(bands) == 4 and None not in bands.values():
            m["raw_bands_db"] = bands
            m["bands_db"] = {k: v - bands["1000"] for k, v in bands.items()}
    if shifted:
        m["missing"] = "UNRESOLVED_TIME_MAP"
    return m
