#!/usr/bin/env python3
"""
High-speed, crash-safe, resumable multi-stream Range downloader & verifier for:
  - dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF (Q4_K_M + BF16 mmproj + licenses)
  - RadixArk/Qwen4-35B-A3B-Dflash2 (DFlash2 draft safetensors + config)

Features:
  - Fixed 16 MiB chunks written via os.pwrite with JSON state tracking for exact resume
  - Concurrent Range streams (configurable --workers) with automatic retry & presigned URL refresh
  - Resolves Hugging Face redirect via macOS system proxy, downloads bulk CDN bytes via fastest route
  - Verifies exact byte size and full SHA-256 against pinned Hugging Face LFS OIDs
  - Zero duplicate cache copies on disk
"""

import argparse
import concurrent.futures
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE_DIR = Path(os.environ.get("AI_HOME", Path.home() / "AI")) / "models" / "qwen4"
CHUNK_SIZE = 16 * 1024 * 1024  # 16 MiB chunks

MANIFEST = {
    "small": [
        {
            "repo_id": "dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF",
            "revision": "0f8c3565aecedec3d233f20a5bd5ffb1f7b4fa1a",
            "filename": "LICENSE",
            "dest_dir": BASE_DIR / "dealignai-q4-k-m",
            "size": 12135,
            "sha256": None,
        },
        {
            "repo_id": "dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF",
            "revision": "0f8c3565aecedec3d233f20a5bd5ffb1f7b4fa1a",
            "filename": "LICENSE.upstream",
            "dest_dir": BASE_DIR / "dealignai-q4-k-m",
            "size": 11544,
            "sha256": None,
        },
        {
            "repo_id": "dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF",
            "revision": "0f8c3565aecedec3d233f20a5bd5ffb1f7b4fa1a",
            "filename": "README.md",
            "dest_dir": BASE_DIR / "dealignai-q4-k-m",
            "size": 29601,
            "sha256": None,
        },
        {
            "repo_id": "RadixArk/Qwen4-35B-A3B-Dflash2",
            "revision": "162f0a55c9d0649a91eaf7d4514df15f6c5c95c8",
            "filename": "config.json",
            "dest_dir": BASE_DIR / "draft" / "RadixArk-Qwen4-35B-A3B-Dflash2",
            "size": 2072,
            "sha256": None,
        },
        {
            "repo_id": "RadixArk/Qwen4-35B-A3B-Dflash2",
            "revision": "162f0a55c9d0649a91eaf7d4514df15f6c5c95c8",
            "filename": "LICENSE",
            "dest_dir": BASE_DIR / "draft" / "RadixArk-Qwen4-35B-A3B-Dflash2",
            "size": 11539,
            "sha256": None,
        },
        {
            "repo_id": "RadixArk/Qwen4-35B-A3B-Dflash2",
            "revision": "162f0a55c9d0649a91eaf7d4514df15f6c5c95c8",
            "filename": "README.md",
            "dest_dir": BASE_DIR / "draft" / "RadixArk-Qwen4-35B-A3B-Dflash2",
            "size": 3950,
            "sha256": None,
        },
        {
            "repo_id": "RadixArk/Qwen4-35B-A3B-Dflash2",
            "revision": "162f0a55c9d0649a91eaf7d4514df15f6c5c95c8",
            "filename": "model.safetensors",
            "dest_dir": BASE_DIR / "draft" / "RadixArk-Qwen4-35B-A3B-Dflash2",
            "size": 790326352,
            "sha256": "50dd263ecee4e8e8ec26c1a7c3d3b9630450305483c35cad2f4b60cb7ad3dc9d",
        },
        {
            "repo_id": "dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF",
            "revision": "0f8c3565aecedec3d233f20a5bd5ffb1f7b4fa1a",
            "filename": "mmproj-Qwen4-35B-A3B-BF16.gguf",
            "dest_dir": BASE_DIR / "vision",
            "size": 902822208,
            "sha256": "3b6819118ca85176938c9ef68422de0018379ba24db240fc05e6c36989742cbe",
        },
    ],
    "main": [
        {
            "repo_id": "dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF",
            "revision": "0f8c3565aecedec3d233f20a5bd5ffb1f7b4fa1a",
            "filename": "Qwen4-35B-A3B-Q4_K_M.gguf",
            "dest_dir": BASE_DIR / "dealignai-q4-k-m",
            "size": 37449203072,
            "sha256": "a7254fdeb94baa5f4f89c28f4c818b27c8042d0fde027da1795ff01ed7f2b42a",
        }
    ],
}


def detect_macos_proxy():
    if os.environ.get("HTTPS_PROXY"):
        return os.environ["HTTPS_PROXY"]
    try:
        out = subprocess.check_output(["scutil", "--proxy"], text=True, timeout=5)
        vals = {}
        for line in out.splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                vals[k.strip()] = v.strip()
        if vals.get("HTTPSEnable") == "1" and vals.get("HTTPSProxy") and vals.get("HTTPSPort"):
            return f"http://{vals['HTTPSProxy']}:{vals['HTTPSPort']}"
    except Exception:
        pass
    return None


