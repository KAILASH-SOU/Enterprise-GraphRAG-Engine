import argparse
import asyncio
import statistics
import time

import httpx


def _percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    idx = min(len(sorted_values) - 1, max(0, int(round((pct / 100.0) * (len(sorted_values) - 1)))))
    return sorted_values[idx]


async def run_benchmark(
    base_url: str, token: str, question: str, concurrency: int, total: int
) -> None:
    """Measures concurrent query latency (p50, p95, p99) and cache hit rate."""
    headers = {"Authorization": f"Bearer {token}"}
    semaphore = asyncio.Semaphore(concurrency)
    latencies: list[float] = []
    cache_hits = 0
    failures = 0

    async with httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=30.0) as client:

        async def _one_request() -> None:
            nonlocal cache_hits, failures
            async with semaphore:
                started = time.perf_counter()
                resp = await client.post(
                    "/api/v1/query",
                    headers=headers,
                    json={"question": question, "retrieval_mode": "auto", "use_cache": True},
                )
                elapsed_ms = (time.perf_counter() - started) * 1000.0
                if resp.status_code == 200:
                    latencies.append(elapsed_ms)
                    if resp.json().get("usage", {}).get("cache_hit"):
                        cache_hits += 1
                else:
                    failures += 1

        await asyncio.gather(*(_one_request() for _ in range(total)))

    latencies.sort()
    print(f"Requests: {total}, Succeeded: {len(latencies)}, Failed: {failures}")
    print(f"Cache hits: {cache_hits}/{len(latencies)}")
    if latencies:
        print(f"Mean: {statistics.mean(latencies):.2f} ms")
        print(f"p50:  {_percentile(latencies, 50):.2f} ms")
        print(f"p95:  {_percentile(latencies, 95):.2f} ms")
        print(f"p99:  {_percentile(latencies, 99):.2f} ms")


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark Enterprise GraphRAG query latency.")
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--token", required=True, help="Bearer JWT token for a tenant user")
    parser.add_argument("--question", default="Summarize the main themes across all documents")
    parser.add_argument("--concurrency", type=int, default=5)
    parser.add_argument("--requests", type=int, default=20)
    args = parser.parse_args()
    asyncio.run(
        run_benchmark(
            base_url=args.base_url,
            token=args.token,
            question=args.question,
            concurrency=args.concurrency,
            total=args.requests,
        )
    )


if __name__ == "__main__":
    main()
