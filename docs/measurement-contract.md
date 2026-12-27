# Measurement contract · speech_path_v1

The versioned [release profile](../profiles/digital-release.json) defines local engineering limits. These limits characterize this bench. There is no perceptual validation or calibrated sound-pressure measurement.

## Source and clock domains

Use little-endian RIFF/WAVE PCM format 1, one channel, 48,000 frames/s, 16 bits, block alignment 2 and byte rate 96,000. Reject empty, partial, duplicated, unsupported and truncated payloads and files larger than 32 MiB. Both readers walk chunks, including the pad byte after odd chunks. Only the data bytes enter the stream limiter. Sample equality ignores other chunks.

The source is 384,000 frames. A sine-squared envelope covers 240 frames at each audible edge. The generator multiplies the floating waveform by floor(32768 × 10^(−24/20)) and rounds to nearest, ties to even. Compare the quantized reference. The renderer applies a linear multiplier from 0 to 16, rounds ties to even, saturates to [−32768, 32767] and mutes the selected half-open range. The independent Python oracle transforms the reference in float64. Mark a declared mute only after measuring the signal. Exact PCM remains mandatory even with transforms. A zero gain or intentional mute makes the general tone gates inapplicable.

| Interval in seconds | Content | Use |
|---|---|---|
| 0–0.4 | silence | background, excluding edges |
| 0.4–0.6 | linear 600–4200 Hz chirp | head timing |
| 0.6–0.8 | guard | isolate marker |
| 0.8–3.8 | 1 kHz | dropout and tone diagnostics |
| 3.8–4.1 | intentional silence | false-alarm control |
| 4.1–5.7 | 500, 1000, 2000, 4000 Hz in 0.4 s steps | relative response |
| 5.7–7.1 | logarithmic 300–6000 Hz chirp | spectrogram |
| 7.1–7.3 | guard | isolate marker |
| 7.3–7.5 | linear 4200–600 Hz chirp | tail timing |
| 7.5–8 | silence | end guard and noise observation |

Use zero-based frame numbers and [start, end) intervals. Convert to milliseconds by dividing frames by 48. A positive offset places the candidate later. UTC identifies runs, a monotonic timer bounds execution, and sample positions define audio time. Digital file offsets describe alignment. A device observation includes uncalibrated buffering, processing, transducers and air travel. A span change alone has no unique physical explanation.

## Independent analysis

The measurement interface takes two sample arrays, a public schedule and a measurement profile. The adapter holds build labels, logs and read plans. These labels play no role in locating an event. A file in exploratory mode has no test schedule and no release gate. Its local anchor uses up to 9,600 frames near the highest absolute reference sample. Low energy, fewer than 480 anchor frames or repeated peaks can leave the alignment unavailable. The raw overlap RMS difference uses the original time coordinates.

| Quantity | Definition and units | Interpretation |
|---|---|---|
| PCM integrity | Count candidate minus reference frames, common prefix and suffix, first unequal frame. When their sum spans the shorter array, the possible start range is [shorter length − suffix, prefix] inclusive. | For equal lengths every expected sample must match. A non-unique edit interval requires additional evidence. |
| Synchronization | For each 9,600-frame marker, search ±24,000 frames around its nominal start. Maximize the absolute dot product of centered signals divided by the product of their L2 norms. Record the second peak outside ±96 frames. | Require score ≥0.45 and margin ≥0.12. Missing anchors have null offsets. Span equals tail offset minus head offset in ms. No time warping. |
| Silence | In [43,200, 177,600), compare RMS in consecutive 48-frame windows after head alignment. A run of ≥20 windows with at least 30 dB loss is an event. | Zero events required on a transparent path. Zero power gives ZERO_ENERGY. Deliberate source silence and fades fall outside this window. A shorter span trims the right edge. |
| Level | 20 log10(RMS candidate / RMS reference) in [48,000, 86,400) after head alignment. Float64 square and mean. | Within ±0.5 dB of requested gain. With an unresolved edit, use only a demonstrably unaffected window. A zero denominator has no finite ratio. |
| Frequency | Subtract mean, apply Hann, take a real FFT. A three-bin parabola in log magnitude refines the largest peak. | 38,400 frames give 1.25 Hz spacing. Require 1,000 ±1 Hz. At least 4,800 frames and 10% peak power share. Interpolation refines the estimate at the original resolution. |
| Background | 20 log10(RMS / 32768) dBFS over [2,400, 16,800). tone_to_background_db subtracts background dBFS from steady tone dBFS. | Digital silence gives ZERO_NOISE. Equal-length reference SNR is 20 log10(RMS reference / RMS residual) in dB. ZERO_ERROR has a null value. |
| Clipping and THD | Count +32767 and −32768 separately, including longest consecutive runs. For harmonics 2–5, sum FFT power in ±2 bins around each peak predicted from the fundamental. THD (%) = 100 × sqrt(sum harmonic power / fundamental power), using the same integration width. | Diagnostic only. Below-rail clipping can raise THD without touching a rail. A missing fundamental or harmonics beyond Nyquist invalidate THD. |
| Relative response | Use the middle 0.2 s of each 0.4 s tone. Compute output/input RMS change in dB and subtract the change at 1 kHz. | Each normalized point must be within ±0.2 dB. When an insertion is localized before the four tones, use the tail anchor. With an uncertain time map, affected windows are unavailable. |
| Spectrogram | Candidate PCM / 32768, 512-frame sections with 384-frame overlap, power spectral density in dBFS/Hz. | Diagnostic view only. Blank or absent evidence is never synthesized for missing windows. |

## Hardware and decision policy

The live adapter adds 24,000 frames of capture before and after the output, searches within one second, and subtracts the scheduled 500 ms lead from the head offset. It allows up to 480 frames of span variation for local window selection. This does not alter the reported span. Weak steady tone below −70 dBFS, an untrusted marker, ≥1% samples at either rail in aggregate, incomplete input, timeout or stream flags invalidate capture. Device or condition changes require renewed control review.

Only a manually frozen, stable control and at least three new valid A/B pairs can qualify a combined check. A level range of 2 dB and a span range of 3 ms bound the reviewed control, the new control and median comparisons. Single pairs are previews. Always inspect the individual trials, including invalid ones. The level and span gates are installation-specific. Three repeats provide a repeatability check.

A credible failure gives BLOCK even when other items are missing. ERROR takes process exit priority (3). Otherwise BLOCK returns 1, incomplete or solely diagnostic evidence returns 2, and all required checks passing returns 0. An interrupted run returns 130. The outer demo verifies the controlled red result independently.

## Independent holdout

Seeds 8300–8399 generate 100 files with −4 to +1 dB gain, Gaussian noise of 0.6 PCM units RMS and zero, one or two separated in-place gaps lasting 20–119 ms. Starts are on the millisecond grid. Each predicted interval can match one remaining truth interval only if both endpoints are within 48 frames. Count unmatched predictions and truths separately. Report gain error quantiles across files. The pool excludes sub-window offsets, real speech, real acoustic paths and overlapping gaps.
