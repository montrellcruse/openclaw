"""Summarize synthetic paired traces without emitting local paths or credentials."""

from pathlib import Path
from statistics import median
from math import ceil
import json
import hashlib


def stats(values):
    ordered = sorted(values)
    return [
        round(x, 3)
        for x in [
            min(values),
            median(values),
            ordered[ceil(0.95 * len(values)) - 1],
            max(values),
        ]
    ]


def sha(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True).encode()).hexdigest()


if Path("paired.json").exists():
    raw = json.loads(Path("paired.json").read_text())
    warm = raw[3:]
    first = json.loads(Path("first.json").read_text())
    for v in ["base", "head"]:
        calls = [row[v] for row in warm]
        print(
            v,
            "first corpus",
            round(first[v][0]["elapsed"], 3),
            round(first[v][1]["ms"], 3),
        )
        print(
            v,
            "total",
            stats([a["elapsed"] for a, b in calls]),
            "score",
            stats([b[1]["ms"] for a, b in calls]),
            "window",
            stats([b[0]["ms"] for a, b in calls]),
        )
        print(
            v,
            "ranked",
            len(set(sha(a["results"]) for a, b in calls)),
            sha(calls[0][0]["results"]),
        )
        print(
            v,
            "representative",
            calls[0][0]["status"],
            calls[0][1],
            [(x["path"], x["score"]) for x in calls[0][0]["results"][:3]],
        )
if Path("status-pairs.json").exists():
    raw = json.loads(Path("status-pairs.json").read_text())
    for v in ["base", "status"]:
        for i, mode in enumerate(["capability", "plain"]):
            first = raw[0][v][i]
            calls = [row[v][i] for row in raw[3:]]
            print(
                v,
                mode,
                "first",
                round(first["elapsed"], 3),
                "warm",
                stats([a["elapsed"] for a in calls]),
            )
            medianCall = sorted(calls, key=lambda a: a["elapsed"])[len(calls) // 2]
            print(
                "trace",
                medianCall["status"],
                [(k, round(t, 2)) for k, t in medianCall["trace"]],
                medianCall["lines"],
            )

if Path("cold.json").exists():
    raw = json.loads(Path("cold.json").read_text())
    assert len(raw) == 5
    for v in ("base", "status"):
        for i, mode in enumerate(["first capability", "plain following capability"]):
            print(
                v,
                mode,
                "min median p95 max",
                stats([pair[v][i]["elapsed"] for pair in raw]),
            )
