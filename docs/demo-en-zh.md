# 90-second offline interview demo

Open the [three-way comparison](../examples/comparison.png) and the [regression report](../examples/regressed/report.html). Keep the demo terminal visible. Run `scripts/demo.ps1` before presenting so the evidence comes from this checkout.

### 0–15 s · Same input

“I built a release check for a streaming PCM renderer. Here are the reference and candidate manifests. They have the same input hash and read plan. Python generates the signal and checks the output of a separate C# process.”

我为流式 PCM 渲染器做了发布检查。两份清单的输入哈希和读取方案一致。Python 生成信号并独立检查 C# 进程的输出。

### 15–35 s · First event

“This controlled regression blocks the build. The output contains 4,320 extra frames. Energy drops at frame 96,480, or 2.010 seconds, and returns 90 milliseconds later. The first unequal sample is one frame later because the sine wave crosses zero.”

受控缺陷多播了 4,320 帧。从 2.010 秒开始静音 90 毫秒。正弦波经过零点，所以数值首次不同晚了一帧。

### 35–55 s · Why insertion matters

“The reader requested 9,600 bytes and received 960. The faulty path filled the remainder with zeros. Compare the in-place mute below it. Both gaps sound similar, but only the insertion moves the final marker by 90 milliseconds.”

读取请求为 9,600 字节，实际收到 960 字节。缺陷路径把剩余位置补零。原地静音也有缺口，只有插入静音让尾标记后移。

### 55–75 s · Same contract after repair

“The repair accumulates partial reads and writes only valid samples at the end. I rerun the same assertion against both paths. The repaired output matches all 384,000 samples. I also checked one-byte reads, odd boundaries and twenty seeded fragmentation patterns.”

修复版累积短读并按实际长度提交尾块。同一断言在修复版逐样本通过，还验证了单字节、奇数边界和 20 个固定种子。

### 75–90 s · Decision boundary

“Finally, this simulated capture has no trustworthy markers. The tool reports inconclusive and keeps the digital result visible. Physical speakers and microphones still require an operator-confirmed trial.”

最后的无声采集来自模拟设备。标记不可信时，综合结果无法判定，数字通路结论仍可查看。真实声学测试需要操作员确认。
