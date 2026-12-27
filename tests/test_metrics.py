import numpy as np
import pytest

from aqt.audio import load, standard
from aqt.measure import analyze, decide, difference, events, power_db, rails, spectrum
from aqt.process import ROOT

X, T = standard()
P = load(ROOT / "profiles/digital-release.json")


def measure(y):
    return analyze(X, y, T, P)


def test_insert_versus_erase_and_leading_padding():
    at = 96480
    inserted = np.insert(X, at, np.zeros(4320, dtype=np.int16))
    muted = X.copy()
    muted[at : at + 4320] = 0
    for y, span in ((inserted, 90), (muted, 0)):
        m = measure(y)
        assert m["span_delta_ms"] == span
        assert [(e["start_frame"], e["end_frame"]) for e in m["events"]] == [(96480, 100800)]
    assert measure(inserted)["edit"] == "insertion"
    assert measure(muted)["edit"] == "replacement"
    padded = measure(np.pad(X, (2400, 0)))
    assert (padded["head_offset_ms"], padded["tail_offset_ms"], padded["span_delta_ms"]) == (
        50,
        50,
        0,
    )
    assert padded["delta_frames"] == 2400


@pytest.mark.parametrize("ms,expected", [(19, 0), (20, 1), (21, 1)])
def test_millisecond_boundary(ms, expected):
    x = np.full(4800, 1000, dtype=np.int16)
    y = x.copy()
    y[480 : 480 + 48 * ms] = 0
    assert len(events(x, y, 0, P)) == expected


def test_independent_events_and_intentional_silence():
    assert not measure(X)["events"]
    y = X.copy()
    y[60000:62016] = 0
    y[72000:74400] = 0
    assert len(measure(y)["events"]) == 2


def test_level_frequency_and_bands():
    assert abs(measure(np.rint(X * 10 ** (-6 / 20)).astype("int16"))["level_db"] + 6) < 0.1
    assert abs(measure(X)["frequency_hz"] - 1000) < 1
    y = X.copy()
    y[48000:86400] = np.rint(2000 * np.sin(2 * np.pi * 1020 * np.arange(38400) / 48000))
    assert abs(measure(y)["frequency_hz"] - 1020) < 1
    y = X.copy()
    y[254400:273600] //= 2
    assert measure(y)["bands_db"]["4000"] == pytest.approx(-6.02, abs=0.1)
    assert max(map(abs, measure(X)["bands_db"].values())) < 0.2


@pytest.mark.parametrize("db", [20, 35])
def test_known_noise(db):
    noise = np.random.default_rng(42).standard_normal(len(X))
    y = np.rint(X + noise * np.sqrt(np.mean(X.astype(float) ** 2)) * 10 ** (-db / 20)).astype(
        "int16"
    )
    assert measure(y)["snr_db"] == pytest.approx(db, abs=1)


def test_distortion_rails_and_silence():
    t = np.arange(48000) / 48000
    tone = np.sin(2 * np.pi * 1000 * t)
    assert spectrum(tone + 0.01 * np.sin(2 * np.pi * 2000 * t), P)["thd_pct"] == pytest.approx(
        1, abs=0.1
    )
    assert spectrum(tone.clip(-0.5, 0.5), P)["thd_pct"] > 5
    assert rails((tone.clip(-0.5, 0.5) * 32768).astype("int16"))["positive_fraction"] == 0
    r = rails(np.array([32767, 32767, 0, -32768, -32768, -32768]))
    assert r["positive_longest"] == 2 and r["negative_longest"] == 3
    assert power_db(np.zeros(4)) is None
    assert spectrum(np.zeros(100), P)["frequency_hz"] is None
    assert measure(np.zeros_like(X))["head_offset_ms"] is None
    assert measure(X[:340000])["tail_offset_ms"] is None


def test_ambiguous_marker_and_unlabelled_audio():
    y = X.copy()
    y[:9600] = X[19200:28800]
    assert measure(y)["head_offset_ms"] is None
    m = analyze(X, X, None, P)
    assert m["events"] is None and m["mode"] == "exploratory"
    assert difference(np.array([4, 5, 6]), np.array([4, 6]))["edit"] == "deletion"


def test_no_false_pass():
    assert decide([]) == ("INCONCLUSIVE", 2)
    assert decide(["INFO", "NOT_RUN"]) == ("INCONCLUSIVE", 2)
    assert decide(["FAIL", "INVALID", "ERROR"]) == ("BLOCK", 3)
    assert decide(["PASS", "INVALID"]) == ("INCONCLUSIVE", 2)
