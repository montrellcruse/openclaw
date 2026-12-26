# Paired Gateway tool checks

This directory contains bench-only files for two OpenClaw PRs. The scripts run in newly created detached worktrees and leave both product commits unchanged.

Use macOS or Linux with Git, Python 3.11+, pnpm 12.15.0 and Node 26.15.1. Run one workload at a time from this proof branch in the fork that holds the pinned commits.

```sh
python3 tool-call-proof/rerun.py memory
python3 tool-call-proof/rerun.py status
python3 tool-call-proof/rerun.py status --cold
```

Each command installs the frozen dependencies with lifecycle scripts disabled, generates protocol validators, and starts foreground Gateways on ephemeral loopback ports. Each child gets a newly created home, config, state, workspace, profile, random token, and a minimal environment. No service manager, shared Gateway, user credentials or remote embedding service is needed. A local advisory lock serializes resource-intensive work with other runs.

Each measurement starts before the HTTP POST and ends after JSON decoding. The driver alternates pair order and issues one request at a time. The default runs summarize 21 warm pairs after three preliminary pairs. Spread is min to max and p95 uses nearest rank. A first observation is printed separately from the warm distribution. Local machine load, dependency caches and the small sample affect timings.

## Memory

The first request bootstraps the schema from a single workspace document. We add synthetic rows to the private SQLite index using its actual schema and FTS triggers. A local OpenAI-compatible endpoint returns fixed 128-dimensional vectors. The SQLite fallback path handles the initial window and the subsequent keyword scoring. It does not require a native vector extension. The timer in the real worker surrounds the call to the production scorer. Emitting the trace is outside this inner timer but included in HTTP latency. The runner checks the window size, disjoint keyword set, scored count, and full ranked result equality for every compared pair.

## Session status

The runner writes a session through the SQLite session accessor and denies browser and canvas. Both trees receive the same 120 ms asynchronous delay in the session cost read. The renderer, read, Gateway handler, policy evaluation and response formatting all run. Only timing probes and this delay are inserted. The assertions check the handler invocation count and ordering, the available inventory and denial reason on the card, and the absence of inventory work on plain requests.

The status workload sends a capability request followed by a plain request for each revision. The default run keeps the same two processes throughout. Its first pair is labeled separately in `status.csv`. The `--cold` run launches ten new processes serially, alternating revision order across five pairs. Each process gets fresh state. The first capability request starts after Gateway readiness, followed immediately by the plain request. The latter is a second request in the same process. The cold run excludes process launch time and does not flush OS caches. Results are in `status-cold.csv`.

## Output

The runner removes its linked worktrees after the checks. The printed private temporary directory holds the paired samples. Default runs also retain synthetic state and per-child logs. It contains short-lived test tokens. Keep it private and share only the aggregate summary.
The child runs the repository's real Gateway from TypeScript using tsx and the generated protocol validators. Matching settings select the lean resource profile, limit worker-pool sizing to two logical CPUs and run GC once before the comparison. The harness asks the source loader to use the published import conditions for two import-only dependencies, agentprofiles and unicorn-magic. It resolves the same installed tsx/esm/api entry in advance for the workspace watcher because the plugin transpiler strips import.meta.resolve. Both trees receive these source-runner adjustments. The search implementation, policy evaluation, renderer output and tool responses are unmocked.
