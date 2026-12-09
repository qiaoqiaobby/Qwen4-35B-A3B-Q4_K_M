#!/usr/bin/env python3
"""
Controlled Phase 3 ablation runner for Splash 1.7.8 + DealignAI Qwen4-35B-A3B Q4_K_M:
Tests:
  1. activations=bf16, verify-rows=auto, ctx=32K, vision=ON, dflash2=ON
  2. activations=auto, verify-rows=auto, ctx=32K, vision=ON, dflash2=ON
  3. activations=auto, verify-rows=all,  ctx=32K, vision=ON, dflash2=ON
Measures exact boot time, Metal memory, DFlash2 acceptance rate, Chinese & Code median decode tok/s & TTFT.
"""

import json
import os
import signal
import statistics
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

AI_HOME = Path(os.environ.get("AI_HOME", Path.home() / "AI"))
SPLASH_BIN = str(AI_HOME / "runtime" / "splash" / "bin" / "splash")
MODEL_GGUF = str(AI_HOME / "models" / "qwen4" / "dealignai-q4-k-m" / "Qwen4-35B-A3B-Q4_K_M.gguf")
MMPROJ_GGUF = str(AI_HOME / "models" / "qwen4" / "vision" / "mmproj-Qwen4-35B-A3B-BF16.gguf")
DRAFT_DIR = str(AI_HOME / "models" / "qwen4" / "draft" / "RadixArk-Qwen4-35B-A3B-Dflash2")
CACHE_DIR = str(AI_HOME / "cache" / "splash-prefix")

sys.path.insert(0, str(Path(__file__).resolve().parent))
import benchmark_suite as bs


def wait_port_free(port=8000, timeout=30):
    t0 = time.time()
    while time.time() - t0 < timeout:
        res = subprocess.run(["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN"], capture_output=True)
        if res.returncode != 0:
            return
        time.sleep(0.5)


def wait_ready(timeout=240):
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < timeout:
        try:
            with urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=2) as r:
                if r.status == 200:
                    return round(time.perf_counter() - t0, 2)
        except Exception:
            pass
        time.sleep(1)
    raise RuntimeError("Splash failed to become ready within timeout")


