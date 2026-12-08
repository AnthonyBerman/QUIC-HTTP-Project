# HTTP/2 vs HTTP/3 on a link with delay and packet loss

CSE 3461 Group Project 2.

This project measures HTTP/2 (TCP + TLS) and HTTP/3 (QUIC over UDP) on the same simulated network link. Three Docker containers form the link: a client, a router that adds delay and drops packets, and a server.

```
client (curl)  <-->  router (tc netem: delay, loss)  <-->  server (Caddy -> server.py)
```

The client is curl and the server is Caddy. Both implement the two protocols in native code (ngtcp2 and nghttp3 in curl, quic-go in Caddy). This matters for HTTP/3: a QUIC library written in pure Python, such as aioquic, spends most of its time in the interpreter, and on a fast link that cost hides how the protocol behaves.

Caddy terminates TLS on port 8444 and passes each request to `server.py`. That application has one route, `/download/{size}`, which returns `size` bytes (up to 100,000,000).

## What you need

- A Docker engine whose Linux kernel has the `sch_netem` module. We tested on macOS with Colima 0.10.3 and Docker 29.9.2.
- Python 3. The benchmark uses only the standard library. The chart script needs `matplotlib`.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

## Run the test

Start Docker first. With Colima:

```bash
colima start
```

For a live demo, run the script with no arguments. Each test runs once, which takes about a minute and a half. The handshake results print first. Press Enter for the three-file results, and Enter again for the small-request results.

```bash
.venv/bin/python netem/netem_benchmark.py
```

For results you want to report, set `--runs`. The table then shows the median of the runs. Ten runs take about 15 minutes.

```bash
.venv/bin/python netem/netem_benchmark.py --runs 10
```

The first run builds the Docker image, which downloads Debian and Caddy and takes a few extra minutes. The script creates the containers and the two networks, and removes them when it ends.

| Option | Effect |
| --- | --- |
| `--runs N` | Run every test N times and print medians. Writes `netem/results.csv`. |
| `--out FILE` | Write the raw data to a different CSV file. |
| `--keep` | Leave the containers running after the test. |

A demo run writes `netem/results_demo.csv`, so it does not replace the data from a `--runs` run.

To draw charts from `netem/results.csv` into `netem/charts/`:

```bash
.venv/bin/python netem/plot_results.py
```

## What each test measures

All times are in milliseconds, measured by curl. Every run opens a new connection.

### handshake

One 1 KB request on a new connection, with a round-trip time of 0, 20, 50 and 100 ms and no packet loss.

- `handshake` is the time until the encrypted connection is ready.
- `first_request_done` is the time until the response has arrived.

TCP needs one round trip to connect and TLS 1.3 needs a second one before the client can send the request. QUIC does both in one round trip.

### three_files

Three downloads (1 KB, 100 KB and 1 MB) start at the same time on one new connection. The round-trip time is 50 ms and the loss rate is 0, 1, 2 and 5 percent. The results `file_1000`, `file_100000` and `file_1000000` give the time until each file is complete, handshake included. The 1 MB file finishes last, so its time is also the time for the whole set.

### small_during_big

curl starts a 100 MB download and then sends twenty 1 KB requests, one after another, on the same connection. The link is the same as in `three_files`. `small_request` is the time of one small request. curl stops after 6 seconds, and the large download does not have to finish.

A request counts only if it finished while the large download was still running. The first request is dropped because its time includes the handshake.

This test shows head-of-line blocking. HTTP/2 puts every request into one TCP byte stream, and TCP delivers bytes in order. When a packet of the large download is lost, the small response waits behind it until the retransmission arrives. In HTTP/3 each request has its own QUIC stream, so a lost packet holds back only the stream it belongs to.

## How the link is built

The router container sits between two Docker networks and forwards packets between them. `tc netem` on the router adds half of the round-trip delay in each direction. Packet loss applies only to packets that travel from the server to the client.

Segmentation offload is turned off on the server and the client. With offload on, TCP hands the router large groups of segments, and netem drops a whole group at a time. QUIC sends single datagrams, so the two protocols would see different loss. With offload off, the script measures the drop rate on the router after each condition, and it matches the configured rate for both protocols.

The TLS certificate is generated inside the Docker image when the image is built. The repository holds no keys or certificates.


## Limits of these results

- The numbers describe Linux TCP, Caddy and curl. Other implementations will give different values.
- Loss is random, independent for each packet, and applies in one direction only. Real links often lose packets in bursts.
- The three-file times vary a lot between runs. At 1 and 2 percent loss the spread is larger than the difference between the protocols, and at 1 percent HTTP/3 was slower.
- Under loss, few HTTP/2 small requests finish inside the 6-second window (50, 42 and 32 of 190, against 190 of 190 for HTTP/3). The slowest requests are not counted, so the HTTP/2 times in that table are lower than the true values.
- We did not find out why HTTP/2 takes 969 ms for the 1 MB file with no loss. The offload setting is not the cause.
- HTTP/3 is not faster on a link with no delay and no loss. With the same Caddy and curl on localhost, a 10 MB download took 14 to 22 ms on HTTP/2 and 162 to 185 ms on HTTP/3. QUIC runs in user space and uses more CPU time for each packet.

## Files

| File | Purpose |
| --- | --- |
| `server.py` | Starlette application with the `/download/{size}` route. |
| `netem/netem_benchmark.py` | Builds the image, creates the three containers, sets the link, runs the tests and prints the table. |
| `netem/plot_results.py` | Draws the charts from `netem/results.csv`. |
| `netem/Dockerfile` | One image for all three containers: Caddy, Hypercorn, curl with HTTP/3, `tc` and `ethtool`. |
| `netem/Caddyfile` | Caddy configuration: HTTP/2 and HTTP/3 on port 8444, reverse proxy to `server.py`. |
| `netem/results.csv` | Raw data of the last `--runs` run. |
| `netem/charts/` | Charts from `plot_results.py`. |
| `requirements.txt` | Python packages for the host. Only the chart script needs one. |
