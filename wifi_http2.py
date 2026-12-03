"""Real HTTP/2 concurrent-download benchmark against a LAN server.

Example:
    python wifi_http2.py 192.168.1.50 --runs 5
"""

import argparse
import asyncio
import ssl
import statistics
import time

import httpx

SIZES = (1_000, 100_000, 1_000_000)


async def main():
    parser = argparse.ArgumentParser(description="HTTP/2 Wi-Fi download benchmark")
    parser.add_argument("server_ip", help="Wi-Fi IPv4 address of the server laptop")
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be at least 1")

    base_url = f"https://{args.server_ip}:{args.port}"
    ssl_context = ssl.create_default_context(cafile="client.pem")
    totals = []

    for trial in range(1, args.runs + 1):
        limits = httpx.Limits(max_connections=1, max_keepalive_connections=1)
        async with httpx.AsyncClient(
            http2=True,
            verify=ssl_context,
            trust_env=False,
            limits=limits,
            timeout=30.0,
        ) as client:
            # Warm up one shared HTTP/2 connection BEFORE timing the downloads.
            warmup = await client.get(f"{base_url}/download/1000")
            warmup.raise_for_status()
            if warmup.http_version != "HTTP/2":
                raise RuntimeError(f"Expected HTTP/2, got {warmup.http_version}")

            async def download(size):
                start = time.perf_counter()
                response = await client.get(f"{base_url}/download/{size}")
                elapsed = time.perf_counter() - start
                response.raise_for_status()
                if response.http_version != "HTTP/2" or len(response.content) != size:
                    raise RuntimeError("HTTP/2 or byte-count verification failed")
                print(f"  {size:>9,} bytes: {elapsed:.4f} s")
                return elapsed

            print(f"HTTP/2 trial {trial} to {args.server_ip}")
            start = time.perf_counter()
            await asyncio.gather(*(download(size) for size in SIZES))
            total = time.perf_counter() - start
            totals.append(total)
            print(f"  TOTAL: {total:.4f} s\n")

    print(f"HTTP/2 average of {args.runs} trials: {statistics.mean(totals):.4f} s")


if __name__ == "__main__":
    asyncio.run(main())
