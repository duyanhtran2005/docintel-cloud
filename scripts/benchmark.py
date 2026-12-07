import statistics
import time
import uuid
import requests

BASE_URL = "http://localhost:8000"


def _run_requests(url: str, payloads: list[dict], label: str) -> dict:
    print("=" * 68)
    print(f"🚀 BENCHMARK: {label} ({len(payloads)} requests)")
    print("=" * 68)

    latencies = []
    success_count = 0

    for i, payload in enumerate(payloads):
        start_time = time.perf_counter()
        try:
            response = requests.post(url, json=payload, timeout=15.0)
            elapsed_ms = (time.perf_counter() - start_time) * 1000.0
            if response.status_code == 200:
                latencies.append(elapsed_ms)
                success_count += 1
                print(f"  Req #{i + 1:02d}: 200 OK | Latency: {elapsed_ms:.2f} ms")
            else:
                print(f"  Req #{i + 1:02d}: HTTP {response.status_code} | {response.text[:80]}")
        except Exception as e:
            print(f"  Req #{i + 1:02d}: Failed ({e})")

    if not latencies:
        print("❌ Không có request nào thành công. Hãy kiểm tra server FastAPI đang chạy ở cổng 8000.")
        return {}

    avg_ms = statistics.mean(latencies)
    p50_ms = statistics.median(latencies)
    p95_ms = statistics.quantiles(latencies, n=20)[18] if len(latencies) >= 20 else max(latencies)
    p99_ms = max(latencies)
    throughput = len(latencies) / (sum(latencies) / 1000.0)

    print(f"\n📊 KẾT QUẢ — {label}:")
    print(f"  - Success Rate: {success_count}/{len(payloads)} ({success_count / len(payloads) * 100:.1f}%)")
    print(f"  - Avg Latency:  {avg_ms:.2f} ms")
    print(f"  - P50 Latency:  {p50_ms:.2f} ms")
    print(f"  - P95 Latency:  {p95_ms:.2f} ms")
    print(f"  - P99 Latency:  {p99_ms:.2f} ms")
    print(f"  - Throughput:   {throughput:.2f} req/sec\n")

    return {
        "label": label,
        "success": f"{success_count}/{len(payloads)}",
        "avg": avg_ms,
        "p50": p50_ms,
        "p95": p95_ms,
        "p99": p99_ms,
        "rps": throughput,
    }


def benchmark_search_api(num_requests: int = 20):
    url = f"{BASE_URL}/api/v1/documents/search"
    base_query = "model architecture and benchmark performance"

    # 1. Cold Search (mỗi request mang 1 query khác nhau -> bỏ qua Redis Cache, đo Embedding + pgvector HNSW thật)
    cold_payloads = [
        {"query": f"{base_query} [run-{uuid.uuid4().hex[:6]}]", "top_k": 5}
        for _ in range(num_requests)
    ]
    cold_stats = _run_requests(url, cold_payloads, "Cold Search (Embedding + pgvector HNSW)")

    # 2. Warm Search (1 request làm nóng cache, sau đó đo Redis Cache Hit)
    warm_payload = {"query": base_query, "top_k": 5}
    requests.post(url, json=warm_payload, timeout=15.0)
    warm_payloads = [warm_payload for _ in range(num_requests)]
    warm_stats = _run_requests(url, warm_payloads, "Warm Search (Redis Cache Hit)")

    if cold_stats and warm_stats:
        speedup = cold_stats["avg"] / warm_stats["avg"] if warm_stats["avg"] > 0 else 0.0
        reduction = (1.0 - warm_stats["avg"] / cold_stats["avg"]) * 100.0 if cold_stats["avg"] > 0 else 0.0
        print("=" * 68)
        print("📋 MARKDOWN TABLE (COPY DÁN VÀO README.md):")
        print("=" * 68)
        print("| Scenario | Avg Latency | P50 | P95 | P99 | Throughput |")
        print("|---|---:|---:|---:|---:|---:|")
        for s in (cold_stats, warm_stats):
            print(
                f"| **{s['label']}** | {s['avg']:.2f} ms | {s['p50']:.2f} ms | "
                f"{s['p95']:.2f} ms | {s['p99']:.2f} ms | {s['rps']:.2f} req/s |"
            )
        print(f"\n⚡ Redis Cache Speedup: **{speedup:.1f}x faster** ({reduction:.1f}% latency reduction)")


if __name__ == "__main__":
    benchmark_search_api(num_requests=20)
