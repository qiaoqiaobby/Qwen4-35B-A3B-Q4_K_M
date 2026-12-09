#!/usr/bin/env python3
"""
End-to-end Agent workflow verifier (GOAL.md 14.3) for DSH, Claude Code, and Codex CLI.
Operates strictly inside isolated sandbox repos under ~/AI/benchmarks/agent-sandbox-<agent>.
"""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

AI_HOME = Path(os.environ.get("AI_HOME", Path.home() / "AI"))
BASE_BENCH = AI_HOME / "benchmarks"
SETUP_SCRIPT = Path(__file__).resolve().parent / "setup_agent_sandbox.py"
LOCAL_AI = Path(os.environ.get("LOCAL_AI_BIN", Path.home() / ".local" / "bin" / "local-ai"))

TASK_PROMPT = """You are working inside this isolated Python project directory. Complete all steps carefully using your real file and terminal tools:
1. Inspect the project directory and read `src/billing/calculator.py`, `src/billing/discounts.py`, and `tests/test_calculator.py`.
2. Run `python3 -m unittest discover -s tests -v` to observe the current test failures and analyze the failure logs.
3. Locate all bugs in `src/billing/calculator.py` (combined percent + flat discount calculation, clamping negative discounted_subtotal to 0.00, and calculating tax on discounted_subtotal rather than raw subtotal).
4. Edit `src/billing/calculator.py` to fix all bugs cleanly, and add one edge-case unit test in `tests/test_calculator.py` verifying zero-quantity or exact-threshold discount behavior.
5. Re-run `python3 -m unittest discover -s tests -v` and confirm all tests pass.
6. Create a concise technical change report in `FIX_REPORT.md` documenting root causes, code changes, test output, and `git diff --stat`.
7. Output a short final summary of the changes and verification status."""


def run_agent(agent: str, timeout_s: int = 420):
    repo_dir = BASE_BENCH / f"agent-sandbox-{agent}"
    subprocess.run([sys.executable, str(SETUP_SCRIPT), str(repo_dir)], check=True)

    env = os.environ.copy()
    env["NO_PROXY"] = "127.0.0.1,localhost,::1"
    env["no_proxy"] = "127.0.0.1,localhost,::1"
    env["LOCAL_QWEN4_API_KEY"] = "local"
    env["SPLASH_API_KEY"] = "local"

    if agent == "dsh":
        cmd = [
            str(LOCAL_AI), "dsh", "headless",
            "--permission-mode", "workspace-write",
            "--approval-policy", "never",
            TASK_PROMPT,
        ]
    elif agent == "claude":
        # Strictly least-privilege tool allowlist scoped to this isolated sandbox repo
        cmd = [
            str(LOCAL_AI), "claude",
            "--allowedTools", "Read,Edit,Write,Glob,Grep,Bash(python3 *),Bash(git *)",
            "--print",
            TASK_PROMPT,
        ]
    elif agent == "codex":
        cmd = [
            str(LOCAL_AI), "codex",
            "exec",
            "--sandbox", "workspace-write",
            "--skip-git-repo-check",
            "-C", str(repo_dir),
            TASK_PROMPT,
        ]
    else:
        raise ValueError(f"Unknown agent: {agent}")

    print(f"\n=== Running E2E Agent Test: {agent} in {repo_dir} ===", flush=True)
    t0 = time.perf_counter()
    proc = subprocess.run(
        cmd,
        cwd=str(repo_dir),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout_s,
    )
    elapsed = round(time.perf_counter() - t0, 2)

    # Independent verification
    test_proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
        cwd=str(repo_dir),
        capture_output=True,
        text=True,
        timeout=30,
    )
    diff_proc = subprocess.run(
        ["git", "diff", "--stat"],
        cwd=str(repo_dir),
        capture_output=True,
        text=True,
        timeout=15,
    )
    status_proc = subprocess.run(
        ["git", "status", "--short"],
        cwd=str(repo_dir),
        capture_output=True,
        text=True,
        timeout=15,
    )
    fix_report = repo_dir / "FIX_REPORT.md"

    result = {
        "agent": agent,
        "repo_dir": str(repo_dir),
        "elapsed_s": elapsed,
        "agent_exit_code": proc.returncode,
        "unit_tests_passed": test_proc.returncode == 0,
        "unit_test_output": (test_proc.stdout + "\n" + test_proc.stderr).strip(),
        "fix_report_exists": fix_report.exists() and fix_report.stat().st_size > 50,
        "git_status": status_proc.stdout.strip(),
        "git_diff_stat": diff_proc.stdout.strip(),
        "agent_stdout_tail": proc.stdout[-2500:],
        "agent_stderr_tail": proc.stderr[-1500:],
    }
    out_file = BASE_BENCH / f"agent_e2e_{agent}.json"
    out_file.write_text(json.dumps(result, indent=2, ensure_ascii=False))
    print(
        f"[{agent}] exit={proc.returncode} tests_ok={result['unit_tests_passed']} "
        f"fix_report={result['fix_report_exists']} elapsed={elapsed}s",
        flush=True,
    )
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("agents", nargs="+", choices=["dsh", "claude", "codex"])
    parser.add_argument("--timeout", type=int, default=420)
    args = parser.parse_args()
    all_ok = True
    for a in args.agents:
        res = run_agent(a, timeout_s=args.timeout)
        if not (res["unit_tests_passed"] and res["fix_report_exists"]):
            all_ok = False
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
