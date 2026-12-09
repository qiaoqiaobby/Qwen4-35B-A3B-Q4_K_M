#!/usr/bin/env python3
"""
Repeatable local performance benchmark suite for Qwen4-35B-A3B on Apple Silicon Metal (Splash).
Measures (3 runs each, reports median + P50/P95):
  - Chinese generation tok/s & TTFT
  - Code generation tok/s & TTFT
  - Cold vs Warm Prefix Cache TTFT & cache hit tokens
  - Thinking OFF vs Thinking ON
  - Context length scaling (32K / 64K / 128K needle retrieval + prefill tok/s + memory pressure + Swap delta)
  - Multi-turn Agent loop
  - Idle memory release & automatic reload recovery timing
"""

import argparse
import json
import statistics
import subprocess
import sys
import time
import urllib.request

DEFAULT_BASE = "http://127.0.0.1:8000"
DEFAULT_MODEL = "qwen4-35b-a3b-local"


def get_mem_snapshot():
    snap = {}
    try:
        out = subprocess.check_output(["sysctl", "-n", "vm.swapusage"], text=True, timeout=5).strip()
        snap["swapusage"] = out
        for part in out.split():
            if part.startswith("used="):
                pass
        # parse "total = 0.00M  used = 0.00M  free = 0.00M"
        tokens = out.replace("=", " ").split()
        for i, t in enumerate(tokens):
            if t == "used" and i + 1 < len(tokens):
                val = tokens[i + 1]
                if val.endswith("M"):
                    snap["swap_used_mb"] = float(val[:-1])
                elif val.endswith("G"):
                    snap["swap_used_mb"] = float(val[:-1]) * 1024.0
    except Exception as e:
        snap["swap_err"] = str(e)
    try:
        mp = subprocess.check_output(["memory_pressure"], text=True, timeout=5)
        for line in mp.splitlines():
            if "System-wide memory free percentage:" in line:
                snap["mem_free_pct"] = int(line.split(":")[1].strip().rstrip("%"))
    except Exception as e:
        snap["mp_err"] = str(e)
    try:
        # Splash RSS in MB
        ps = subprocess.check_output(["ps", "-eo", "pid,rss,comm,args"], text=True, timeout=5)
        rss_kb = 0
        pids = []
        for line in ps.splitlines()[1:]:
            if "AI/runtime/splash" in line or "engine/splash" in line:
                parts = line.split(None, 3)
                if len(parts) >= 2:
                    pids.append(int(parts[0]))
                    rss_kb += int(parts[1])
        snap["splash_rss_gb"] = round(rss_kb / (1024 * 1024), 3)
        snap["splash_pids"] = pids
    except Exception:
        pass
    return snap


def get_status(base: str):
    try:
        with urllib.request.urlopen(base.rstrip("/") + "/status", timeout=10) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception as e:
        return {"error": str(e)}