def make_opener(proxy_url):
    if proxy_url:
        return urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy_url, "https": proxy_url})
        )
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def resolve_url(item, proxy_url):
    url = f"https://huggingface.co/{item['repo_id']}/resolve/{item['revision']}/{item['filename']}"
    opener = make_opener(proxy_url)
    req = urllib.request.Request(url, headers={"Range": "bytes=0-0", "User-Agent": "local-ai-dl/2.0"})
    with opener.open(req, timeout=30) as resp:
        final_url = resp.geturl()
        resp.read()
    return final_url


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            buf = f.read(16 * 1024 * 1024)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def verify_item(item: dict) -> bool:
    target = item["dest_dir"] / item["filename"]
    if not target.exists():
        return False
    actual_size = target.stat().st_size
    if actual_size != item["size"]:
        print(f"[verify] Size mismatch {target.name}: got {actual_size}, expected {item['size']}", flush=True)
        return False
    if item["sha256"]:
        t0 = time.time()
        print(f"[verify] Hashing {target.name} ({actual_size / 1024**3:.3f} GiB)...", flush=True)
        digest = sha256_file(target)
        dt = time.time() - t0
        if digest != item["sha256"]:
            print(f"[verify] SHA-256 MISMATCH {target.name}: got {digest}, expected {item['sha256']}", flush=True)
            return False
        print(f"[verify] OK {target.name} sha256={digest} ({dt:.1f}s)", flush=True)
    else:
        print(f"[verify] OK {target.name} ({actual_size} B)", flush=True)
    return True


def download_small(item: dict, proxy_url):
    target = item["dest_dir"] / item["filename"]
    item["dest_dir"].mkdir(parents=True, exist_ok=True)
    url = f"https://huggingface.co/{item['repo_id']}/resolve/{item['revision']}/{item['filename']}"
    opener = make_opener(proxy_url)
    for attempt in range(1, 6):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "local-ai-dl/2.0"})
            with opener.open(req, timeout=30) as resp:
                data = resp.read()
            tmp = target.with_suffix(target.suffix + ".part")
            tmp.write_bytes(data)
            tmp.replace(target)
            if verify_item(item):
                return
        except Exception as exc:
            print(f"[retry {attempt}] {item['filename']}: {exc}", flush=True)
            time.sleep(3 * attempt)
    raise RuntimeError(f"Failed downloading {item['filename']}")


