# Audio Quality Testbench

A short read can leave a pause in a meeting and delay everything that follows.<br>
This independent lab checks a C# PCM renderer through a separate Python process.<br>
**Start on Windows** — run `.\scripts\setup.ps1` once, then `.\scripts\demo.ps1`.<br>
[Open the measured regression report](examples/regressed/report.html) or read [AQ-001](docs/incidents/AQ-001.md).<br>
The controlled fault inserted 4,320 frames. The repair preserved all 384,000 input samples.<br>
[Local validation](docs/validation.md) covers Windows 11 and an isolated Ubuntu 24.04.5 VM. See [Windows and Ubuntu CI runs](https://github.com/s263804-afk/audio-quality-testbench/actions/workflows/offline.yml). Physical audio remains untested.

![Measured 1 ms RMS near the gap and the final marker in three runs](examples/comparison.png)

## Run offline

Use Git, 64-bit Python 3.12 and the .NET 10 SDK (10.0.404 or a later patch in the 10.0.4xx band). Start at the repository root. Setup restores locked Python and NuGet packages and builds Release. It needs package access or populated mirrors. The tests and demo work offline without an audio device. Each demonstration produces new evidence.

```powershell
.\scripts\setup.ps1
.\scripts\demo.ps1
.\scripts\verify.ps1
```

The last command checks formatting, dependencies, xUnit, pytest, both sides of the short-read contract, a 100-file synthetic holdout and a fresh demo. Expect one **separate red child** with `PCM frame delta +4320`. A build error or missing file fails verification. Look for `Validated evidence` and exit code 0 at the end. See the [Windows operator card in Chinese](docs/windows-acceptance-zh.md) and [90-second interview walkthrough](docs/demo-en-zh.md).

### Inspect the most recent complete demo

Paste this into PowerShell after a successful demo. It checks the original bundle, recounts the samples using a separate WAV reader, imports the fixed output as a standalone file and makes a small shareable archive. Run a fresh demo before repeating the export. An existing ZIP is protected against overwrites.

```powershell
$aqt = ".\.venv\Scripts\aqt.exe"
$index = Get-ChildItem .\runs\*\demo.json | Sort-Object LastWriteTimeUtc | Select-Object -Last 1
$demo = Get-Content -LiteralPath $index.FullName -Raw -Encoding UTF8 | ConvertFrom-Json
& $aqt report --run $demo.regressed
& .\.venv\Scripts\python.exe .\scripts\recount.py ".\runs\$($demo.regressed)"
& $aqt compare --reference ".\runs\$($demo.fixed)\reference.wav" --candidate ".\runs\$($demo.fixed)\candidate.wav" --profile speech_path_v1
& $aqt export --run $demo.regressed --public-safe
Start-Process ".\runs\$($demo.regressed)\report.html"
```

Compare [reference](examples/reference/report.html), [fault](examples/regressed/report.html), [repair](examples/fixed/report.html), [intentional mute](examples/muted/report.html) and [invalid simulated capture](examples/invalid/report.html). Open HTML locally with its figures directory. Git hosts can show source instead of rendering HTML. [Rebuild the excerpts](examples/README.md) from your own run.

### Manual bootstrap

For a per-user installation, point `AQT_PYTHON` to the Python 3.12 executable and `DOTNET_ROOT` to the directory containing the .NET 10 host and SDK. If PowerShell script execution is restricted, use these commands without changing machine policy. Substitute your Python 3.12 executable for `py -3.12` if you have no launcher.

```powershell
py -3.12 -m venv .venv
& .\.venv\Scripts\python.exe scripts/tasks.py setup
& .\.venv\Scripts\python.exe scripts/tasks.py demo
& .\.venv\Scripts\python.exe scripts/tasks.py verify
```

On Ubuntu with Python 3.12, its venv module, Git and the same SDK available in PATH, use the shell entry points.

```bash
bash scripts/setup.sh
bash scripts/demo.sh
bash scripts/verify.sh
```

## What the test observes

```mermaid
flowchart LR
  S[Python stimulus] -->|reference WAV| R[C# CLI under test]
  P[Read plan and transforms] --> R
  R --> C[Candidate WAV]
  R --> T[Read trace]
  I[Imported pair] --> M[Python measurement]
  S --> M
  C --> M
  C --> A[Optional confirmed Windows duplex]
  A --> M
  M --> D[Versioned decision policy]
  D --> B[JSON, events, HTML and figures]
  T --> B
```

The file contract is 48 kHz mono little-endian PCM16. Python generates a known stimulus or reads supplied WAVs. It measures arrays independently of the read trace, filename and build selector. The trace explains causation after measurement. The C# process only receives paths, the implementation selection and a read/transform plan. The reference and fixed selections use the same accumulating reader. The faulty path is a [controlled test fixture](tests/fixtures/ControlledRegression.cs) in the same binary. A run identifies the implementation, binary hash, plan hash and measurement contract.

| Question | Evidence |
|---|---|
| Did any samples change? | Exact PCM, first unequal frame, common prefix and suffix, duration delta |
| Did the remainder move? | Independent head and tail chirps, their signed offsets and span |
| What changed in the signal? | RMS dropouts, gain, frequency, four relative band levels, residual SNR, background, rail counts, THD and spectrogram |
| Can a release decision be made? | Per-item reasons, missing evidence and scope, stored in the [result schema](schemas/results-v1.json) and rendered to local HTML |

See the [measurement contract](docs/measurement-contract.md), [design decisions](docs/decisions.md) and [AQ-01 to AQ-17 test matrix](docs/test-matrix.md). The thresholds are project criteria. They do not establish perceptual quality or compliance with an audio standard.

## Check another version

Run each check separately. The last line should return **1**. The first command only generates an input. It never approves a baseline.

```powershell
$aqt = ".\.venv\Scripts\aqt.exe"
& $aqt doctor
& $aqt generate --profile speech_path_v1 --out (Join-Path runs ([guid]::NewGuid().ToString()))
& $aqt check --build fixed --scenario short-read --profile digital-release
& $aqt check --build fixed --scenario random --seed 17
& $aqt check --build fixed --mute 96480 100800
& $aqt check --build regressed --scenario short-read --profile digital-release
```

For an external build, copy the candidate with its runtime files into an independent folder. This runnable example uses a copy of the local build. Replace that copy with a trusted, protocol-compatible CLI to test a different implementation.

```powershell
$external = Join-Path ".cache" ("external candidate " + [guid]::NewGuid().ToString())
Copy-Item -LiteralPath ".\dotnet\AudioRenderer\bin\Release\net10.0" -Destination $external -Recurse
& $aqt check --build fixed --scenario short-read --renderer (Join-Path $external "AudioRenderer.dll")
```

The [adapter](src/aqt/process.py) invokes `--identity` for a JSON response with `protocol` equal to 1. It passes `--input`, `--output`, `--plan`, `--trace` and `--implementation` as separate arguments. The trace is JSON Lines. File-only users can use the import command above. For arbitrary pairs use `--profile explore`. Unlabelled signals can support descriptive measurements only. The scheduled profile requires the exact generated reference.

### Approve a digital baseline deliberately

Review a passing digital `check` report and its manifest first. Only the operator should run this block. Store a new name for each approval and keep the original evidence. Changed inputs, transforms, analysis code or limits require review. The demo has no approval step.

```powershell
$reviewed = Read-Host "Reviewed run ID"
$name = Read-Host "New baseline name"
& $aqt baseline approve --run $reviewed --name $name
if ($LASTEXITCODE -eq 0) {
    & $aqt baseline show --name $name
    & $aqt check --build fixed --scenario short-read --baseline $name
}
```

## Interpret and retain evidence

| Exit | Meaning |
|---|---|
| 0 | Requested scope passed or utility completed |
| 1 | BLOCK, a contract violation was established |
| 2 | INCONCLUSIVE or insufficient evidence for a release decision |
| 3 | Input, setup or execution error. Read any preserved failures too |
| 130 | Interrupted |

A normal run creates `runs/<UTC>_<id>/` with frozen limits, a manifest, results, events, traces, relative figures and reproduction instructions. `report` verifies full bundles. Keep local originals intact. `export --public-safe` creates a restricted summary using selected numeric fields and a decision. Inspect its contents before sharing. Full logs, imported audio, raw device identifiers and recordings stay local. The [CI workflow](.github/workflows/offline.yml) uses offline tests and retains filtered test evidence on success or failure.

### Optional Windows measurement

Only initiate `live` at a supervised workstation. Follow the [operator card](docs/windows-acceptance-zh.md) for explicit device selection, low volume, preflight, the interactive `PLAY` confirmation, three alternating pairs and control review. Press **Ctrl+C** to stop. No recording is written by default. Saving requires `--save-recording` and uses ignored `private/` storage. `devices` enumerates without starting a stream. Software-only success leaves hardware **NOT_RUN**. An invalid simulated capture cannot qualify a device.
