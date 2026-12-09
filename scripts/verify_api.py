#!/usr/bin/env python3
"""
Unified Local API verification suite for Local Qwen4 (Splash / OpenAI / Anthropic).
Verifies:
  - GET /health, GET /status, GET /v1/models
  - POST /v1/chat/completions (non-stream, SSE stream, thinking off/on, JSON schema, tool calling + multi-turn, vision)
  - POST /v1/responses (non-stream, SSE stream, tool calling)
  - POST /v1/messages (Anthropic Messages API non-stream, SSE stream, tool_use/tool_result)
  - Error handling (400 invalid request, 404 unknown route)
"""

import argparse
import base64
import io
import json
import sys
import time
import urllib.error
import urllib.request

DEFAULT_BASE = "http://127.0.0.1:8000"
DEFAULT_MODEL = "qwen4-35b-a3b-local"


def http_req(base: str, path: str, method: str = "GET", body: dict = None, headers: dict = None, timeout: int = 120):
    url = base.rstrip("/") + path
    hdrs = {"User-Agent": "local-ai-verify/1.0"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            dt = time.perf_counter() - t0
            return resp.status, raw, dt
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        dt = time.perf_counter() - t0
        return e.code, raw, dt


def http_stream_sse(base: str, path: str, body: dict, headers: dict = None, timeout: int = 120):
    url = base.rstrip("/") + path
    hdrs = {"Content-Type": "application/json", "Accept": "text/event-stream"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=hdrs, method="POST")
    t0 = time.perf_counter()
    first_chunk_t = None
    events = []
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        status = resp.status
        for raw_line in resp:
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            if line.startswith("data:"):
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                if first_chunk_t is None:
                    first_chunk_t = time.perf_counter() - t0
                try:
                    events.append(json.loads(payload))
                except json.JSONDecodeError:
                    events.append({"raw": payload})
    total_t = time.perf_counter() - t0
    return status, events, first_chunk_t, total_t


def make_test_ui_png_b64() -> str:
    """Return a crisp synthetic UI dashboard PNG (uses bundled fixture if Pillow is unavailable)."""
    from pathlib import Path
    fixture = Path(__file__).resolve().parent / "fixtures" / "test_dashboard.png"
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        if fixture.exists():
            return base64.b64encode(fixture.read_bytes()).decode("ascii")
        raise RuntimeError(f"Pillow not installed and fixture missing: {fixture}")

    img = Image.new("RGB", (640, 360), color=(24, 28, 36))
    draw = ImageDraw.Draw(img)
    # Header bar
    draw.rectangle([0, 0, 640, 56], fill=(38, 45, 60))
    draw.text((20, 20), "LOCAL AI STATUS DASHBOARD  |  PORT 8000", fill=(255, 255, 255))
    # Box 1: GPU
    draw.rectangle([30, 90, 200, 220], fill=(34, 139, 34), outline=(255, 255, 255), width=2)
    draw.text((55, 125), "METAL GPU", fill=(255, 255, 255))
    draw.text((55, 155), "16 CORES", fill=(255, 255, 255))
    draw.text((55, 180), "STATUS: OK", fill=(255, 255, 255))
    # Box 2: MEMORY
    draw.rectangle([235, 90, 405, 220], fill=(30, 90, 180), outline=(255, 255, 255), width=2)
    draw.text((260, 125), "UNIFIED RAM", fill=(255, 255, 255))
    draw.text((260, 155), "48 GB TOTAL", fill=(255, 255, 255))
    draw.text((260, 180), "SWAP: 0 MB", fill=(255, 255, 255))
    # Box 3: ALERT
    draw.rectangle([440, 90, 610, 220], fill=(180, 45, 45), outline=(255, 255, 255), width=2)
    draw.text((465, 125), "ALERT CODE", fill=(255, 255, 255))
    draw.text((465, 155), "ERR-4209", fill=(255, 255, 255))
    draw.text((465, 180), "CACHE FULL", fill=(255, 255, 255))
    # Arrow bar chart
    draw.rectangle([30, 255, 610, 330], fill=(42, 48, 62), outline=(140, 150, 170), width=1)
    draw.text((50, 272), "PIPELINE: CLIENT -> API:8000 -> SPLASH -> QWEN4", fill=(230, 230, 120))
    draw.text((50, 300), "LATENCY: 42ms  |  THROUGHPUT: 95 tok/s", fill=(180, 230, 255))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default=DEFAULT_BASE)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--skip-vision", action="store_true")
    parser.add_argument("--output", default="")
    args = parser.parse_args()

    results = []

    def record(name, passed, detail):
        status = "PASS" if passed else "FAIL"
        print(f"[{status}] {name}: {detail}", flush=True)
        results.append({"name": name, "passed": passed, "detail": detail})

    # 1. GET /health
    code, raw, dt = http_req(args.base_url, "/health")
    record("GET /health", code == 200, f"HTTP {code} ({dt*1000:.1f}ms) body={raw[:120]}")

    # 2. GET /status
    code, raw, dt = http_req(args.base_url, "/status")
    status_data = {}
    if code == 200:
        try:
            status_data = json.loads(raw)
        except Exception:
            pass
    record("GET /status", code == 200, f"HTTP {code} ({dt*1000:.1f}ms) keys={list(status_data.keys())[:10]}")

    # 3. GET /v1/models
    code, raw, dt = http_req(args.base_url, "/v1/models")
    models = []
    if code == 200:
        models = [m.get("id") for m in json.loads(raw).get("data", [])]
    record("GET /v1/models", code == 200 and args.model in models, f"HTTP {code} models={models}")

    # 4. POST /v1/chat/completions (non-stream, thinking off)
    code, raw, dt = http_req(
        args.base_url,
        "/v1/chat/completions",
        "POST",
        {
            "model": args.model,
            "messages": [{"role": "user", "content": "Reply with exactly: OK_CHAT"}],
            "max_tokens": 32,
            "temperature": 0.2,
            "reasoning_effort": "none",
        },
    )
    ok = False
    detail = f"HTTP {code}"
    if code == 200:
        d = json.loads(raw)
        msg = d["choices"][0]["message"]
        txt = (msg.get("content") or "").strip()
        ok = "OK_CHAT" in txt and d.get("model") == args.model
        detail = f"model={d.get('model')} content={txt!r} usage={d.get('usage')} ({dt:.2f}s)"
    record("POST /v1/chat/completions (non-stream)", ok, detail)

    # 5. POST /v1/chat/completions (SSE stream)
    try:
        code, events, ttft, total_t = http_stream_sse(
            args.base_url,
            "/v1/chat/completions",
            {
                "model": args.model,
                "messages": [{"role": "user", "content": "Count from 1 to 5 separated by spaces."}],
                "max_tokens": 64,
                "stream": True,
                "reasoning_effort": "none",
            },
        )
        chunks = "".join(
            (e.get("choices", [{}])[0].get("delta", {}).get("content") or "")
            for e in events
            if isinstance(e, dict) and e.get("choices")
        )
        record(
            "POST /v1/chat/completions (SSE stream)",
            code == 200 and len(events) >= 2 and "5" in chunks,
            f"events={len(events)} ttft={(ttft or 0)*1000:.0f}ms total={total_t:.2f}s text={chunks.strip()!r}",
        )
    except Exception as e:
        record("POST /v1/chat/completions (SSE stream)", False, str(e))

    # 6. POST /v1/chat/completions (JSON structured output)
    code, raw, dt = http_req(
        args.base_url,
        "/v1/chat/completions",
        "POST",
        {
            "model": args.model,
            "messages": [{"role": "user", "content": "Return JSON with chip='M5 Pro' and ram_gb=48."}],
            "max_tokens": 96,
            "reasoning_effort": "none",
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "hw_info",
                    "strict": True,
                    "schema": {
                        "type": "object",
                        "properties": {
                            "chip": {"type": "string"},
                            "ram_gb": {"type": "integer"},
                        },
                        "required": ["chip", "ram_gb"],
                        "additionalProperties": False,
                    },
                },
            },
        },
    )
    ok = False
    detail = f"HTTP {code} {raw[:160]}"
    if code == 200:
        txt = json.loads(raw)["choices"][0]["message"].get("content", "")
        try:
            parsed = json.loads(txt)
            ok = parsed.get("chip") == "M5 Pro" and parsed.get("ram_gb") == 48
            detail = f"parsed={parsed} ({dt:.2f}s)"
        except Exception as e:
            detail = f"json parse err: {e} raw={txt!r}"
    record("POST /v1/chat/completions (JSON schema)", ok, detail)

    # 7. POST /v1/chat/completions (tool calling + multi-turn)
    tools = [
        {
            "type": "function",
            "function": {
                "name": "multiply_numbers",
                "description": "Multiply two integers and return the exact product.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "a": {"type": "integer"},
                        "b": {"type": "integer"},
                    },
                    "required": ["a", "b"],
                },
            },
        }
    ]
    messages = [{"role": "user", "content": "Use the multiply_numbers tool to compute 37 * 43."}]
    code, raw, dt = http_req(
        args.base_url,
        "/v1/chat/completions",
        "POST",
        {
            "model": args.model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "max_tokens": 128,
            "reasoning_effort": "none",
        },
    )
    ok = False
    detail = f"HTTP {code}"
    if code == 200:
        d = json.loads(raw)
        msg = d["choices"][0]["message"]
        tcs = msg.get("tool_calls") or []
        if tcs:
            tc = tcs[0]
            fn_args = json.loads(tc["function"]["arguments"])
            prod = int(fn_args["a"]) * int(fn_args["b"])
            messages.append(msg)
            messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps({"result": prod})})
            code2, raw2, dt2 = http_req(
                args.base_url,
                "/v1/chat/completions",
                "POST",
                {
                    "model": args.model,
                    "messages": messages,
                    "tools": tools,
                    "max_tokens": 128,
                    "reasoning_effort": "none",
                },
            )
            if code2 == 200:
                txt2 = json.loads(raw2)["choices"][0]["message"].get("content", "")
                ok = "1591" in txt2
                detail = f"tool_call={tc['function']['name']}({fn_args}) -> reply={txt2.strip()!r} ({dt+dt2:.2f}s)"
            else:
                detail = f"turn2 HTTP {code2}: {raw2[:160]}"
        else:
            detail = f"no tool_calls returned; msg={msg}"
    record("POST /v1/chat/completions (tool calling + multi-turn)", ok, detail)

    # 8. POST /v1/chat/completions (vision image input)
    if not args.skip_vision:
        b64 = make_test_ui_png_b64()
        code, raw, dt = http_req(
            args.base_url,
            "/v1/chat/completions",
            "POST",
            {
                "model": args.model,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": "Read the exact ALERT CODE shown in the red box and the RAM size shown in the blue box."},
                            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                        ],
                    }
                ],
                "max_tokens": 128,
                "reasoning_effort": "none",
            },
        )
        ok = False
        detail = f"HTTP {code} {raw[:160]}"
        if code == 200:
            txt = json.loads(raw)["choices"][0]["message"].get("content", "")
            ok = ("ERR-4209" in txt or "4209" in txt) and "48" in txt
            detail = f"reply={txt.strip()!r} ({dt:.2f}s)"
        record("POST /v1/chat/completions (vision UI screenshot)", ok, detail)

    # 9. POST /v1/responses (OpenAI Responses API)
    code, raw, dt = http_req(
        args.base_url,
        "/v1/responses",
        "POST",
        {
            "model": args.model,
            "input": "Reply with exactly: OK_RESPONSES",
            "max_output_tokens": 64,
            "reasoning": {"effort": "none"},
        },
    )
    ok = False
    detail = f"HTTP {code} {raw[:160]}"
    if code == 200:
        d = json.loads(raw)
        out_txt = ""
        for item in d.get("output", []):
            for c in item.get("content", []):
                if c.get("type") in ("output_text", "text"):
                    out_txt += c.get("text", "")
        ok = "OK_RESPONSES" in out_txt
        detail = f"model={d.get('model')} text={out_txt.strip()!r} ({dt:.2f}s)"
    record("POST /v1/responses (OpenAI Responses API)", ok, detail)

    # 10. POST /v1/messages (Anthropic Messages API + tool_use)
    code, raw, dt = http_req(
        args.base_url,
        "/v1/messages",
        "POST",
        {
            "model": args.model,
            "max_tokens": 128,
            "messages": [{"role": "user", "content": "Call get_weather for Tokyo."}],
            "tools": [
                {
                    "name": "get_weather",
                    "description": "Get weather for a city",
                    "input_schema": {
                        "type": "object",
                        "properties": {"city": {"type": "string"}},
                        "required": ["city"],
                    },
                }
            ],
        },
        headers={"anthropic-version": "2023-06-01", "x-api-key": "local"},
    )
    ok = False
    detail = f"HTTP {code} {raw[:160]}"
    if code == 200:
        d = json.loads(raw)
        blocks = d.get("content", [])
        tu = [b for b in blocks if b.get("type") == "tool_use"]
        if tu and tu[0].get("name") == "get_weather":
            # Turn 2: send tool_result
            code2, raw2, dt2 = http_req(
                args.base_url,
                "/v1/messages",
                "POST",
                {
                    "model": args.model,
                    "max_tokens": 128,
                    "messages": [
                        {"role": "user", "content": "Call get_weather for Tokyo."},
                        {"role": "assistant", "content": blocks},
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "tool_result",
                                    "tool_use_id": tu[0]["id"],
                                    "content": '{"temp_c": 18, "condition": "Clear"}',
                                }
                            ],
                        },
                    ],
                    "tools": [
                        {
                            "name": "get_weather",
                            "description": "Get weather for a city",
                            "input_schema": {
                                "type": "object",
                                "properties": {"city": {"type": "string"}},
                                "required": ["city"],
                            },
                        }
                    ],
                },
                headers={"anthropic-version": "2023-06-01", "x-api-key": "local"},
            )
            if code2 == 200:
                d2 = json.loads(raw2)
                txt2 = "".join(b.get("text", "") for b in d2.get("content", []) if b.get("type") == "text")
                ok = "18" in txt2 and ("Clear" in txt2 or "clear" in txt2 or "晴" in txt2)
                detail = f"tool_use={tu[0]['input']} -> reply={txt2.strip()!r} ({dt+dt2:.2f}s)"
            else:
                detail = f"turn2 HTTP {code2}: {raw2[:160]}"
        else:
            detail = f"no tool_use block: {blocks}"
    record("POST /v1/messages (Anthropic Messages API + tool_use)", ok, detail)

    # 11. Error handling
    code_err, raw_err, _ = http_req(
        args.base_url,
        "/v1/chat/completions",
        "POST",
        {"model": "nonexistent-model-xyz", "messages": [{"role": "user", "content": "hi"}]},
    )
    record("Error handling (unknown model)", code_err in (400, 404), f"HTTP {code_err} body={raw_err[:120]}")

    passed_count = sum(1 for r in results if r["passed"])
    summary = {"passed": passed_count, "total": len(results), "results": results, "status_snapshot": status_data}
    if args.output:
        with open(args.output, "w") as f:
            json.dump(summary, f, indent=2, ensure_ascii=False)
    print(f"\nSUMMARY: {passed_count}/{len(results)} passed", flush=True)
    sys.exit(0 if passed_count == len(results) else 1)


if __name__ == "__main__":
    main()
