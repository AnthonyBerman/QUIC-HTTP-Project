
import asyncio
import time

from aioquic.asyncio.client import connect
from aioquic.asyncio.protocol import QuicConnectionProtocol
from aioquic.h3.connection import H3Connection, H3_ALPN
from aioquic.h3.events import HeadersReceived, DataReceived
from aioquic.quic.configuration import QuicConfiguration
from aioquic.quic.events import HandshakeCompleted, ConnectionTerminated


class HTTP3Client(QuicConnectionProtocol):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.http = H3Connection(self._quic)
        self.requests = {}

    def quic_event_received(self, event):
        if isinstance(event, HandshakeCompleted):
            print(f"Negotiated protocol: {event.alpn_protocol}")

        if isinstance(event, ConnectionTerminated):
            for request in self.requests.values():
                future = request["future"]
                if not future.done():
                    future.set_exception(
                        ConnectionError("QUIC connection closed")
                    )

        for http_event in self.http.handle_event(event):
            stream_id = http_event.stream_id
            request = self.requests.get(stream_id)

            if request is None:
                continue

            if isinstance(http_event, HeadersReceived):
                for name, value in http_event.headers:
                    if name == b":status":
                        request["status"] = int(value)

            elif isinstance(http_event, DataReceived):
                request["data"].extend(http_event.data)

            if http_event.stream_ended:
                request["future"].set_result(
                    (request["status"], bytes(request["data"]))
                )
                del self.requests[stream_id]

    async def get(self, size):
        stream_id = self._quic.get_next_available_stream_id()
        future = asyncio.get_running_loop().create_future()

        self.requests[stream_id] = {
            "future": future,
            "data": bytearray(),
            "status": None,
        }

        self.http.send_headers(
            stream_id=stream_id,
            headers=[
                (b":method", b"GET"),
                (b":scheme", b"https"),
                (b":authority", b"127.0.0.1:8443"),
                (b":path", f"/download/{size}".encode()),
            ],
            end_stream=True,
        )

        self.transmit()
        return await asyncio.wait_for(future, timeout=30)


async def timed_download(client, size):
    start = time.perf_counter()

    status, data = await client.get(size)

    elapsed = time.perf_counter() - start

    if status != 200 or len(data) != size:
        raise RuntimeError("Download failed")

    print(f"File size: {size} bytes")
    print(f"Download time: {elapsed:.4f} seconds")
    print()

    return elapsed


async def main():
    configuration = QuicConfiguration(
        is_client=True,
        alpn_protocols=H3_ALPN,
    )
    configuration.load_verify_locations("client.pem")

    async with connect(
        "127.0.0.1",
        8443,
        configuration=configuration,
        create_protocol=HTTP3Client,
    ) as client:

        
        print("Starting simultaneous HTTP/3 downloads...")

        start = time.perf_counter()

        results = await asyncio.gather(
            timed_download(client, 1000),
            timed_download(client, 100000),
            timed_download(client, 1000000),
        )

        total = time.perf_counter() - start

        print(f"Total completion time: {total:.4f} seconds")



asyncio.run(main())
