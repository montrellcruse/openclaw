# Controlled follow-up for OpenClaw 233250 and 233256

Both drafts remain on performance hold. These are the observations from one additional controlled series per question, separate from the earlier measurements in the drafts. No runtime files changed.

Run `python3 report.py` in this directory to recalculate the tables and intervals offline with the Python standard library. The script reads only the five CSV files. It starts no Gateway. This reproduces the numeric analysis of saved observations. For the underlying workloads see the pinned [reload driver](https://github.com/montrellcruse/openclaw/blob/abc6fe0d1a292bda172465c1588d162f2432053f/scripts/perf/plugin-roster-gateway.ts) and [admission driver](https://github.com/montrellcruse/openclaw/blob/27f94143881a98ead227000cf1ada68fc38cb366/scripts/perf/cron-deferred-wake-measure.mjs). The follow-up added external instrumentation and changed pairing and settling as described below.

| Arm | Source revision |
|---|---|
| A, baseline | `017fc930b0275e77403db91134ac8b26b58951cb` |
| B, roster | `abc6fe0d1a292bda172465c1588d162f2432053f` |
| B, wake | `27f94143881a98ead227000cf1ada68fc38cb366` |

All builds used sourcePerformance with Node 26.15.1 on macOS arm64. The Gateway runs used isolated foreground processes, synthetic data and authenticated loopback requests. Values are milliseconds except direct-call microseconds, UTC cutoffs, counts, identifiers and percentages. AB denotes A first. The files preserve measured order. The script prints median / nearest-rank p95 per arm. At 12 or 16 observations p95 is the maximum. Changes are B minus A. The 95% percentile intervals use 5,000 paired bootstrap draws, seeded with 233250 plus observation count. Differences of marginal medians and medians of paired differences are different estimates. These intervals describe the measured host and process samples.

## Roster

- `direct.csv` has 100 randomized pairs per case after 10 warmups. Each value averages 1,000 calls. Cases 0 through 3 are mutable point lookup, mutable selection, frozen point lookup and frozen selection. `directory-work.csv` has separate ownership and coverage counts. Both builds skipped batching for one agent.
- `reload.csv` has serial WebSocket reloads of one synthetic plugin for distinct mutable workspaces. Each arm had at least 10 seconds to settle and one excluded warmup per process. The singleton rate limit stopped the first segment after 29 complete pairs. Those pairs were retained and the remaining 31 used fresh profiles after cooldown, with another 61.5 s pause before pair 58. The fleet used one process pair and 12 reload pairs. Both sizes were balanced by request order.
- First miss, two hits and final miss are separate. Columns ending in `_dir` are workspace selection inside those metadata calls. Column `selection` sums all four. An external preload timed synchronous chat generation captures and counted returned records. `facts` is their wall time and `facts_cpu` their main-thread CPU. Capture and plugin metadata intervals were clipped to each RPC and did not overlap. These are spans during the RPC. They do not identify refresh triggers or establish which work could safely be skipped. Recording overhead remains in the RPC. Warm hit intervals resample both hits together within reload pairs stratified by request order. RPC intervals resample complete pairs and cannot quantify independent startup variance.

## Wake admission

- Cases 0 through 2 are in-window, after hours and the New York spring gap. Each fresh pair had 100 one-minute jobs with 09:00–17:00 active hours and a 17-second anchor. Both profiles were seeded before launch. Settling was ten seconds after the later readiness plus a two-second quiet sample. Twelve in-window starts had balanced launch order. Each control used one additional start.
- `admission.csv` includes all 16 measured pairs per block after three warmups, with eight AB and eight BA requests. Wall time is fetch through parsed receipt. Server time and main-thread and process CPU cover HTTP request start through response finish. Block CPU sums the 16 requests and the 15 intervening gaps for each arm, including time awaiting the other arm. The first row per arm has a zero gap by definition. Process CPU includes concurrent work. These observations cannot identify the responsible worker or establish causality. In-window intervals resample entire fresh-process blocks within launch order.
- `wake-work.csv` contains the separate coverage and New York formatter probe after timing, the quiet-window CPU and the receipt checks. Each arm persisted 20 notices including warmups and the probe. All 560 receipts queued on synthetic job-000 and the other 99 job stores were empty after shutdown. The UTC cutoffs use YYYYMMDDhhmmss. The scheduled slots were synthetic future times. Admission excludes execution and waiting for the slot.
