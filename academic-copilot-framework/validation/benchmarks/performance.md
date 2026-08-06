# ADE Performance Benchmark

## Summary

| Students | Courses | Build (s) | Match (s) | Rule (s) | Audit (s) | Hash (s) | Peak Mem (MB) |
|---|---|---|---|---|---|---|---|
| 100 | 5000 | 1.079 | 0.746 | 0.05 | 0.066 | 0.17 | 0.3 |
| 1000 | 50000 | 9.535 | 6.592 | 0.447 | 0.573 | 1.514 | 0.49 |
| 10000 | 500000 | 99.057 | 67.605 | 4.575 | 5.88 | 15.897 | 2.64 |

## Notes

- Synthetic transcripts: deterministic generation, 50 courses/student.
- Pipeline: Matcher -> ProgramMatchResult -> RuleEngine -> AuditSnapshot.
- Timings measured with `time.perf_counter` (benchmark tool only); deterministic runtime contract per ADR-0026.
