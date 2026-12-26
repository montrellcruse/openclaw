"""Recalculate the two 10WH follow-ups offline from redacted observations."""
import csv
import math
import random
from collections import defaultdict
from pathlib import Path
from statistics import median


def read(name):
    with Path(__file__).with_name(name + ".csv").open() as f:
        return [{key: val if key in ("arm", "launch", "order") else float(val)
                 for key, val in row.items()} for row in csv.DictReader(f)]


def paired(rows, field):
    arms = [[r[field] for r in rows if r["arm"] == arm] for arm in "AB"]
    assert len(arms[0]) == len(arms[1]) > 0
    return list(zip(*arms))


def rank(values, q=.95):
    return sorted(values)[math.ceil(len(values) * q) - 1]


def summary(pairs):
    a, b = zip(*pairs)
    return median(a), rank(a), median(b), rank(b), median([y - x for x, y in pairs])


def report(label, pairs, pools=None, ci=False):
    a, p, b, q, change = summary(pairs)
    print(f"{label:<25} {a:.5f} / {p:.5f} -> {b:.5f} / {q:.5f}   "
          f"median {100*(b/a-1):+.2f}%   p95 {100*(q/p-1):+.2f}%   "
          f"median paired change {change:+.5f}   lower {sum(y<x for x,y in pairs)}/{len(pairs)}")
    if not ci:
        return
    if pools is None:
        pools = [[[pair] for pair in pairs]]
    rng = random.Random(233250 + len(pairs))
    samples = []
    for _ in range(5000):
        draw = [v for pool in pools for group in rng.choices(pool, k=len(pool)) for v in group]
        x, u, y, v, d = summary(draw)
        samples.append((y - x, v - u, d))
    bounds = [(round(rank(col, .025), 6), round(rank(col, .975), 6))
              for col in zip(*samples)]
    print("    95% intervals for change in median, change in p95, median paired change", bounds)


def roster():
    print("Direct calls in microseconds")
    for i, label in enumerate(("point", "selection", "frozen point", "frozen selection")):
        rows = [r for r in read("direct") if r["case"] == i]
        assert len(rows) == 100 and sum(r["order"] == "AB" for r in rows) == 50
        report(label, [(r["A_us"], r["B_us"]) for r in rows], ci=True)
    for r in read("directory-work"):
        print(r)
    for size, n, count in [(1, 60, 2), (1000, 12, 438)]:
        rows = [r for r in read("reload") if r["agents"] == size]
        print("Reload in ms for", size, "agents")
        assert len(rows) == 2*n
        assert sum(r["order"] == "AB" for r in rows) == n
        for r in rows:
            assert r["captures"] == count and r["records"] == size*count
            r["outside"] = r["rpc"] - r["metadata"]
            r["facts_share"] = 100*r["facts"]/r["rpc"]
        for field in ("rpc", "metadata", "first", "last", "selection", "first_dir",
                      "facts", "facts_cpu", "facts_share", "outside"):
            report(field, paired(rows, field), ci=field in ("rpc", "metadata", "selection", "facts"))
        for suffix in ("", "_dir"):
            hits = []
            groups = defaultdict(list)
            for i in range(1, n+1):
                block = [r for r in rows if r["pair"] == i]
                assert len(block) == 2 and block[0]["order"] == block[1]["order"]
                two = [paired(block, "hit"+j+suffix)[0] for j in ("1", "2")]
                groups[block[0]["order"]].append(two)
                hits.extend(two)
            report("warm hit"+suffix, hits, [groups["AB"], groups["BA"]], ci=True)
        for order in ("AB", "BA"):
            report("RPC "+order, paired([r for r in rows if r["order"] == order], "rpc"))
        if size == 1:
            for segment in (1, 2):
                block = [r for r in rows if r["segment"] == segment]
                report("selection segment "+str(segment), paired(block, "selection"))


def wake():
    probes = read("wake-work")
    assert len(probes) == 28 and sum(r["notices"] for r in probes) == 560
    for case, name in enumerate(("in window", "after hours", "spring gap")):
        print(name, "in ms")
        group = [r for r in probes if r["case"] == case]
        assert len({r["pickup_utc"] for r in group}) == 1
        for arm in "AB":
            counts = {(r["formats"], r["interval"], r["projection"])
                      for r in group if r["arm"] == arm}
            print(arm, "formatter, interval, projection", counts)
        rows = [r for r in read("admission") if r["case"] == case]
        blocks = sorted({r["block"] for r in rows})
        assert len(blocks) == (12 if case == 0 else 1)
        for field in ("wall", "main", "process", "block_cpu", "block_main"):
            pools = defaultdict(list)
            pairs = []
            for i in blocks:
                records = [r for r in rows if r["block"] == i]
                assert len(records) == 32 and sum(r["order"] == "AB" for r in records) == 16
                if field.startswith("block_"):
                    key = "main" if field == "block_main" else "process"
                    entry = [tuple(sum(r[key]+r["gap_"+key] for r in records if r["arm"] == arm)
                                   for arm in "AB")]
                else:
                    entry = paired(records, field)
                pools[records[0]["launch"]].append(entry)
                pairs.extend(entry)
            if case == 0:
                assert len(pools["AB"]) == len(pools["BA"]) == 6
            report(field, pairs, [pools["AB"], pools["BA"]], ci=case == 0)
        report("idle_cpu", paired(group, "idle_cpu"))


if __name__ == "__main__":
    roster()
    wake()
