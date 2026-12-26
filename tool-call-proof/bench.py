import os
import tempfile
import shutil
import json
import subprocess
import socket
import uuid
import time
import signal
import hashlib
import sys
import statistics
from pathlib import Path

suite = sys.argv[1]
assert suite in ("memory", "status")
smoke = "--smoke" in sys.argv
candidate = "head" if suite == "memory" else "status"
root = Path.cwd()
assert not any(
    (root / v / "gateway-tool-proof.mts").exists() for v in ("base", candidate)
)
label = uuid.uuid4().hex[:9]
live = {}


def fetch_git(v, *args):
    return subprocess.check_output(["git", "-C", v, *args])


def status_probe(tree):
    markers = {
        "src/status/status-text.ts": [
            (
                "return (await buildStatusReplyParts(params)).text;",
                """globalThis.gatewayProofTrace?.("render-start");
    const card = (await buildStatusReplyParts(params)).text;
    globalThis.gatewayProofTrace?.("render-end");
    return card;""",
            ),
            (
                "const loaded = await withTimeout(",
                """globalThis.gatewayProofTrace?.("cost-read");
     await new Promise(resolve => setTimeout(resolve, 120));
     const loaded = await withTimeout(""",
            ),
        ],
        "src/gateway/server-methods/tools-effective.ts": [
            (
                "const { params, respond, context } = options;",
                """globalThis.gatewayProofTrace?.("tools.effective");
      const { params, respond, context } = options;""",
            )
        ],
    }
    saved = {}
    for name, edits in markers.items():
        p = tree / name
        original = p.read_text()
        assert original == fetch_git(tree, "show", "HEAD:" + name).decode()
        new = original
        for before, after in edits:
            assert original.count(before) == 1, (name, before, original.count(before))
            new = new.replace(before, after)
        saved[p] = (original, new)
    return saved


def start(v):
    tree = root / v
    worker = Path("extensions/memory-core/src/memory/manager-search.worker.ts")
    original = fetch_git(v, "show", "HEAD:" + str(worker))
    assert (tree / worker).read_bytes() == original
    assert (
        fetch_git(v, "rev-parse", "HEAD")
        .decode()
        .strip()
        .startswith(
            {"base": "017fc930b0", "head": "709f422b06", "status": "7146405ab2"}[v]
        )
    )
    home = Path(tempfile.mkdtemp(dir=root, prefix=v + "-" + label + "-"))
    (home / "bin").mkdir()
    (home / "bin/node").symlink_to(shutil.which("node"))
    state = home / "state"
    state.mkdir()
    (home / "tmp").mkdir()
    trace = home / "trace.ndjson"
    trace.touch()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    profile = "proof-" + v + "-" + label
    env = dict(
        HOME=str(home),
        TMPDIR=str(home / "tmp") + "/",
        PATH=str(home / "bin") + ":/usr/bin:/bin:/usr/sbin:/sbin",
        USER="fixture",
        OPENCLAW_HOME=str(home),
        OPENCLAW_STATE_DIR=str(state),
        OPENCLAW_CONFIG_PATH=str(state / "openclaw.json"),
        OPENCLAW_PROFILE=profile,
        OPENCLAW_LAUNCHD_LABEL="local." + profile,
        OPENCLAW_GATEWAY_PORT=str(port),
        OPENCLAW_BUNDLED_PLUGINS_DIR=str(tree / "extensions"),
        NODE_OPTIONS="--max-old-space-size=960 --max-semi-space-size=4",
        GOMAXPROCS="2",
        UV_THREADPOOL_SIZE="2",
        RAYON_NUM_THREADS="1",
        NO_COLOR="1",
        OPENCLAW_DISABLE_BONJOUR="1",
        OPENCLAW_NO_RESPAWN="1",
        OPENCLAW_SKIP_CHANNELS="1",
        OPENCLAW_SKIP_CRON="1",
        OPENCLAW_SKIP_GMAIL_WATCHER="1",
        OPENCLAW_SKIP_BROWSER_CONTROL_SERVER="1",
        OPENCLAW_SKIP_CANVAS_HOST="1",
        OPENCLAW_SKIP_ACPX_RUNTIME="1",
        OPENCLAW_SKIP_ACPX_RUNTIME_PROBE="1",
        OPENCLAW_SKIP_PROVIDERS="1",
    )
    k = "await searchChunksByEmbedding({ ...request.query, db })"
    assert original.decode().count(k) == 1
    prefix = 'import {appendFileSync as probeWrite} from "node:fs"; import {threadId as probeThread} from "node:worker_threads";\n'
    source = prefix + original.decode().replace(
        k,
        Path("worker-probe.txt")
        .read_text()
        .strip()
        .replace("PROBE_FILE", json.dumps(str(trace))),
    )
    harness = tree / "gateway-tool-proof.mts"
    log = open(home / "child.log", "w")
    print("Launching", v, home.name, port, flush=True)
    edits = (
        {tree / worker: (original.decode(), source)}
        if suite == "memory"
        else status_probe(tree)
    )
    if suite == "memory":
        # The plugin source loader transpiles import.meta.resolve out of this watcher.
        # Resolve the same installed TSX entry before loading the plugin.
        w = tree / "src/agents/workspace-worker.ts"
        prev = w.read_text()
        assert (
            fetch_git(v, "show", "HEAD:src/agents/workspace-worker.ts").decode() == prev
        )
        key = 'import.meta.resolve("tsx/esm/api")'
        assert prev.count(key) == 1
        resolved = subprocess.check_output(
            ["node", "--input-type=module", "-e", f"console.log({key})"],
            cwd=tree,
            env=env,
            text=True,
        ).strip()
        edits[w] = (prev, prev.replace(key, json.dumps(resolved)))
    for file, (before, after) in edits.items():
        file.write_text(after)
    shutil.copy("gateway.mts" if suite == "memory" else "status.mts", harness)
    try:
        child = subprocess.Popen(
            [
                "node",
                "--expose-gc",
                "--optimize-for-size",
                "--import",
                "tsx",
                harness.name,
            ],
            env=env,
            cwd=tree,
            stdin=subprocess.PIPE,
            stdout=log,
            stderr=log,
            start_new_session=True,
            text=True,
        )
    except:
        for file, (before, after) in edits.items():
            file.write_text(before)
        harness.unlink()
        raise
    live[v] = (child, home, trace, edits, harness, log)
    await_file(v, lambda: (state / "ready").exists(), 120)
    print("Warm", v, trace.read_text()[-440:], flush=True)


