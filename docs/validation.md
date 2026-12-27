# Offline validation record

**Decision · PASS for the reference and fixed digital PCM contracts.** The deliberately faulty implementation is blocked. Physical audio is NOT_RUN. The counts below describe local runs. Hosted results are recorded separately in [GitHub Actions](https://github.com/s263804-afk/audio-quality-testbench/actions/workflows/offline.yml).

## Test environments

The date below comes from the run manifests and test logs. The isolated guest clock differed from the Windows host. Timing conclusions use frame positions within each run.

| 2026-12-27 · local execution | Python | pytest passed / failed / skipped | xUnit passed / failed / skipped | Verifier exit |
|---|---|---:|---:|---:|
| Windows 11 build 26300 x64 | 3.12.7 | 62 / 0 / 0 | 6 / 0 / 0 | 0 |
| Clean Windows clone, path containing spaces | 3.12.7 | 62 / 0 / 0 | 6 / 0 / 0 | 0 |
| Ubuntu 24.04.5 LTS, x86-64 VMware guest, kernel 6.8.0-155 | 3.12.3 | 62 / 0 / 0 | 6 / 0 / 0 | 0 |

Each row repeats the same tests. The deliberate red and green children below are separate. All runs used .NET SDK 10.0.404 with locked restores, a Release build, NumPy 2.5.5, SciPy 1.18.1, Matplotlib 3.11.2, pytest 9.2.0 and sounddevice 0.5.6 installed. Offline measurement does not load the audio driver.

- **Windows.** Ran `.\scripts\setup.ps1` and `.\scripts\verify.ps1`, including Ruff, pip checks, .NET format, xUnit, pytest, both contract probes, the synthetic holdout, schema and demo verification. Local originals are under `artifacts/07c571ce607a/` and `artifacts/verification-current.log`. Run `.\scripts\demo.ps1` for the demo alone.
- **Clean replay.** Restored from a local Git clone with no shared virtual environment, build output or project cache. Repeated setup, verification, report verification, an independent byte recount, WAV import and public export. The clean demo `20261227T002356826004Z_d8865c13` had six byte-identical result files relative to the final Windows replay. The excerpt builder regenerated 40 checksummed files. See `artifacts/clean-final/` for the setup, verifier, JUnit, TRX and comparison records.
- **Ubuntu.** Booted a temporary [Ubuntu Noble cloud image](https://cloud-images.ubuntu.com/noble/current/) with networking and sound disabled. Staged the source archive, matching Python wheels, pip, SDK and NuGet packages on read-only installation media. Used Python 3.12 with a prebootstrapped venv, local-only package feeds, `bash scripts/setup.sh`, `bash scripts/verify.sh` and `.venv/bin/python scripts/ci_evidence.py`. The first provisioning attempt used .NET invariant globalization and failed at build with NETSDK1188 on localized TestHost resources. Restoring ICU-backed globalization allowed the locked build and tests to complete. The final archived source was `f9d98bd`. Filtered XML, TRX, the demo index and the verification log excerpt are in `artifacts/ubuntu-final/`. Demo ID `20261227T012236968660Z_cf31d9b8`.
- **Revision history.** The original run at `ec182e7` passed 61 Python and 6 xUnit tests on both operating systems. A subsequent privacy review found identifying information in TRX run names and deployment directories. A new test failed on that metadata, then passed with the filter at `f9d98bd`. The delivery clone at `877af54` adds the documentation, example builder and excerpts. The renderer and measurement sources are unchanged across these revisions.

[Machine-readable counts](evidence/test-summary.json) were extracted from JUnit and TRX. The full raw Windows files are local only. CI-filtered copies retain counts and test outcomes. The [Windows and Ubuntu workflow](../.github/workflows/offline.yml) first ran on [the initial public revision](https://github.com/s263804-afk/audio-quality-testbench/actions/runs/52112051197). WSL was not used.

### Hosted verification

The first two hosted Ubuntu runs exposed a race in the process-cleanup test. The OS reaped a terminated child between the PID check and status lookup. The test now treats a missing process as stopped, waits at most two seconds for termination and reports the last state if the child survives. An additional regression test covers both disappearance during lookup and a still-running child. The local table above retains its original counts. See [the workflow history](https://github.com/s263804-afk/audio-quality-testbench/actions/workflows/offline.yml) for the updated suite and artifacts.

## Reproduced decisions

The measured [sample set](../examples/README.md) comes from `runs/20261227T000737751178Z_022f0e67/demo.json`. Its manifest records a dirty tree while the documentation and packaging files were in progress. The clean `ec182e7` clone recorded the same renderer/measurement source digest `d86e70d83d12dbaf1210fec78000ae2e637b247547213bf26670ee686c562f10` and six identical result-file hashes. The local comparison is `artifacts/clean-windows/comparison.json`. No approval was created by the demonstration.

| Case | Outcome and exit | Observation |
|---|---|---|
| [Reference](../examples/reference/report.html) | PASS 0 | All 384,000 samples preserved, zero gaps and offsets |
| [Controlled regression](../examples/regressed/report.html) | BLOCK 1 | +4,320 frames, gap [2.010, 2.100) s, tail +90 ms |
| [Fixed](../examples/fixed/report.html) | PASS 0 | Exact samples, no insertion, no marker shift |
| [Simulated zero input](../examples/invalid/report.html) | INCONCLUSIVE 2 | Digital PASS, acoustic INVALID, UNTRUSTED_MARKERS |
| Re-imported reference/fixed WAV pair | PASS 0 | Verified by path under the public schedule |
| [Declared mute](../examples/muted/report.html) | PASS 0 | One intended 90 ms event, no length or span change |

The final Windows replay is indexed by `runs/20261227T002011693593Z_475b656b/demo.json`. The same [contract test](../tests/test_contract.py) ran with `AQT_CONTRACT_BUILD=regressed` and `fixed`. Its first invocation produced one failure at the length assertion, `PCM frame delta +4320`. The second passed both exact length and array equality. Open `regressed.xml` and `fixed.xml` beside `pytest.xml` and `renderer.trx` in the Windows evidence directory. The [incident report](incidents/AQ-001.md) relates this to the read log and independent payload recount. Only the expected audio signature is accepted as the red control.

## Additional checks

- **Independent process and files.** Ran `aqt check --renderer ".cache/external candidate 01/AudioRenderer.dll" --build fixed --scenario short-read` against a separate directory containing the local renderer and runtime files. Run `20261227T000648473228Z_5afd0b70` passed. Generated a separate input and compared it to an existing fixed output in `20261227T000701554443Z_15c67dfd`. Both checks used the actual local build. No vendor binary was evaluated.
- **Stream and signal tests.** Four non-seekable read caps, an incomplete terminal sample, rounding, saturation and mute bounds passed. All 20 seeded fragmentation plans preserved aperiodic PCM on the fixed path. The faulty selector produced independently recoverable edit points. No failing seed was found. Other cases included the 19/20/21 ms boundary, two gaps, leading silence, gain, off-frequency tone, noise, clipping, harmonics and ambiguous markers. See the [matrix](test-matrix.md).
- **Holdout.** [100 synthetic cases](evidence/holdout.json) used seeds 8300–8399. All 100 were analyzable. One-to-one matching paired all 101 true intervals with 101 detections, zero extras, zero misses and maximum endpoint error 0 frames under a 48-frame tolerance. Gain error p05, p50 and p95 were −0.00003841, +0.00000232 and +0.00003524 dB. Starts and lengths lie on the detector's 1 ms grid. The cases are generated arrays with controlled noise and level changes. They provide no estimate of real speech or room performance.
- **Acquisition simulation.** A memory-backed cable supplied a known delay, alternating AB/BA/AB pairs, silent input, overflow, timeout and cancellation. The tests verify stream closure and rejection of missing or invalid evidence. A simulated stream cannot qualify a hardware baseline.
- **Evidence and failure handling.** Negative tests exercised unreadable and malformed files, missing output, timeout, cancellation, retry, concurrent paths, changed limits or approvals, substituted figures, missing results, HTML escaping and privacy filtering. The public ZIP for the fault contained only `results.json`, `report.html` and `reproduce.txt`. An offline browser rendering was inspected. The 40 excerpt checksums cover local images and supporting data. Keep complete original bundles for verification.
- **Pending.** No speaker playback, microphone acquisition, real device calibration, physical latency, hearing device, Bluetooth, firmware, network-call quality or end-to-end meeting client was tested. Only a supervised operator can start the [Windows acoustic procedure](windows-acceptance-zh.md). Software limits are engineering criteria. No standard certification is implied.

## Independent review

Follow [the copy-ready commands](../README.md#inspect-the-most-recent-complete-demo) to generate fresh evidence and check the raw edit. Keep the new directory separate. Compare input and plan hashes first, then the PCM counts, event interval, marker shifts, decisions and process codes. Review the [measurement contract](measurement-contract.md) before applying the limits to any other signal.
