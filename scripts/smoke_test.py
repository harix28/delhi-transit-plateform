"""Exercise a running deployment with a bounded concurrent journey workload."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
from time import perf_counter
from urllib.parse import urlsplit

import httpx


def run(base_url, origin, destination, depart=None, requests=10, concurrency=2):
    if not 1 <= requests <= 100 or not 1 <= concurrency <= 8:
        raise ValueError("Use 1–100 requests and 1–8 concurrent clients")
    parsed = urlsplit(base_url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("base_url must be an HTTP(S) service URL")
    params = {"from": origin, "to": destination, "max_options": 3}
    if depart:
        params["depart"] = depart
    with httpx.Client(base_url=base_url.rstrip("/"), timeout=60) as client:
        readiness = client.get("/readyz")
        readiness.raise_for_status()
        if readiness.json().get("ready") is not True:
            raise ValueError("Service did not report ready")
        client.get("/").raise_for_status()

        def request(_):
            start = perf_counter()
            try:
                response = client.get("/journeys", params=params)
                response.raise_for_status()
                data = response.json()
                if not isinstance(data.get("options"), list):
                    raise ValueError("Journey response has no options list")
                return {"seconds": perf_counter() - start, "ok": True, "options": len(data["options"])}
            except (httpx.HTTPError, ValueError) as exc:
                return {"seconds": perf_counter() - start, "ok": False, "error": str(exc)}

        start = perf_counter()
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            results = list(pool.map(request, range(requests)))
        duration = perf_counter() - start
    timings = sorted(row["seconds"] for row in results)
    import math
    return {"requests": requests, "concurrency": concurrency,
            "failures": sum(not row["ok"] for row in results),
            "empty_journey_responses": sum(row["ok"] and row["options"] == 0 for row in results),
            "p50_seconds": timings[math.ceil(.5 * requests) - 1],
            "p95_seconds": timings[math.ceil(.95 * requests) - 1],
            "elapsed_seconds": duration, "requests_per_second": requests / duration,
            "results": results,
            "scope": "Small bounded smoke workload; does not establish production capacity"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url")
    parser.add_argument("--from", dest="origin", required=True)
    parser.add_argument("--to", dest="destination", required=True)
    parser.add_argument("--depart")
    parser.add_argument("--requests", type=int, default=10)
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        report = run(args.base_url, args.origin, args.destination, args.depart, args.requests, args.concurrency)
    except (httpx.HTTPError, ValueError) as exc:
        parser.exit(1, f"Smoke check failed: {exc}\n")
    serialized = json.dumps(report, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized, encoding="utf-8")
    print(serialized)
    return 1 if report["failures"] else 0


if __name__ == "__main__":
    sys.exit(main())