def guard_memory():
    lines = subprocess.check_output(
        ["/bin/ps", "-eo", "pgid,rss"], text=True
    ).splitlines()[1:]
    total = sum(
        int(b)
        for a, b in [r.split() for r in lines]
        if int(a) in {obj[0].pid for obj in live.values()}
    )
    if total > 5 * 1024 * 1024:
        raise Exception(f"RSS cap exceeded at {total} KiB")


def await_file(v, check, timeout):
    p, home, *_ = live[v]
    start = time.monotonic()
    while not check():
        if p.poll() is not None or time.monotonic() - start > timeout:
            raise Exception(v + " failed, check " + home.name)
        if time.monotonic() - start > 2:
            guard_memory()
        time.sleep(0.12)


def invoke(v, mode="run"):
    guard_memory()
    p, home, trace, *_ = live[v]
    a = trace.stat().st_size
    log = home / "child.log"
    with log.open() as f:
        f.seek(0, 2)
        p.stdin.write(mode + "\n")
        p.stdin.flush()
        start = time.monotonic()
        while True:
            line = f.readline()
            if line.startswith("SAMPLE "):
                data = json.loads(line[7:])
                break
            if p.poll() is not None or time.monotonic() - start > 30:
                raise Exception("sample timeout")
            if not line:
                time.sleep(0.01)
    if suite == "status":
        print(
            v,
            mode,
            round(data["elapsed"], 2),
            [(k, round(x, 2)) for k, x in data["trace"]],
            flush=True,
        )
        events = [k for k, x in data["trace"]]
        assert (
            events.count("tools.effective") == int(mode == "run")
            and events.count("render-start") == 1
            and events.count("render-end") == 1
            and events.count("cost-read") == 1
        )
        if mode == "run":
            assert (events.index("tools.effective") < events.index("render-end")) == (
                v == "status"
            )
        return data
    with trace.open() as f:
        f.seek(a)
        rows = [json.loads(x) for x in f]
    print(
        v,
        "end-to-end",
        round(data["elapsed"], 2),
        "embeds",
        data["embeds"],
        "probe",
        [(r["ids"], r["n"], r["outside"], round(r["ms"], 3)) for r in rows],
        flush=True,
    )
    assert (
        len(rows) == 2
        and rows[0]["ids"] == 0
        and rows[0]["n"] == 200
        and rows[0]["outside"] == 0
    )
    assert rows[1]["ids"] == rows[1]["n"] == rows[1]["outside"] == 128
    assert len(data["results"]) == 32 and any(
        r["path"].startswith("memory/lex-") for r in data["results"]
    )
    return data, rows


