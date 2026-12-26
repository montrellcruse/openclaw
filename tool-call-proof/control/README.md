# Session status follow-up control

This is a reproduction of a single instrumented experiment for OpenClaw #233257. The base is `017fc930b0275e77403db91134ac8b26b58951cb` and the head is `7146405ab2a5ca09e2e8beccb0a6027d10486d3f`. The main proof and its original per-request traces remain in the parent directory.

## What was retained

- [pairs.csv](pairs.csv) records all six process-pair comparisons from the printed run summaries. A is base and B is head. Times before execution run from starting the HTTP request to entry into the session status tool. Counts are main-thread V8 samples in that interval, with a subset whose stacks include `loadSortedWebSearchProviders`. These are samples, not invocation counts.
- The four delta columns subtract base from head. The first two compare first-use latency, overall and from the call to the renderer through JSON decoding. Warm deltas compare each process's median. The final two columns take the median of 12 within-process differences, ordinary plain minus control, separately on each revision.
- [summary.csv](summary.csv) records pooled measurements from printed output. Times are milliseconds. Percentiles use nearest rank. At six observations p95 is the maximum. The pre-execution pair values have two decimal places, so recomputed statistics can differ by rounding. Medians of separate intervals need not sum to the median of a full request.

The original 480 individual request records and CPU profiles were removed with the disposable environment. These tables preserve the printed aggregates. They cannot independently reconstruct all request percentiles. The packaged replay was assembled from the experiment code after cleanup. Probe insertion, syntax and request scheduling were checked without taking a second set of measurements.

## Replay

Use macOS arm64 with Python 3.11+, Node 26.15.1 and pnpm 12.15.0. Run in a full checkout of the proof branch in the fork hosting both commits, from the repository root.

```sh
python3 tool-call-proof/control/run.py
```

The script fetches missing commits, uses detached temporary worktrees, installs frozen dependencies with package scripts disabled and generates validators. A local advisory lock serializes the load. Raw data from a replay, including V8 profiles that may contain local paths, stays in the private directory printed by the runner. Keep that directory private. The runner removes the linked worktrees.

## Design and limits

Twelve foreground loopback Gateways ran serially, alternating AB and BA across six pairs. Each had separate state, profile, synthetic credentials and workspace. All received the same synthetic session data and policy, the same lean settings and two-CPU worker sizing, five seconds of settling, forced GC and a further second of settling. Load at process launches ranged from 2.26 to 3.22 over one minute. Both trees received a 120 ms asynchronous delay before the session cost read. No delay was added to inventory.

For each process the driver took one first capability sample after readiness, then three preliminary requests. Next came 12 groups of a capability request and two plain requests, alternating the two plain positions. The benchmark-only branch uses a direct await on the head for the control plain request. The base always uses a direct await, providing a placebo. The head's ordinary plain call retains the PR's Promise.all. Both control and ordinary plain calls made zero inventory requests. Each of 168 capability requests made one. All 480 returned HTTP 200 with matching capability inventory and denial lines.

The hypothesis was that the additional wait could explain a millisecond-scale plain regression. That would require a matching change in resumption or rendering, an improvement in at least five of six processes and a difference larger than placebo. Direct await improved the paired median in three of six processes. The original head resumed after rendering in 0.004 ms at the warm plain median. The data do not justify a change to the implementation.

The warm capability process CPU p95 increased from 137.148 to 388.702 ms while its median fell. Main-thread samples during high-CPU requests included garbage collection on both revisions. CPU counts include background work across threads and profiling itself can affect timings. The common first-use web-search setup stack does not establish why times differed. This single-host source run cannot rule out a regression. Acceptance remains a performance-owner decision.
