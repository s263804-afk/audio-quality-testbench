# Measured excerpts

These files were copied from the Windows demonstration indexed by `20261227T000737751178Z_022f0e67`. The [reference](reference/report.html), [regressed](regressed/report.html), [fixed](fixed/report.html) and [mute](muted/report.html) outputs use synthetic PCM. The [invalid](invalid/report.html) case uses a silent simulated input. The comparison graphic is calculated from the measured output WAVs.

Open each local `report.html` beside its figures. Manifests describe the complete original evidence, including files left out of these excerpts. The excerpt [checksums](checksums.json) cover only generated review files. No audio, original system logs or approvals are distributed. Use `aqt report` against complete runs under `runs/`.

After [setup](../README.md#run-offline), rebuild in a fresh directory.

```powershell
.\scripts\demo.ps1
$index = Get-ChildItem .\runs\*\demo.json | Sort-Object LastWriteTimeUtc | Select-Object -Last 1
$out = Join-Path "artifacts" ([guid]::NewGuid().ToString())
& .\.venv\Scripts\python.exe scripts/examples.py $index.FullName $out
Write-Output $out
```

Compare numeric measurements, event intervals and decisions across runs. IDs, tool versions, timestamps, paths, binary hashes and figure metadata may vary.