def stop():
    for child, home, trace, edits, harness, log in live.values():
        if child.poll() is None:
            try:
                child.stdin.write("close\n")
                child.stdin.flush()
                child.wait(timeout=10)
            except (BrokenPipeError, subprocess.TimeoutExpired):
                if child.poll() is None:
                    os.killpg(child.pid, signal.SIGTERM)
                try:
                    child.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
                    child.wait()
        for file, (before, after) in edits.items():
            assert file.read_text() == after
            file.write_text(before)
        harness.unlink()
        log.close()
    live.clear()


if "--cold" in sys.argv:
    assert suite == "status"
    all_rows = []
    print("Cold host load", os.getloadavg(), flush=True)
    for j in range(5):
        trials = {}
        for variant in ["base", "status"] if j % 2 == 0 else ["status", "base"]:
            try:
                start(variant)
                home = live[variant][1]
                trials[variant] = [invoke(variant), invoke(variant, "plain")]
                assert "failed during load" not in (home / "child.log").read_text()
            finally:
                stop()
            if home.resolve().parent == root and (home / "state/ready").exists():
                shutil.rmtree(home)
        assert trials["base"][0]["lines"] == trials["status"][0]["lines"]
        all_rows.append(trials)
        Path("cold.json").write_text(json.dumps(all_rows))
    sys.exit(0)


try:
    out = []
    start(candidate)
    if smoke:
        invoke(candidate)
        sys.exit(0)
    if suite == "status":
        first_head = [invoke(candidate), invoke(candidate, "plain")]
    start("base")
    print("Host load", os.getloadavg(), flush=True)
    if suite == "status":
        for j in range(-3, 21):
            pair = {}
            for v in ["base", "status"] if j % 2 == 0 else ["status", "base"]:
                pair[v] = (
                    first_head
                    if j == -3 and v == candidate
                    else [invoke(v), invoke(v, "plain")]
                )
            assert pair["base"][0]["lines"] == pair["status"][0]["lines"]
            out.append(pair)
        Path("status-pairs.json").write_text(json.dumps(out))
        for v in ["base", "status"]:
            for num, name in enumerate(["capable", "plain"]):
                xs = sorted(row[v][num]["elapsed"] for row in out[3:])
                print(
                    v,
                    name,
                    "first",
                    out[0][v][num]["elapsed"],
                    "min median p95 max",
                    xs[0],
                    xs[10],
                    xs[19],
                    xs[20],
                )
        sys.exit(0)
    for j in range(-3, 21):
        row = {
            v: invoke(v) for v in (["base", "head"] if j % 2 == 0 else ["head", "base"])
        }
        assert row["base"][0]["results"] == row["head"][0]["results"]
        out.append(row)
    first = {}
    for v in ["base", "head"]:
        home = live[v][1]
        rows = [
            json.loads(line)
            for line in (home / "trace.ndjson").read_text().splitlines()
        ]
        first[v] = [
            json.loads((home / "state/first.json").read_text()),
            next(r for r in rows if r["ids"]),
        ]
        assert first[v][1]["n"] == first[v][1]["outside"] == 128
    assert first["base"][0]["results"] == first["head"][0]["results"]
    Path("first.json").write_text(json.dumps(first))
    Path("paired.json").write_text(json.dumps(out))
    out = out[3:]
    for v in ["base", "head"]:
        for name, samples in [
            ("score", [row[v][1][1]["ms"] for row in out]),
            ("total", [row[v][0]["elapsed"] for row in out]),
        ]:
            print(
                v,
                name,
                "median",
                statistics.median(samples),
                "p95",
                sorted(samples)[19],
            )
        print(
            "ranked sha256",
            hashlib.sha256(
                json.dumps(out[0][v][0]["results"], sort_keys=True).encode()
            ).hexdigest(),
        )
finally:
    stop()
