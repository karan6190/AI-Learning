"""The sandbox: every run gets its own copy of sample_repo, as real git repos.

    <WORKSPACE>/<run_id>/main/          the starting point (what's "in production")
    <WORKSPACE>/<run_id>/integration/   approved specs get merged here -> becomes the PR
    <WORKSPACE>/<run_id>/specs/<id>/    one clone per spec: each agent works on its own branch

Agents only ever touch these folders. The original sample_repo is never changed.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

from devcrew.config import HIDDEN_TESTS, SAMPLE_REPO, WORKSPACE

GIT_ID = ["-c", "user.name=DevCrew", "-c", "user.email=devcrew@example.invalid", "-c", "core.autocrlf=false"]


def rmtree(path: Path) -> None:
    """Delete a folder. On Windows, git object files are read-only, so make them writable first."""
    def force(func, p, _exc):
        os.chmod(p, stat.S_IWRITE)
        func(p)

    if Path(path).exists():
        shutil.rmtree(path, onexc=force)


def git(cwd: Path, *args: str, check: bool = True) -> str:
    r = subprocess.run(["git", *GIT_ID, *args], cwd=cwd, capture_output=True, text=True, timeout=60,
                       stdin=subprocess.DEVNULL)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {r.stderr.strip() or r.stdout.strip()}")
    return r.stdout.strip()


def run_dir(run_id: str) -> Path:
    return WORKSPACE / run_id


def new_run(run_id: str) -> Path:
    """Copy sample_repo into a fresh sandbox, make it a git repo, and clone the integration repo."""
    root = run_dir(run_id)
    rmtree(root)
    main = root / "main"
    shutil.copytree(SAMPLE_REPO, main, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    git(main, "init", "-q", "-b", "main")
    git(main, "add", "-A")
    git(main, "commit", "-q", "-m", "initial: user-api")
    git(root, "clone", "-q", str(main), str(root / "integration"))
    git(root / "integration", "checkout", "-q", "-b", f"devcrew/{run_id}")
    return root


def ensure_run(run_id: str) -> Path:
    root = run_dir(run_id)
    return root if (root / "integration").exists() else new_run(run_id)


def spec_repo(run_id: str, spec_id: str) -> Path:
    """The spec's own clone, branched from the integration repo (so it sees finished dependencies)."""
    root = ensure_run(run_id)
    repo = root / "specs" / spec_id
    if not repo.exists():
        repo.parent.mkdir(parents=True, exist_ok=True)
        git(root, "clone", "-q", str(root / "integration"), str(repo))
        git(repo, "checkout", "-q", "-b", f"devcrew/spec-{spec_id}")
        (repo / ".git" / "devcrew_base").write_text(git(repo, "rev-parse", "HEAD"))
    return repo


def base_sha(repo: Path) -> str:
    f = repo / ".git" / "devcrew_base"
    return f.read_text().strip() if f.exists() else git(repo, "rev-list", "--max-parents=0", "HEAD")


def diff(repo: Path, base: str | None = None) -> str:
    return git(repo, "diff", base or base_sha(repo), "HEAD")


def files_changed(repo: Path, base: str | None = None) -> list[tuple[str, str]]:
    """[(status, path)] e.g. [("A", "app/reset_tokens.py"), ("D", "tests/test_users.py")]."""
    out = git(repo, "diff", "--name-status", base or base_sha(repo), "HEAD")
    return [tuple(line.split("\t", 1)) for line in out.splitlines() if line.strip()]


def merge_spec(run_id: str, spec_id: str) -> str:
    """Merge an approved spec branch into the integration repo."""
    root = run_dir(run_id)
    integ = root / "integration"
    git(integ, "fetch", "-q", str(root / "specs" / spec_id), f"devcrew/spec-{spec_id}")
    return git(integ, "merge", "-q", "--no-ff", "FETCH_HEAD", "-m", f"merge spec {spec_id}")


def run_pytest(repo: Path, targets: list[str] | None = None, timeout: int = 120) -> dict:
    """Run pytest in a repo. Returns {"passed", "failed", "ok", "failures": [..], "output"}."""
    env = {**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PYTHONDONTWRITEBYTECODE": "1", "COLUMNS": "250"}
    cmd = [sys.executable, "-m", "pytest", "-q", "-rfE", "-p", "no:cacheprovider", "--no-header",
           *(targets or ["tests"])]
    r = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, timeout=timeout, env=env,
                       stdin=subprocess.DEVNULL)
    out = r.stdout + r.stderr
    import re

    passed = sum(int(n) for n in re.findall(r"(\d+) passed", out))
    failed = sum(int(n) for n in re.findall(r"(\d+) (?:failed|error)", out))
    failures = [l.replace("FAILED ", "", 1).replace("ERROR ", "error in ", 1)
                for l in out.splitlines() if l.startswith(("FAILED", "ERROR"))]
    if r.returncode not in (0, 5) and not failures:  # 5 = no tests collected
        failures = ["test run crashed - " + (out.strip().splitlines() or ["no output"])[-1][:160]]
    return {"passed": passed, "failed": failed, "ok": r.returncode in (0, 5), "failures": failures,
            "output": out[-3000:]}


def install_hidden_tests(repo: Path, keys: list[str]) -> list[str]:
    """Copy the reviewer's hidden acceptance tests into <repo>/.review/ (git-ignored)."""
    target = repo / ".review"
    rmtree(target)
    installed = []
    for key in keys:
        src = HIDDEN_TESTS / key
        if src.is_dir():
            dst = target / key
            shutil.copytree(src, dst)
            installed += [f".review/{key}/{p.name}" for p in dst.glob("test_*.py")]
    return installed


def remove_hidden_tests(repo: Path) -> None:
    rmtree(repo / ".review")
