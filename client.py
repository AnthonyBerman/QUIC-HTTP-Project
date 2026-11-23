import httpx
import ssl
import time

context = ssl.create_default_context(cafile="client.pem")

with httpx.Client(http2=True, verify=context, trust_env=False) as client:
    for size in [1000, 100000, 1000000]:
        start = time.perf_counter()

        response = client.get(
            f"https://127.0.0.1:8443/download/{size}"
        )
        response.raise_for_status()

        elapsed = time.perf_counter() - start

        print(f"Protocol: {response.http_version}")
        print(f"Bytes received: {len(response.content)}")
        print(f"Time: {elapsed:.4f} seconds")
        print()
