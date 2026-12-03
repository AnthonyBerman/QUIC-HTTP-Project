"""Real HTTP/3/QUIC concurrent-download benchmark against a LAN server.

Example:
    python wifi_http3.py 192.168.1.50 --runs 5
"""

import argparse
import asyncio
import statistics
import time

from aioquic.asyncio.client import connect
from aioquic.asyncio.protocol import QuicConnectionProtocol
from aioquic.h3.connection import H3Connection, H3_ALPN
from aioquic.h3.events import DataReceived, HeadersReceived
from aioquic.quic.configuration import QuicConfiguration
from aioquic.quic.events import ConnectionTerminated, HandshakeCompleted

SIZES = (1_000, 100_000, 1_000_000)


class HTTP3Client(QuicConnectionProtocol):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.http = H3Connection(self._quic)
        self.requests = {}
        self.authority = None

    def quic_event_received(self, event):
        if isinstance(event, HandshakeCompleted):
            if event.alpn_protocol not in H3_ALPN:
                raise RuntimeError(f"Unexpected QUIC protocol: {event.alpn_protocol}")
            print(f"Negotiated HTTP/3 protocol: {event.alpn_protocol}")

        if isinstance(event, ConnectionTerminated):
            for request in self.requests.values():
                future = request["future"]
                if not future.done():
                    future.set_exception(ConnectionError("QUIC connection closed"))
            self.requests.clear()

        for http_event in self.http.handle_event(event):
            stream_id = http_event.stream_id
            request = self.requests.get(stream_id)
            if request is None:
                continue

            if isinstance(http_event, HeadersReceived):
                for name, value in http_event.headers:
                    if name == b":status":
                        request["status"] = int(value)

            if isinstance(http_event, DataReceived):
                request["data"].extend(http_event.data)

            if getattr(http_event, "stream_ended", False):
                if not request["future"].done():
                    request["future"].set_result(
                        (request["status"], bytes(request["data"]))
                    )
                del self.requests[stream_id]

    async def get(self, size):
        stream_id = self._quic.get_next_available_stream_id()
        future = asyncio.get_running_loop().create_future()
        self.requests[stream_id] = {
            "future": future,
            "status": None,
            "data": bytearray(),
        }

        self.http.send_headers(
            stream_id=stream_id,
            headers=[
                (b":method", b"GET"),
                (b":scheme", b"https"),
                (b":authority", self.authority.encode("ascii")),
                (b":path", f"/download/{size}".encode("ascii")),
            ],
            end_stream=True,
        )
        self.transmit()
        try:
            return await asyncio.wait_for(future, timeout=30.0)
        finally:
            self.requests.pop(stream_id, None)


async def main():
    parser = argparse.ArgumentParser(description="HTTP/3 Wi-Fi download benchmark")
    parser.add_argument("server_ip", help="Wi-Fi IPv4 address of the server laptop")
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be at least 1")

    totals = []
    for trial in range(1, args.runs + 1):
        configuration = QuicConfiguration(is_client=True, alpn_protocols=H3_ALPN)
        configuration.load_verify_locations("client.pem")

        async with connect(
            args.server_ip,
            args.port,
            configuration=configuration,
            create_protocol=HTTP3Client,
        ) as client:
            client.authority = f"{args.server_ip}:{args.port}"
            # Warm up the single QUIC connection BEFORE timing the downloads.
            warmup_status, warmup_data = await client.get(1000)
            if warmup_status != 200 or len(warmup_data) != 1000:
                raise RuntimeError("HTTP/3 warmup failed")

            async def download(size):
                start = time.perf_counter()
                status, data = await client.get(size)
                elapsed = time.perf_counter() - start
                if status != 200 or len(data) != size:
                    raise RuntimeError("HTTP/3 status or byte-count verification failed")
                print(f"  {size:>9,} bytes: {elapsed:.4f} s")
                return elapsed

            print(f"HTTP/3 trial {trial} to {args.server_ip}")
            start = time.perf_counter()
            await asyncio.gather(*(download(size) for size in SIZES))
            total = time.perf_counter() - start
            totals.append(total)
            print(f"  TOTAL: {total:.4f} s\n")

    print(f"HTTP/3 average of {args.runs} trials: {statistics.mean(totals):.4f} s")


if __name__ == "__main__":
    asyncio.run(main())
