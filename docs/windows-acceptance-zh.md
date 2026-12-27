# Windows 验收与现场操作卡

## 离线复核

在仓库根目录打开 PowerShell。首次运行依赖恢复需要网络。脚本只在项目内创建 Python 环境和包缓存。已有环境可直接运行第三条命令。

```powershell
.\scripts\setup.ps1
.\scripts\verify.ps1
.\scripts\demo.ps1
$aqt = ".\.venv\Scripts\aqt.exe"
$index = Get-ChildItem .\runs\*\demo.json | Sort-Object LastWriteTimeUtc | Select-Object -Last 1
$demo = Get-Content -LiteralPath $index.FullName -Raw -Encoding UTF8 | ConvertFrom-Json
& $aqt report --run $demo.regressed
Start-Process ".\runs\$($demo.regressed)\report.html"
& .\.venv\Scripts\python.exe .\scripts\recount.py ".\runs\$($demo.regressed)"
& $aqt compare --reference ".\runs\$($demo.fixed)\reference.wav" --candidate ".\runs\$($demo.fixed)\candidate.wav" --profile speech_path_v1
```

验收时，基线和修复版应显示 PASS，受控缺陷应显示 BLOCK。核对静音从第 96,480 帧开始、持续 90 ms，首个数值不同在 96,481 帧，尾标记后移 90 ms。对照组原地静音同样长，尾标记偏移为零。模拟无声采集应为 INVALID，综合结论 INCONCLUSIVE。完整验证器会单独运行一次预期失败，只有匹配指定的 PCM 差异才接受。查看最后的 `Validated evidence` 和进程退出码。执行策略限制脚本时见 [README 的逐条入口](../README.md#manual-bootstrap)。

## 仅在你决定开始现场测量后操作

1. 用电脑内置扬声器，先调低音量，摘下耳机，保证周围安静、无人谈话。数字峰值无法保证实际声压。运行下列前三行，从输出中选同一 host API 的输入、输出编号。设备变化后重新枚举。
2. 记下音量、摆放和音效状态。最后一行只做一对预览。终端列出设备、声音、次数与保存方式后，输入大写 `PLAY` 才会启动。直接回车放弃。随时按 **Ctrl+C** 停止。
3. 程序先用低电平渲染文件做预检。每段约 9 秒，前后各含 0.5 秒余量。遇到设备不支持、标记不清、信号太弱、饱和或流异常时查报告的 acoustic / preflight 和 reason。先复核输入输出、权限、音效和背景声，再在相同条件下重测。证据不足时无法归因到具体硬件。

```powershell
$aqt = ".\.venv\Scripts\aqt.exe"
& $aqt doctor
& $aqt devices
$mic = [int](Read-Host "Input ID")
$speaker = [int](Read-Host "Built-in speaker ID")
$conditions = Read-Host "Setup label for this volume, position and effects"
& $aqt live --input $mic --output $speaker --pair reference,fixed --repeats 1 --conditions $conditions
```

正式试验以相同参数把 `--repeats 1` 换为 `--repeats 3`，顺序为 AB、BA、AB。记录控制和候选的每次读数、中位数、极差和有效组数。初次现场结果为 EXPLORATORY。审阅同一环境下的稳定控制数据后，手动冻结配置，再用新采集复核。每次启动都需要你确认。

```powershell
$reviewed = Read-Host "Reviewed three-pair live run ID"
$name = Read-Host "New device profile name"
& $aqt baseline freeze-device --run $reviewed --name $name
if ($LASTEXITCODE -eq 0) {
  & $aqt live --input $mic --output $speaker --pair reference,fixed --repeats 3 --combined --device-profile $name --conditions $conditions
}
```

设备或条件变化时换用新的条件标签，重建控制记录。原始录音默认只在内存中处理。只有加 `--save-recording` 才会写入本地 `private/`。运行 `git ls-files -- private runs baselines` 应无输出。用 `git check-ignore private/sample.wav runs/sample.wav` 验证忽略规则。项目没有上传录音的接口。共享前只审阅 `export --public-safe` 生成的 ZIP，完整本地报告可能含设备信息。
