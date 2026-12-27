"""Frozen file/interval evaluation separate from the boundary fixtures."""

import numpy as np

from aqt.audio import fingerprint, load, save_json, standard
from aqt.measure import analyze
from aqt.process import ROOT


def evaluate():
    x, table = standard()
    profile = load(ROOT / "profiles/digital-release.json")
    false_positives = misses = 0
    errors = []
    levels = []
    truth_count = 0
    cases = []
    for seed in range(8300, 8400):
        rng = np.random.default_rng(seed)
        y = x.copy()
        gain = float(rng.uniform(-4, 1))
        y = np.rint(y * 10 ** (gain / 20) + rng.normal(0, 0.6, len(x))).astype("<i2")
        truth = []
        for i in range(seed % 3):
            start = int(rng.integers(1900 + 800 * i, 2500 + 800 * i)) * 48
            end = start + int(rng.integers(20, 120)) * 48
            y[start:end] = 0
            truth.append((start, end))
        m = analyze(x, y, table, profile)
        assert m["events"] is not None
        levels.append(m["level_db"] - gain)
        truth_count += len(truth)
        pending = truth.copy()
        for e in m["events"]:
            for a, b in pending:
                error = max(abs(e["start_frame"] - a), abs(e["end_frame"] - b))
                if error <= 48:
                    pending.remove((a, b))
                    errors.append(error)
                    break
            else:
                false_positives += 1
        misses += len(pending)
        cases.append(
            {"seed": seed, "truth": truth, "observed": m["events"], "gain_error_db": levels[-1]}
        )
    return {
        "profile": fingerprint(profile),
        "files": len(cases),
        "valid": len(levels),
        "truth_events": truth_count,
        "matched": len(errors),
        "false_events": false_positives,
        "missed_events": misses,
        "max_endpoint_error_frames": max(errors, default=None),
        "gain_error_db_p05_p50_p95": np.percentile(levels, [5, 50, 95]).tolist(),
        "cases": cases,
    }


if __name__ == "__main__":
    from aqt.engine import new_folder

    path = new_folder() / "holdout.json"
    result = evaluate()
    save_json(path, result)
    print(path, {k: v for k, v in result.items() if k != "cases"})
    assert result["valid"] == 100 and result["false_events"] == result["missed_events"] == 0
    assert (
        result["max_endpoint_error_frames"] <= 48
        and max(abs(c["gain_error_db"]) for c in result["cases"]) < 0.1
    )
