
import asyncio
import time
import ssl
import httpx


async def timed_download(client, size):
    start = time.perf_counter()

    response = await client.get(
        f"https://127.0.0.1:8443/download/{size}"
    )

    elapsed = time.perf_counter() - start

    response.raise_for_status()

    if response.http_version != "HTTP/2":
        raise RuntimeError("Connection did not use HTTP/2")

    if len(response.content) != size:
        raise RuntimeError("Incorrect number of bytes received")

    print(f"File size: {size} bytes")
    print(f"Download time: {elapsed:.4f} seconds")
    print()

    return elapsed


async def main():
    context = ssl.create_default_context(cafile="client.pem")

    # Limit the client to one TCP connection.
    limits = httpx.Limits(
        max_connections=1,
        max_keepalive_connections=1
    )

    async with httpx.AsyncClient(
        http2=True,
        verify=context,
        trust_env=False,
        limits=limits
    ) as client:

        # Establish the HTTP/2 connection first.
        warmup = await client.get(
            "https://127.0.0.1:8443/download/1000"
        )
        warmup.raise_for_status()

        print(f"Negotiated protocol: {warmup.http_version}")

        if warmup.http_version != "HTTP/2":
            raise RuntimeError("HTTP/2 was not negotiated")

        print("Starting simultaneous HTTP/2 downloads...")

        start = time.perf_counter()

        results = await asyncio.gather(
            timed_download(client, 1000),
            timed_download(client, 100000),
            timed_download(client, 1000000),
        )

        total = time.perf_counter() - start

        print(f"Total completion time: {total:.4f} seconds")


asyncio.run(main())
