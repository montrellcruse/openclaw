"""Run one paired OpenClaw tool proof in disposable linked worktrees."""

import fcntl
import os
import resource
import shutil
import subprocess
import sys
import tempfile

from pathlib import Path

versions = {
    "base": "017fc930b0275e77403db91134ac8b26b58951cb",
    "memory": "709f422b06a9106b54507958c24ba1f265e66536",
    "status": "7146405ab2a5ca09e2e8beccb0a6027d10486d3f",
}


def main():
    if sys.argv[1:] not in (["memory"], ["status"], ["status", "--cold"]):
        raise SystemExit("Usage: python3 rerun.py memory | status [--cold]")
    suite = sys.argv[1]
    source = Path(__file__).resolve().parent
    repo = source.parent
    root = Path(tempfile.mkdtemp(prefix="tool-proof-")).resolve()
    print("Private synthetic run directory", root, flush=True)
    for name in (
        "bench.py",
        "report.py",
        "worker-probe.txt",
        "gateway.mts",
        "status.mts",
    ):
        shutil.copy(source / name, root)
    os.nice(16)
    resource.setrlimit(resource.RLIMIT_CPU, (250, 260))
    os.environ.update(
        GOMAXPROCS="2",
        RAYON_NUM_THREADS="1",
        UV_THREADPOOL_SIZE="2",
        NODE_OPTIONS="--max-old-space-size=1350",
        CI="1",
    )
    trees = []

    def git(*args):
        subprocess.run(["git", "-C", repo, *args], check=True)

    try:
        for v in (suite, "base"):
            commit = versions[v]
            if subprocess.run(
                ["git", "-C", repo, "cat-file", "-e", commit], stderr=subprocess.DEVNULL
            ).returncode:
                git("fetch", "--no-tags", "--depth=1", "origin", commit)
            tree = root / ("head" if v == "memory" else v)
            git("worktree", "add", "--detach", tree, commit)
            trees.append(tree)
        with open("/tmp/openclaw-perf-proof-heavy.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            for tree in trees:
                subprocess.run(
                    ["pnpm", "install", "--frozen-lockfile", "--ignore-scripts"],
                    cwd=tree,
                    check=True,
                )
                build = root / (tree.name + "-build")
                build.mkdir()
                subprocess.run(
                    ["node", "scripts/prepare-protocol-validators.mjs"],
                    cwd=tree,
                    env={
                        "HOME": str(build),
                        "TMPDIR": str(build),
                        "PATH": os.environ["PATH"],
                        "GOMAXPROCS": "2",
                        "RAYON_NUM_THREADS": "1",
                        "NODE_OPTIONS": "--max-old-space-size=1100",
                    },
                    check=True,
                )
            subprocess.run(
                [sys.executable, "bench.py", suite, *sys.argv[2:]], cwd=root, check=True
            )
            subprocess.run([sys.executable, "report.py"], cwd=root, check=True)
    finally:
        for tree in trees:
            git("worktree", "remove", tree)
        print(
            "Results remain in",
            root,
            "with disposable Gateway state. Keep the directory private.",
        )


if __name__ == "__main__":
    main()
