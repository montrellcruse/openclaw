"""Report an isolated status control run. Keep raw profiles and JSONL private."""

import json
from math import ceil
from pathlib import Path
from statistics import median


def stats(values):
    return [
        round(f(values), 3)
        for f in (median, lambda xs: sorted(xs)[ceil(0.95 * len(xs)) - 1], min, max)
    ]


def dispatch_profile(row):
    # Node on macOS uses the same monotonic clock for hrtime and V8 CPU profiles.
    folder = Path(f"prof-{row['pair']}-{row['revision']}")
    paths = list(folder.glob("*.0.001.cpuprofile"))
    assert len(paths) == 1
    p = json.loads(paths[0].read_text())
    begin = row["marker"]
    end = begin + 1000 * row["entry"]
    assert p["startTime"] < begin < end < p["endTime"]
    names = {n["id"]: n["callFrame"]["functionName"] for n in p["nodes"]}
    parent = {child: n["id"] for n in p["nodes"] for child in n.get("children", [])}
    clock = p["startTime"]
    web = total = 0
    for node, dt in zip(p["samples"], p["timeDeltas"]):
        clock += dt
        if not begin <= clock <= end:
            continue
        total += 1
        while node in parent:
            if names[node] == "loadSortedWebSearchProviders":
                web += 1
                break
            node = parent[node]
    assert total > 0
    return web, total


def main():
    rows = [json.loads(r) for r in Path("samples.jsonl").read_text().splitlines()]
    assert len(rows) == 480
    for r in rows:
        assert r["status"] == 200
        t = dict(r["trace"])
        assert ("tools.effective" in t) == (r["mode"] == "run")
        r.update(
            entry=t["execute"],
            after_entry=r["elapsed"] - t["execute"],
            before=t["before-render"],
            after=r["elapsed"] - t["before-render"],
            resume=t["after-await"] - t["render-end"],
            process_ms=r["cpu"]["end"][0],
            main_ms=r["cpu"]["end"][1],
        )
    print("All times in ms. Median, nearest rank p95, minimum, maximum.")
    for phase, mode in [
        ("first", "run"),
        ("warm", "run"),
        ("warm", "plain"),
        ("warm", "direct"),
    ]:
        groups = {}
        for v in ["base", "status"]:
            group = [
                r
                for r in rows
                if r["revision"] == v and r["phase"] == phase and r["mode"] == mode
            ]
            assert len(group) == (6 if phase == "first" else 72)
            groups[v] = group
            for key in [
                "elapsed",
                "entry",
                "after_entry",
                "before",
                "after",
                "resume",
                "process_ms",
                "main_ms",
            ]:
                print(v, phase, mode, key, stats([r[key] for r in group]))
            if phase == "first":
                counts = [dispatch_profile(r) for r in group]
                print(
                    v,
                    "dispatch samples (web provider load, all)",
                    counts,
                    tuple(map(sum, zip(*counts))),
                )
        for key in ["elapsed", "entry", "before", "after", "process_ms"]:
            deltas = []
            for pair in range(6):
                a, b = [
                    median(r[key] for r in group if r["pair"] == pair)
                    for group in groups.values()
                ]
                deltas.append(round(b - a, 3))
            print(phase, mode, key, "head minus base by pair", deltas)
    for v in ("base", "status"):
        warm = {
            (r["pair"], r["idx"], r["mode"]): r
            for r in rows
            if r["revision"] == v and r["phase"] == "warm"
        }
        for key in ("elapsed", "resume", "after"):
            diffs = [
                [
                    warm[j, i, "plain"][key] - warm[j, i, "direct"][key]
                    for i in range(12)
                ]
                for j in range(6)
            ]
            print(
                v,
                key,
                "paired ordinary minus direct control",
                [round(median(xs), 4) for xs in diffs],
            )


if __name__ == "__main__":
    main()
