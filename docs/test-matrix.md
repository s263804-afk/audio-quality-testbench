# Requirement traceability

Run `scripts/verify.ps1` or `bash scripts/verify.sh` from the repository root. Each verification writes a new JUnit and TRX directory under `artifacts/`. The demo index and holdout use independent UTC run directories. The table gives test names as collected by pytest or xUnit. AQ-001 is the controlled incident.

| ID | Input and operation | Oracle and evidence | Automated coverage |
|---|---|---|---|
| AQ-01 | Normal 8 s reference and fixed builds | Zero marker offsets, exact PCM, no event. JSON plus figure hash verification | test_normal_path_and_tamper_detection |
| AQ-02 | Request 9,600 bytes at 192,000, return 960 | Regressed +4,320 frames, fixed exact. regressed.xml, fixed.xml, read excerpt and recount | test_transparent_pcm, test_release_evidence, scripts/recount.py |
| AQ-03 | Non-seekable 1, 3, 9,599, 9,600 byte caps, 20 seeded plans, malformed last sample | Compare all bytes including the tail. TRX and seed-indexed JUnit cases identify the smallest failing seed if any | ReassemblesNonSeekableStream, RejectsHalfSampleAtEof, test_blind_fragmentation |
| AQ-04 | Replace or insert 4,320 zero frames at 96,480 | Both have low energy. Only insertion shifts the tail and length. Muted control retains its declaration | test_insert_versus_erase_and_leading_padding, test_intentional_mute_identified_after_measurement |
| AQ-05 | Original silence, 19/20/21 ms hand-built gaps and separated events | 0/1/1 at the boundary, two events counted separately, holdout endpoint errors | test_millisecond_boundary, test_independent_events_and_intentional_silence, scripts/holdout.py |
| AQ-06 | Prefix 2,400 zeros | Both markers move +50 ms, span 0, exposed length delta | test_insert_versus_erase_and_leading_padding |
| AQ-07 | −6 dB, 1,020 Hz, one attenuated band and intentional transforms | Gain error <0.1 dB, out-of-limit tone, 4 kHz ratio ≈−6 dB. Inspect JUnit and metric rows | test_level_frequency_and_bands, test_off_frequency_rejected_by_diagnostic, SaturatesAndMutesHalfOpenRange |
| AQ-08 | Known residuals, rail sequences, sub-rail clipping and second harmonic | 20/35 dB ±1 dB, accurate counts, THD 1% ±0.1 percentage point | test_known_noise, test_distortion_rails_and_silence |
| AQ-09 | Digital silence, missing tail, no input, overflow, untrusted markers | Digital BLOCK remains visible, unusable simulated acquisition INVALID. See invalid sample | test_blind_file_names_and_invalid_marker, test_invalid_capture, test_live_rejection_preserves_digital_block |
| AQ-10 | Arbitrary PCM and duplicated head | No scheduled events or release pass. Ambiguous lag withheld | test_ambiguous_marker_and_unlabelled_audio, test_exploratory_and_malformed |
| AQ-11 | Hand-coded odd padded JUNK, truncated or empty input, wrong channels, Chinese and spaced paths | Two readers agree on [4,2]. Invalid input rejected. Read-only source unchanged | test_extra_chunk_and_malformed, test_external_copy_and_read_only_input |
| AQ-12 | Process exit 9, withheld output, timeout, cancellation, retry | Nonzero exit, process tree gone, no false pass. Check JUnit and error JSON | test_missing_output, test_child_nonzero_timeout_and_retry, test_cleanup_check_handles_reaped_and_running_processes, test_process_cancellation, test_renderer_timeout_is_an_error |
| AQ-13 | Approve once, change transform, alter metadata or remove evidence | Explicit rejection, no automatic reapproval | test_concurrent_evidence_and_explicit_approval, test_clean_rejection_and_partial_evidence, test_no_false_pass |
| AQ-14 | Rename identical candidates and vary read limits/offsets at 20 seeds with aperiodic PCM | Same measurements after renaming, unique injected boundaries recovered byte-for-byte | test_blind_fragmentation, test_blind_file_names_and_invalid_marker |
| AQ-15 | In-memory cable, unavailable and mismatched devices, CI, interrupted stream | Closure on every path. No hardware pass from simulation. Real test requires the operator card | test_virtual_cable_observed_delay, test_mock_alternating_pairs_and_invalid_preflight, test_cancel_closes_stream, test_no_live_in_ci, test_device_checks_and_safe_stimulus |
| AQ-16 | Concurrent fresh runs, repeated input, imported candidate, clean checkout | Equal measured results, distinct IDs, correct exit codes, portable relative figures | test_concurrent_evidence_and_explicit_approval, test_release_evidence, scripts/demo.py, docs/validation.md |
| AQ-17 | HTML markup and private path/device placeholders in local logs | Escaped HTML, allowlisted ZIP, redacted VSTest execution identity, no logs or recordings | test_html_and_export_are_safe, test_ci_evidence_removes_execution_identity, test_release_evidence |

A green outer verifier requires the controlled child to fail on its PCM assertion, all ordinary tests to pass, a schema-valid six-run demonstration and a successful synthetic holdout. The exact case counts and platform limits are in [validation](validation.md).