def download_chunked(item: dict, proxy_url, route: str, workers: int):
    target = item["dest_dir"] / item["filename"]
    item["dest_dir"].mkdir(parents=True, exist_ok=True)
    part_path = target.with_name(target.name + ".part")
    state_path = target.with_name(target.name + ".part.json")

    total_size = item["size"]
    num_chunks = (total_size + CHUNK_SIZE - 1) // CHUNK_SIZE

    done_chunks = set()
    if part_path.exists() and state_path.exists():
        try:
            st = json.loads(state_path.read_text())
            if st.get("size") == total_size and st.get("chunk_size") == CHUNK_SIZE and st.get("sha256") == item["sha256"]:
                done_chunks = set(st.get("done", []))
        except Exception:
            done_chunks = set()

    fd = os.open(str(part_path), os.O_RDWR | os.O_CREAT, 0o644)
    os.ftruncate(fd, total_size)

    use_proxy_for_cdn = (route == "proxy")
    url_lock = threading.Lock()
    state_lock = threading.Lock()
    cdn_state = {"url": resolve_url(item, proxy_url), "ts": time.time()}

    def get_cdn_url(force_refresh=False):
        with url_lock:
            if force_refresh or (time.time() - cdn_state["ts"] > 1200):
                cdn_state["url"] = resolve_url(item, proxy_url)
                cdn_state["ts"] = time.time()
            return cdn_state["url"]

    pending = [i for i in range(num_chunks) if i not in done_chunks]
    already_bytes = sum(
        min(CHUNK_SIZE, total_size - i * CHUNK_SIZE) for i in done_chunks
    )
    print(
        f"[download] {item['filename']} ({total_size/1024**3:.3f} GiB): "
        f"{len(done_chunks)}/{num_chunks} chunks resumed ({already_bytes/1024**3:.2f} GiB), "
        f"{len(pending)} left | route={route} workers={workers}",
        flush=True,
    )

    progress = {"bytes": already_bytes, "t0": time.time(), "last_log": time.time(), "start_bytes": already_bytes}

    def save_state():
        tmp_st = state_path.with_suffix(".json.tmp")
        tmp_st.write_text(
            json.dumps(
                {
                    "size": total_size,
                    "chunk_size": CHUNK_SIZE,
                    "sha256": item["sha256"],
                    "done": sorted(done_chunks),
                }
            )
        )
        tmp_st.replace(state_path)

    def fetch_chunk(idx: int):
        start = idx * CHUNK_SIZE
        end = min(total_size, start + CHUNK_SIZE) - 1
        expected_len = end - start + 1
        for attempt in range(1, 21):
            try:
                # Alternate to proxy fallback on every 3rd retry
                eff_proxy = proxy_url if (use_proxy_for_cdn or (attempt % 3 == 0)) else None
                opener = make_opener(eff_proxy)
                u = get_cdn_url(force_refresh=(attempt > 1))
                req = urllib.request.Request(
                    u,
                    headers={"Range": f"bytes={start}-{end}", "User-Agent": "local-ai-dl/2.0"},
                )
                chunks = []
                got = 0
                t_chunk0 = time.monotonic()
                with opener.open(req, timeout=20) as resp:
                    if resp.status not in (200, 206):
                        raise RuntimeError(f"HTTP {resp.status}")
                    while got < expected_len:
                        buf = resp.read(min(524288, expected_len - got))
                        if not buf:
                            break
                        chunks.append(buf)
                        got += len(buf)
                        elapsed_c = time.monotonic() - t_chunk0
                        if elapsed_c > 25.0 and (got / elapsed_c) < 120_000:
                            raise RuntimeError(f"slow stream {got/elapsed_c/1024:.0f} KB/s")
                        if elapsed_c > 90.0:
                            raise RuntimeError(f"chunk timeout ({elapsed_c:.0f}s)")
                if got != expected_len:
                    raise RuntimeError(f"short read {got}/{expected_len}")
                data = b"".join(chunks)
                # Write full chunk atomically at offset
                written = 0
                mv = memoryview(data)
                while written < expected_len:
                    n = os.pwrite(fd, mv[written:], start + written)
                    written += n
                with state_lock:
                    done_chunks.add(idx)
                    progress["bytes"] += expected_len
                    if len(done_chunks) % 4 == 0 or len(done_chunks) == num_chunks:
                        save_state()
                    now = time.time()
                    if now - progress["last_log"] >= 10.0 or len(done_chunks) == num_chunks:
                        dt = max(now - progress["t0"], 0.001)
                        session_mb = (progress["bytes"] - progress["start_bytes"]) / (1024 * 1024)
                        spd = session_mb / dt
                        pct = 100.0 * progress["bytes"] / total_size
                        rem_s = ((total_size - progress["bytes"]) / (1024 * 1024)) / max(spd, 0.01)
                        print(
                            f"[progress] {item['filename']}: {pct:5.1f}% "
                            f"({progress['bytes']/1024**3:.2f}/{total_size/1024**3:.2f} GiB) "
                            f"| {spd:.2f} MiB/s | ETA {rem_s/60:.1f} min",
                            flush=True,
                        )
                        progress["last_log"] = now
                return
            except Exception as exc:
                if attempt >= 5:
                    print(f"[warn] chunk {idx} attempt {attempt}: {exc}", flush=True)
                time.sleep(min(15, 1.5 * attempt))
        raise RuntimeError(f"Chunk {idx} failed after retries")

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(fetch_chunk, idx) for idx in pending]
            for f in concurrent.futures.as_completed(futs):
                f.result()
        os.fsync(fd)
    finally:
        os.close(fd)

    part_path.replace(target)
    if state_path.exists():
        state_path.unlink()
    if not verify_item(item):
        raise RuntimeError(f"Verification failed for {target}")


def download_item(item: dict, proxy_url, route: str, workers: int):
    target = item["dest_dir"] / item["filename"]
    if target.exists() and target.stat().st_size == item["size"]:
        if verify_item(item):
            print(f"[skip] Verified: {target}", flush=True)
            return
    if item["size"] <= 2 * 1024 * 1024:
        download_small(item, proxy_url)
    else:
        download_chunked(item, proxy_url, route, workers)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=["small", "main", "all", "verify"], default="all")
    parser.add_argument("--route", choices=["direct", "proxy"], default="direct")
    parser.add_argument("--workers", type=int, default=24)
    args = parser.parse_args()

    proxy_url = detect_macos_proxy()
    print(f"[init] proxy={proxy_url} route={args.route} workers={args.workers}", flush=True)

    if args.stage == "verify":
        ok = all(verify_item(it) for it in (MANIFEST["small"] + MANIFEST["main"]))
        sys.exit(0 if ok else 1)

    items = MANIFEST["small"] if args.stage == "small" else (
        MANIFEST["main"] if args.stage == "main" else MANIFEST["small"] + MANIFEST["main"]
    )
    for it in items:
        download_item(it, proxy_url, args.route, args.workers)

    manifest_out = BASE_DIR / "manifest.json"
    record = {
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "files": [
            {
                "repo_id": it["repo_id"],
                "revision": it["revision"],
                "filename": it["filename"],
                "path": str(it["dest_dir"] / it["filename"]),
                "size": it["size"],
                "sha256": it["sha256"],
            }
            for it in (MANIFEST["small"] + MANIFEST["main"])
        ],
    }
    manifest_out.write_text(json.dumps(record, indent=2) + "\n")
    print(f"[done] Manifest written to {manifest_out}", flush=True)


if __name__ == "__main__":
    main()
