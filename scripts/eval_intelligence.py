#!/usr/bin/env python3
"""
Repeatable 13-domain intelligence evaluation suite for Local Qwen4 (GOAL.md 14.2).
Executes real code tests (Python via python3, SQL via sqlite3), strict JSON validation,
synthetic UI screenshot vision check, multi-turn tool calling, and long-context extraction.
"""

import argparse
import base64
import io
import json
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request

DEFAULT_BASE = "http://127.0.0.1:8000"
DEFAULT_MODEL = "qwen4-35b-a3b-local"


def chat(base: str, model: str, messages: list, max_tokens: int = 768, reasoning_effort: str = "none",
         tools: list = None, response_format: dict = None, temperature: float = 0.2, timeout: int = 240):
    payload = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "reasoning_effort": reasoning_effort,
    }
    if tools is not None:
        payload["tools"] = tools
    if response_format is not None:
        payload["response_format"] = response_format
    req = urllib.request.Request(
        base.rstrip("/") + "/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    dt = time.perf_counter() - t0
    msg = data["choices"][0]["message"]
    usage = data.get("usage") or {}
    return {
        "content": (msg.get("content") or "").strip(),
        "reasoning": (msg.get("reasoning_content") or msg.get("reasoning") or "").strip(),
        "tool_calls": msg.get("tool_calls") or [],
        "raw_message": msg,
        "completion_tokens": usage.get("completion_tokens", 0),
        "prompt_tokens": usage.get("prompt_tokens", 0),
        "elapsed_s": round(dt, 3),
    }


def extract_code_block(text: str, lang: str = "") -> str:
    m = re.search(rf"```{lang}\s*\n(.*?)```", text, re.S | re.I)
    if m:
        return m.group(1).strip()
    m = re.search(r"```\s*\n(.*?)```", text, re.S)
    if m:
        return m.group(1).strip()
    return text.strip()


def make_architecture_png_b64() -> str:
    from pathlib import Path
    fixture = Path(__file__).resolve().parent / "fixtures" / "test_architecture.png"
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        if fixture.exists():
            return base64.b64encode(fixture.read_bytes()).decode("ascii")
        raise RuntimeError(f"Pillow not installed and fixture missing: {fixture}")
    img = Image.new("RGB", (720, 320), (18, 22, 30))
    d = ImageDraw.Draw(img)
    d.text((20, 18), "SYSTEM ARCHITECTURE DIAGRAM (REV 3.2)", fill=(255, 255, 255))
    boxes = [
        (30, 80, 190, 180, (40, 100, 190), "INGESTION\nPORT: 8081\nTLS: ON"),
        (270, 80, 450, 180, (40, 140, 80), "QUEUE BROKER\nTOPIC: orders.v2\nPARTITIONS: 12"),
        (530, 80, 690, 180, (170, 60, 50), "WORKER POOL\nREPLICAS: 6\nMAX_MEM: 4GB"),
    ]
    for x1, y1, x2, y2, col, txt in boxes:
        d.rectangle([x1, y1, x2, y2], fill=col, outline=(255, 255, 255), width=2)
        d.multiline_text((x1 + 12, y1 + 22), txt, fill=(255, 255, 255), spacing=8)
    d.line([(190, 130), (270, 130)], fill=(255, 220, 100), width=4)
    d.line([(450, 130), (530, 130)], fill=(255, 220, 100), width=4)
    d.text((30, 230), "BOTTLENECK NOTE: WORKER POOL SATURATED AT 94% CPU", fill=(255, 190, 120))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default=DEFAULT_BASE)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--output", default="")
    args = parser.parse_args()

    cases = []

    def add_case(domain, passed, res, note):
        status = "PASS" if passed else "FAIL"
        print(f"[{status}] {domain:28s} | {res['elapsed_s']:6.2f}s | {res['completion_tokens']:4d} tok | {note}", flush=True)
        cases.append({
            "domain": domain,
            "passed": passed,
            "elapsed_s": res["elapsed_s"],
            "prompt_tokens": res["prompt_tokens"],
            "completion_tokens": res["completion_tokens"],
            "note": note,
            "preview": res["content"][:240],
        })

    # 1. Math & Logic Reasoning (with thinking low)
    r = chat(
        args.base_url, args.model,
        [{"role": "user", "content": "A train leaves Station A at 08:15 traveling at 90 km/h. Another train leaves Station B (420 km away) at 09:00 traveling toward Station A at 120 km/h. At what exact time (HH:MM) do they meet? Give the final time clearly."}],
        max_tokens=768, reasoning_effort="low",
    )
    # 08:15 to 09:00 = 0.75h -> Train A covers 67.5 km. Remaining = 352.5 km. Combined speed = 210 km/h.
    # 352.5 / 210 = 1.67857h = 1h 40m 42.86s -> 10:40 (or 10:40:43 / 10:41)
    ok = ("10:40" in r["content"] or "10:41" in r["content"])
    add_case("math_logic", ok, r, "Expected ~10:40:43 (10:40/10:41)")

    # 2. Chinese Comprehension
    r = chat(
        args.base_url, args.model,
        [{"role": "user", "content": "阅读以下条款并回答问题：'甲方应在验收通过后 15 个工作日内支付合同总额的 80%，剩余 20% 作为质保金，在质保期满 12 个月且无未决重大故障后 10 个工作日内无息退还；若甲方逾期付款，每逾期一日按未付金额的万分之三支付违约金。' 问题：合同总额 100 万元，验收通过后甲方应先付多少万元？若逾期 10 日，违约金是多少元？直接给出清晰数字和结论。"}],
        max_tokens=384,
    )
    ok = ("80" in r["content"]) and ("2400" in r["content"] or "2,400" in r["content"])
    add_case("chinese_comprehension", ok, r, "Expected 80万 & 2400元")

    # 3. English Comprehension
    r = chat(
        args.base_url, args.model,
        [{"role": "user", "content": "Read: 'Unlike DRAM-bound dense decoding, Mixture-of-Experts activates only 3B of 35B weights per token, making KV-cache bandwidth and speculative acceptance length the primary limiters at long context.' In two concise bullet points, state (1) why MoE reduces per-token weight reads and (2) the two long-context limiters named."}],
        max_tokens=256,
    )
    low = r["content"].lower()
    ok = ("3b" in low) and ("kv" in low) and ("acceptance" in low or "speculative" in low)
    add_case("english_comprehension", ok, r, "Checked 3B + KV + speculative acceptance")

    # 4. Python Code Generation (REAL execution!)
    r = chat(
        args.base_url, args.model,
        [{"role": "user", "content": "Write a Python function `merge_intervals_with_weight(intervals)` where each interval is `(start, end, weight)` with `start <= end`. Merge overlapping or touching intervals `[start, end]`, summing their weights, and return the sorted list of merged `(start, end, total_weight)` tuples. Output only valid Python code inside ```python```."}],
        max_tokens=512,
    )
    code = extract_code_block(r["content"], "python")
    py_test = code + """
assert merge_intervals_with_weight([]) == []
assert merge_intervals_with_weight([(1, 3, 2), (3, 5, 4), (7, 9, 1)]) == [(1, 5, 6), (7, 9, 1)]
assert merge_intervals_with_weight([(5, 8, 10), (1, 6, 3), (2, 4, 2)]) == [(1, 8, 15)]
print("PY_TESTS_OK")
"""
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as tf:
        tf.write(py_test)
        tf_path = tf.name
    proc = subprocess.run([sys.executable, tf_path], capture_output=True, text=True, timeout=15)
    ok = proc.returncode == 0 and "PY_TESTS_OK" in proc.stdout
    add_case("python_codegen_exec", ok, r, f"exit={proc.returncode} {proc.stderr.strip()[:100]}")

    # 5. Java Backend Development
    r = chat(
        args.base_url, args.model,
        [{"role": "user", "content": "Write a thread-safe Java 21 Spring Boot `@Service` class `IdempotencyService` using `ConcurrentHashMap` and TTL expiration (`Instant`) that implements `boolean tryAcquire(String key, Duration ttl)` and `void release(String key)`. Include clean imports and code only."}],
        max_tokens=640,
    )
    jcode = extract_code_block(r["content"], "java")
    ok = all(tok in jcode for tok in ["@Service", "class IdempotencyService", "ConcurrentHashMap", "tryAcquire", "Duration", "Instant"])
    add_case("java_backend", ok, r, "Checked Spring @Service, ConcurrentHashMap, TTL, Instant")

    # 6. SwiftUI Code Generation
    r = chat(
        args.base_url, args.model,
        [{"role": "user", "content": "Write a SwiftUI macOS `View` named `LocalModelStatusView` using `@Observable` view model (`ModelStatusStore`) showing model name, decode speed in tok/s, memory usage progress bar (`ProgressView`), and a Restart button. Output Swift code only."}],
        max_tokens=640,
    )
    scode = extract_code_block(r["content"], "swift")
    ok = all(tok in scode for tok in ["import SwiftUI", "@Observable", "ModelStatusStore", "LocalModelStatusView", "ProgressView", "Button"])
    add_case("swiftui_codegen", ok, r, "Checked SwiftUI + @Observable + ProgressView + Button")

    # 7. SQL Writing & Optimization (REAL sqlite3 execution!)
    r = chat(
        args.base_url, args.model,
        [{"role": "user", "content": "Given SQLite table `orders(id INT, customer_id INT, amount REAL, status TEXT, created_at TEXT)`, write a single SQL SELECT query returning the top 2 customers by total `amount` for `status = 'PAID'` orders, with columns `customer_id`, `total_amount`, `order_count`, ordered by `total_amount` DESC. Output ONLY the SQL query inside ```sql```."}],
        max_tokens=256,
    )
    sql = extract_code_block(r["content"], "sql")
    sql_ok = False
    sql_note = ""
    try:
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE orders(id INT, customer_id INT, amount REAL, status TEXT, created_at TEXT)")
        conn.executemany(
            "INSERT INTO orders VALUES (?,?,?,?,?)",
            [
                (1, 101, 50.0, "PAID", "2026-01-01"),
                (2, 101, 75.0, "PAID", "2026-01-02"),
                (3, 102, 200.0, "CANCELLED", "2026-01-02"),
                (4, 103, 180.0, "PAID", "2026-01-03"),
                (5, 104, 90.0, "PAID", "2026-01-04"),
            ],
        )
        rows = conn.execute(sql).fetchall()
        sql_ok = len(rows) == 2 and rows[0][0] == 103 and abs(rows[0][1] - 180.0) < 1e-6 and rows[1][0] == 101 and abs(rows[1][1] - 125.0) < 1e-6
        sql_note = f"rows={rows}"
    except Exception as e:
        sql_note = f"sqlite err: {e}"
    add_case("sql_exec_sqlite", sql_ok, r, sql_note)

    # 8. JSON Structured Output
    r = chat(
        args.base_url, args.model,
        [{"role": "user", "content": "Extract structured deployment config: service name 'qwen4-local', port 8000, host '127.0.0.1', speculative true."}],
        max_tokens=192,
        response_format={
            "type": "json_schema",
            "json_schema": {
                "name": "deploy_cfg",
                "strict": True,
                "schema": {
                    "type": "object",
                    "properties": {
                        "service": {"type": "string"},
                        "port": {"type": "integer"},
                        "host": {"type": "string"},
                        "speculative": {"type": "boolean"},
                    },
                    "required": ["service", "port", "host", "speculative"],
                    "additionalProperties": False,
                },
            },
        },
    )
    ok = False
    note = ""
    try:
        obj = json.loads(r["content"])
        ok = obj == {"service": "qwen4-local", "port": 8000, "host": "127.0.0.1", "speculative": True}
        note = f"parsed={obj}"
    except Exception as e:
        note = str(e)
    add_case("json_structured", ok, r, note)

    # 9. Technical Document Analysis
    r = chat(
        args.base_url, args.model,
        [{"role": "user", "content": "分析以下变更说明并指出最大的线上风险与缓解措施：'v2.4 将 Redis 分布式锁过期时间从 30s 缩短到 3s，同时移除看门狗续期线程以降低 CPU 占用，且未在数据库层增加乐观锁版本号校验。'"}],
        max_tokens=384,
    )
    ok = any(k in r["content"] for k in ["过期", "并发", "重入", "覆盖", "数据不一致", "超卖", "锁"]) and any(k in r["content"] for k in ["乐观锁", "版本", "续期", "幂等", "fencing"])
    add_case("tech_doc_analysis", ok, r, "Identified lock expiry race & DB fencing/optimistic lock mitigation")

    # 10. Product Requirement Analysis
    r = chat(
        args.base_url, args.model,
        [{"role": "user", "content": "针对'开发者个人本地 AI 基础设施工作台'，输出精炼的 PRD 摘要，必须包含：核心用户痛点、MVP 功能范围（3 条）、以及非功能性指标（内存/延迟/安全各 1 条）。"}],
        max_tokens=512,
    )
    ok = all(k in r["content"] for k in ["内存", "延迟", "安全"]) and len(r["content"]) > 150
    add_case("product_req_analysis", ok, r, "Checked PRD structure & NFR coverage")

    # 11. Image & UI Architecture Understanding
    img_b64 = make_architecture_png_b64()
    r = chat(
        args.base_url, args.model,
        [{
            "role": "user",
            "content": [
                {"type": "text", "text": "Inspect this architecture diagram and state: (1) Queue Broker topic name and partition count, (2) Worker Pool replica count, and (3) the bottleneck CPU percentage noted at the bottom."},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_b64}"}},
            ],
        }],
        max_tokens=256,
    )
    ok = ("orders.v2" in r["content"]) and ("12" in r["content"]) and ("6" in r["content"]) and ("94%" in r["content"])
    add_case("vision_ui_diagram", ok, r, "Checked orders.v2, 12 partitions, 6 replicas, 94% CPU")

    # 12. Tool Calling (multi-turn)
    tools = [{
        "type": "function",
        "function": {
            "name": "lookup_port_service",
            "description": "Look up which local service is registered on a given TCP port.",
            "parameters": {
                "type": "object",
                "properties": {"port": {"type": "integer"}},
                "required": ["port"],
            },
        },
    }]
    msgs = [{"role": "user", "content": "Check what service is running on port 8000 using lookup_port_service."}]
    r1 = chat(args.base_url, args.model, msgs, max_tokens=192, tools=tools)
    ok = False
    note = "no tool call"
    if r1["tool_calls"]:
        tc = r1["tool_calls"][0]
        msgs.append(r1["raw_message"])
        msgs.append({"role": "tool", "tool_call_id": tc["id"], "content": '{"service": "Splash Qwen4-35B-A3B", "status": "healthy"}'})
        r2 = chat(args.base_url, args.model, msgs, max_tokens=192, tools=tools)
        ok = "Splash" in r2["content"] and "healthy" in r2["content"].lower()
        r1["elapsed_s"] = round(r1["elapsed_s"] + r2["elapsed_s"], 3)
        r1["completion_tokens"] += r2["completion_tokens"]
        r1["content"] = r2["content"]
        note = f"called {tc['function']['name']}({tc['function']['arguments']})"
    add_case("tool_calling_multiturn", ok, r1, note)

    # 13. Long Context Extraction (~16K tokens)
    filler = "Telemetry record: host=mbp-m5pro subsystem=metal status=nominal queue_depth=1 thermal_state=cool.\n"
    needle = "SECRET_DEPLOYMENT_DIGEST_2026: ZETA-8842-QWEN4\n"
    long_doc = (filler * 450) + needle + (filler * 450)
    r = chat(
        args.base_url, args.model,
        [{"role": "user", "content": long_doc + "\nWhat is the exact value of SECRET_DEPLOYMENT_DIGEST_2026 in the telemetry log above? Reply with the value only."}],
        max_tokens=64,
    )
    ok = "ZETA-8842-QWEN4" in r["content"]
    add_case("long_context_extraction", ok, r, f"prompt_tokens={r['prompt_tokens']} expected ZETA-8842-QWEN4")

    passed = sum(1 for c in cases if c["passed"])
    summary = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "model": args.model,
        "passed": passed,
        "total": len(cases),
        "accuracy_pct": round(100.0 * passed / len(cases), 1),
        "cases": cases,
    }
    if args.output:
        with open(args.output, "w") as f:
            json.dump(summary, f, indent=2, ensure_ascii=False)
    print(f"\nINTELLIGENCE EVAL: {passed}/{len(cases)} ({summary['accuracy_pct']}%)", flush=True)
    sys.exit(0 if passed == len(cases) else 1)


if __name__ == "__main__":
    main()