def run_config(name: str, activations: str, verify_rows: str, max_ctx: str = "32K", runs: int = 3):
    wait_port_free(8000)
    env = os.environ.copy()
    env["NO_PROXY"] = "127.0.0.1,localhost,::1"
    env["no_proxy"] = "127.0.0.1,localhost,::1"
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        env.pop(k, None)

    cmd = [
        SPLASH_BIN, "serve",
        "--model", "dealignai/Qwen4-35B-A3B-Q4_K_M",
        "--model-dir", MODEL_GGUF,
        "--mmproj", MMPROJ_GGUF,
        "--draft-model", DRAFT_DIR,
        "--served-model-name", "qwen4-35b-a3b-local",
        "--announce-served-name",
        "--host", "127.0.0.1",
        "--port", "8000",
        "--max-context", max_ctx,
        "--max-concurrent-requests", "1",
        "--default-reasoning-effort", "none",
        "--activations", activations,
        "--verify-rows", verify_rows,
        "--kv-format", "int8",
        "--idle-release", "15m",
        "--max-cache-disk", "16G",
        "--persistent-cache",
        "--cache-dir", CACHE_DIR,
    ]
    print(f"\n=== Starting Config: {name} (activations={activations}, verify={verify_rows}, ctx={max_ctx}) ===", flush=True)
    log_path = AI_HOME / "logs" / f"ablation_{name}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_f = log_path.open("w")
    proc = subprocess.Popen(cmd, env=env, stdout=log_f, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        boot_s = wait_ready(240)
        print(f"[{name}] Ready in {boot_s}s", flush=True)

        # Warmup
        bs.stream_chat(
            "http://127.0.0.1:8000",
            {"model": "qwen4-35b-a3b-local", "messages": [{"role": "user", "content": "Hi"}], "max_tokens": 16, "reasoning_effort": "none"},
        )

        zh_runs = []
        for i in range(runs):
            r = bs.stream_chat(
                "http://127.0.0.1:8000",
                {
                    "model": "qwen4-35b-a3b-local",
                    "messages": [{"role": "user", "content": f"[ablation-{name}-zh-{i}] 请从统一内存带宽、KV Cache 量化和投机解码三个方面分析 Apple Silicon 运行 35B MoE 模型的性能特征，约 450 字。"}],
                    "max_tokens": 450,
                    "reasoning_effort": "none",
                },
            )
            zh_runs.append(r)

        code_runs = []
        for i in range(runs):
            r = bs.stream_chat(
                "http://127.0.0.1:8000",
                {
                    "model": "qwen4-35b-a3b-local",
                    "messages": [{"role": "user", "content": f"[ablation-{name}-code-{i}] Write a clean Python LRU cache with TTL expiration, thread safety, and unittest suite. Code only."}],
                    "max_tokens": 512,
                    "reasoning_effort": "none",
                },
            )
            code_runs.append(r)

        st = bs.get_status("http://127.0.0.1:8000")
        m = st.get("metrics") or {}
        mem = bs.get_mem_snapshot()
        res = {
            "name": name,
            "activations": activations,
            "verify_rows": verify_rows,
            "max_ctx": max_ctx,
            "boot_s": boot_s,
            "vision_enabled": st.get("vision"),
            "vision_weights_bytes": (st.get("memory_plan") or {}).get("model", {}).get("memory", {}).get("vision_weights_bytes"),
            "metal_allocated_gb": round((st.get("memory_actual") or {}).get("allocated_bytes", 0) / 1024**3, 3),
            "metal_peak_gb": round((st.get("memory_actual") or {}).get("peak_bytes", 0) / 1024**3, 3),
            "zh_median_decode_tps": round(statistics.median(r["decode_tps"] for r in zh_runs), 2),
            "zh_median_ttft_ms": round(statistics.median(r["ttft_ms"] for r in zh_runs), 1),
            "code_median_decode_tps": round(statistics.median(r["decode_tps"] for r in code_runs), 2),
            "code_median_ttft_ms": round(statistics.median(r["ttft_ms"] for r in code_runs), 1),
            "engine_decode_tps": round(m.get("decode_tokens_per_second", 0), 2),
            "engine_prefill_tps": round(m.get("prefill_tokens_per_second", 0), 2),
            "drafted_tokens": m.get("drafted_tokens", 0),
            "accepted_draft_tokens": m.get("accepted_draft_tokens", 0),
            "draft_acceptance_rate": round(m.get("draft_acceptance_rate", 0), 4),
            "mem_free_pct": mem.get("mem_free_pct"),
            "swap_used_mb": mem.get("swap_used_mb"),
            "memory_pressure": st.get("memory_pressure"),
            "thermal_state": st.get("thermal_state"),
        }
        print(
            f"[{name}] boot={boot_s}s zh={res['zh_median_decode_tps']} tok/s code={res['code_median_decode_tps']} tok/s "
            f"engine_dec={res['engine_decode_tps']} tok/s draft_acc={res['draft_acceptance_rate']*100:.1f}% "
            f"metal={res['metal_allocated_gb']}GB swap={res['swap_used_mb']}MB",
            flush=True,
        )
        return res
    finally:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            proc.wait(timeout=20)
        except Exception:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except Exception:
                pass
        log_f.close()
        wait_port_free(8000)


def main():
    configs = [
        ("bf16_verify_auto", "bf16", "auto", "32K"),
        ("auto_verify_auto", "auto", "auto", "32K"),
        ("auto_verify_all", "auto", "all", "32K"),
    ]
    results = []
    for name, act, vr, ctx in configs:
        results.append(run_config(name, act, vr, ctx, runs=3))
    out = AI_HOME / "benchmarks" / "phase3_ablation.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "results": results}, indent=2))
    print(f"\nSaved Phase 3 ablation results to {out}", flush=True)


if __name__ == "__main__":
    main()