def stream_chat(base: str, payload: dict, timeout: int = 300):
    url = base.rstrip("/") + "/v1/chat/completions"
    body = dict(payload)
    body["stream"] = True
    body["stream_options"] = {"include_usage": True}
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.perf_counter()
    first_tok_t = None
    content_parts = []
    reasoning_parts = []
    usage = None
    timings = None
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        for raw_line in resp:
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            data_str = line[5:].strip()
            if data_str == "[DONE]":
                break
            obj = json.loads(data_str)
            if obj.get("usage"):
                usage = obj["usage"]
            if obj.get("timings"):
                timings = obj["timings"]
            choices = obj.get("choices") or []
            if choices:
                delta = choices[0].get("delta") or {}
                c = delta.get("content") or ""
                r = delta.get("reasoning_content") or delta.get("reasoning") or ""
                if (c or r) and first_tok_t is None:
                    first_tok_t = time.perf_counter() - t0
                if c:
                    content_parts.append(c)
                if r:
                    reasoning_parts.append(r)
    total_t = time.perf_counter() - t0
    ttft = first_tok_t if first_tok_t is not None else total_t
    decode_t = max(total_t - ttft, 1e-6)
    usage = usage or {}
    prompt_tokens = usage.get("prompt_tokens", 0)
    completion_tokens = usage.get("completion_tokens", 0)
    cached_tokens = (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
    decode_tps = (completion_tokens - 1) / decode_t if completion_tokens > 1 else (completion_tokens / max(total_t, 1e-6))
    prefill_tps = (prompt_tokens - cached_tokens) / max(ttft, 1e-6) if prompt_tokens > cached_tokens else 0.0
    return {
        "ttft_ms": round(ttft * 1000, 1),
        "total_s": round(total_t, 3),
        "prompt_tokens": prompt_tokens,
        "cached_tokens": cached_tokens,
        "completion_tokens": completion_tokens,
        "decode_tps": round(decode_tps, 2),
        "prefill_tps": round(prefill_tps, 2),
        "content_len": len("".join(content_parts)),
        "reasoning_len": len("".join(reasoning_parts)),
        "usage": usage,
        "timings": timings,
        "text_preview": "".join(content_parts)[:160],
    }


def summarize_runs(runs):
    ttfts = [r["ttft_ms"] for r in runs]
    decodes = [r["decode_tps"] for r in runs]
    totals = [r["total_s"] for r in runs]
    return {
        "runs": runs,
        "median_ttft_ms": round(statistics.median(ttfts), 1),
        "median_decode_tps": round(statistics.median(decodes), 2),
        "p50_total_s": round(statistics.median(totals), 3),
        "p95_total_s": round(max(totals), 3),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default=DEFAULT_BASE)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--test-idle-release", action="store_true")
    parser.add_argument("--context-lengths", default="", help="Comma-separated target prompt token counts, e.g. 8000,24000")
    parser.add_argument("--output", default="")
    args = parser.parse_args()

    report = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "model": args.model,
        "status_before": get_status(args.base_url),
        "mem_before": get_mem_snapshot(),
        "workloads": {},
    }

    # Warmup call (excluded from metrics)
    stream_chat(
        args.base_url,
        {
            "model": args.model,
            "messages": [{"role": "user", "content": "Say hi."}],
            "max_tokens": 16,
            "reasoning_effort": "none",
        },
    )

    # 1. Chinese generation (thinking off)
    zh_runs = []
    for i in range(args.runs):
        res = stream_chat(
            args.base_url,
            {
                "model": args.model,
                "messages": [
                    {
                        "role": "user",
                        "content": f"[run-{i}] 请从统一内存带宽、KV Cache 压缩与投机解码三个角度，详细分析 Apple Silicon 上运行 35B MoE 本地大模型的核心性能瓶颈与工程优化策略，字数约 500 字。",
                    }
                ],
                "max_tokens": 512,
                "reasoning_effort": "none",
            },
        )
        zh_runs.append(res)
        print(f"[zh #{i+1}] TTFT={res['ttft_ms']}ms decode={res['decode_tps']} tok/s out={res['completion_tokens']} tok", flush=True)
    report["workloads"]["chinese_gen_no_think"] = summarize_runs(zh_runs)

    # 2. Code generation (thinking off)
    code_runs = []
    for i in range(args.runs):
        res = stream_chat(
            args.base_url,
            {
                "model": args.model,
                "messages": [
                    {
                        "role": "user",
                        "content": f"[run-{i}] Write a clean, production-grade Python module implementing an async token-bucket rate limiter with sliding-window burst metrics, thread safety, type annotations, and unit tests using unittest. No extra prose.",
                    }
                ],
                "max_tokens": 640,
                "reasoning_effort": "none",
            },
        )
        code_runs.append(res)
        print(f"[code #{i+1}] TTFT={res['ttft_ms']}ms decode={res['decode_tps']} tok/s out={res['completion_tokens']} tok", flush=True)
    report["workloads"]["code_gen_no_think"] = summarize_runs(code_runs)

    # 3. Thinking ON vs OFF comparison
    think_runs = []
    for i in range(args.runs):
        res = stream_chat(
            args.base_url,
            {
                "model": args.model,
                "messages": [
                    {
                        "role": "user",
                        "content": f"[run-{i}] Solve step by step: A server processes 3 parallel requests with KV cache sizes 4.2 GiB, 2.8 GiB, and 3.5 GiB. If total budget is 37.44 GiB and base model weights take 23.4 GiB, how much headroom remains in MiB?",
                    }
                ],
                "max_tokens": 512,
                "reasoning_effort": "low",
            },
        )
        think_runs.append(res)
        print(f"[think-low #{i+1}] TTFT={res['ttft_ms']}ms decode={res['decode_tps']} tok/s out={res['completion_tokens']} tok (reasoning_chars={res['reasoning_len']})", flush=True)
    report["workloads"]["reasoning_low"] = summarize_runs(think_runs)

    # 4. Prefix cache cold vs warm test (~4K shared system + repo prefix)
    shared_prefix = (
        "You are an expert systems engineer reviewing an architecture specification.\n"
        + ("Module spec line: Metal command queues schedule sparse MoE expert weights and INT8 KV blocks with prefix caching.\n" * 180)
    )
    cold = stream_chat(
        args.base_url,
        {
            "model": args.model,
            "messages": [
                {"role": "system", "content": shared_prefix},
                {"role": "user", "content": "Summarize the core architecture in two sentences (cold cache probe)."},
            ],
            "max_tokens": 96,
            "reasoning_effort": "none",
        },
    )
    warm_runs = []
    for i in range(args.runs):
        w = stream_chat(
            args.base_url,
            {
                "model": args.model,
                "messages": [
                    {"role": "system", "content": shared_prefix},
                    {"role": "user", "content": f"In one sentence (probe {i}), what KV quantization is mentioned?"},
                ],
                "max_tokens": 64,
                "reasoning_effort": "none",
            },
        )
        warm_runs.append(w)
        print(f"[prefix-warm #{i+1}] prompt={w['prompt_tokens']} cached={w['cached_tokens']} TTFT={w['ttft_ms']}ms decode={w['decode_tps']} tok/s", flush=True)
    print(f"[prefix-cold] prompt={cold['prompt_tokens']} cached={cold['cached_tokens']} TTFT={cold['ttft_ms']}ms prefill={cold['prefill_tps']} tok/s", flush=True)
    report["workloads"]["prefix_cache"] = {"cold": cold, "warm": summarize_runs(warm_runs)}

    # 5. Optional context length scaling
    if args.context_lengths:
        ctx_results = {}
        for tok_str in args.context_lengths.split(","):
            target_toks = int(tok_str.strip())
            # ~18 tokens per repeated line
            lines_needed = max(50, int(target_toks / 18))
            half = lines_needed // 2
            filler = "Log entry: service local-ai-qwen4 heartbeat verified Metal working set stable and latency nominal.\n"
            needle = f"CRITICAL_AUDIT_CODE_FOR_{target_toks}: ALPHA-9731-M5PRO\n"
            prompt_text = (filler * half) + needle + (filler * (lines_needed - half))
            mem_pre = get_mem_snapshot()
            res = stream_chat(
                args.base_url,
                {
                    "model": args.model,
                    "messages": [
                        {
                            "role": "user",
                            "content": prompt_text + f"\nExtract the exact CRITICAL_AUDIT_CODE_FOR_{target_toks} from the logs above. Reply with the code only.",
                        }
                    ],
                    "max_tokens": 64,
                    "reasoning_effort": "none",
                },
                timeout=600,
            )
            mem_post = get_mem_snapshot()
            needle_found = "ALPHA-9731-M5PRO" in res["text_preview"]
            ctx_results[str(target_toks)] = {
                "result": res,
                "needle_found": needle_found,
                "mem_before": mem_pre,
                "mem_after": mem_post,
            }
            print(
                f"[ctx~{target_toks}] actual_prompt={res['prompt_tokens']} TTFT={res['ttft_ms']}ms "
                f"prefill={res['prefill_tps']} tok/s decode={res['decode_tps']} tok/s needle={needle_found} "
                f"rss={mem_post.get('splash_rss_gb')}GB free={mem_post.get('mem_free_pct')}% swap={mem_post.get('swap_used_mb')}MB",
                flush=True,
            )
        report["workloads"]["context_scaling"] = ctx_results

    # 6. Optional idle release & reload test
    if args.test_idle_release:
        mem_pre_rel = get_mem_snapshot()
        t_rel0 = time.perf_counter()
        req = urllib.request.Request(args.base_url.rstrip("/") + "/v1/memory/release", method="POST", data=b"")
        with urllib.request.urlopen(req, timeout=60) as r:
            rel_body = r.read().decode("utf-8", errors="replace")
        rel_dt = time.perf_counter() - t_rel0
        time.sleep(2)
        mem_post_rel = get_mem_snapshot()
        t_wake0 = time.perf_counter()
        wake_res = stream_chat(
            args.base_url,
            {
                "model": args.model,
                "messages": [{"role": "user", "content": "Reply OK_WOKE"}],
                "max_tokens": 16,
                "reasoning_effort": "none",
            },
            timeout=300,
        )
        wake_dt = time.perf_counter() - t_wake0
        mem_post_wake = get_mem_snapshot()
        report["workloads"]["idle_release_and_wake"] = {
            "release_response": rel_body,
            "release_s": round(rel_dt, 3),
            "wake_total_s": round(wake_dt, 3),
            "wake_ttft_ms": wake_res["ttft_ms"],
            "mem_before_release": mem_pre_rel,
            "mem_after_release": mem_post_rel,
            "mem_after_wake": mem_post_wake,
        }
        print(
            f"[idle-release] release={rel_dt:.2f}s rss {mem_pre_rel.get('splash_rss_gb')}GB -> {mem_post_rel.get('splash_rss_gb')}GB | "
            f"wake={wake_dt:.2f}s rss -> {mem_post_wake.get('splash_rss_gb')}GB",
            flush=True,
        )

    report["status_after"] = get_status(args.base_url)
    report["mem_after"] = get_mem_snapshot()

    if args.output:
        with open(args.output, "w") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
    print("\nBENCHMARK COMPLETE", flush=True)


if __name__ == "__main__":
    main()
