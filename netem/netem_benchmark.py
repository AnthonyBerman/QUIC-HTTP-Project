"""HTTP/2 vs HTTP/3 on a link with delay and packet loss (Docker + tc netem).

Layout:  client (curl) --- router (adds delay and loss) --- server (Caddy -> server.py)

All three containers use one image. curl and Caddy are native code for both protocols.
Loss applies only to the server -> client direction. Delay applies to both directions.

    python netem/netem_benchmark.py             # demo: every test once, about 1:35
    python netem/netem_benchmark.py --runs 10   # results: medians of 10 runs, about 15 minutes

The demo shows the results of one test at a time and waits for Enter before the next test.

Needs a running Docker engine. A run with --runs writes netem/results.csv, the file that
plot_results.py reads. A demo run writes netem/results_demo.csv.
"""

import argparse
import csv
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMAGE = "quic-netem"
SERVER, ROUTER, CLIENT = "quic-server", "quic-router", "quic-client"
NET_SERVER, NET_CLIENT = "quic-a", "quic-b"
SERVER_IP, CLIENT_IP = "172.31.1.10", "172.31.2.10"
ROUTER_IP_SERVER_SIDE, ROUTER_IP_CLIENT_SIDE = "172.31.1.2", "172.31.2.2"
BASE_URL = "https://server:8444"

# TCP hands the network card groups of packets. With that left on, the router would drop
# a whole group at a time for TCP but single packets for QUIC, so turn it off.
OFFLOADS_OFF = "tx off sg off tso off gso off gro off tx-udp-segmentation off".split()

PROTOCOLS = {"HTTP/2": ("--http2", "2"), "HTTP/3": ("--http3-only", "3")}
HANDSHAKE_RTTS_MS = (0, 20, 50, 100)
LOSS_RTT_MS = 50
LOSSES_PERCENT = (0, 1, 2, 5)
THREE_FILES = (1_000, 100_000, 1_000_000)
BIG_FILE, SMALL_FILE, SMALL_COUNT, BIG_SECONDS = 100_000_000, 1_000, 20, 6

FIELDS = ("url", "version", "status", "size", "connects", "handshake", "total", "exitcode")
FORMAT = ("%{url_effective} %{http_version} %{http_code} %{size_download} %{num_connects} "
          "%{time_appconnect} %{time_total} %{exitcode}\\n")


def run(*command, check=True):
    return subprocess.run(command, check=check, capture_output=True, text=True, timeout=600).stdout


def docker_exec(container, *command, check=True):
    return run("docker", "exec", container, *command, check=check)


def teardown():
    run("docker", "rm", "-f", SERVER, ROUTER, CLIENT, check=False)
    run("docker", "network", "rm", NET_SERVER, NET_CLIENT, check=False)


def setup():
    print("Building image and starting containers...", flush=True)
    run("docker", "build", "-q", "-f", str(ROOT / "netem" / "Dockerfile"), "-t", IMAGE, str(ROOT))
    teardown()
    run("docker", "network", "create", "--subnet", "172.31.1.0/24", NET_SERVER)
    run("docker", "network", "create", "--subnet", "172.31.2.0/24", NET_CLIENT)
    run("docker", "run", "-d", "--name", SERVER, "--network", NET_SERVER, "--ip", SERVER_IP,
        "--cap-add", "NET_ADMIN", IMAGE, "sh", "-c",
        "python3 -m hypercorn server:app --bind 127.0.0.1:8000 & "
        "exec caddy run --config /etc/caddy/Caddyfile")
    run("docker", "run", "-d", "--name", ROUTER, "--network", NET_SERVER, "--ip", ROUTER_IP_SERVER_SIDE,
        "--cap-add", "NET_ADMIN", "--sysctl", "net.ipv4.ip_forward=1", IMAGE, "sleep", "infinity")
    run("docker", "network", "connect", "--ip", ROUTER_IP_CLIENT_SIDE, NET_CLIENT, ROUTER)
    run("docker", "run", "-d", "--name", CLIENT, "--network", NET_CLIENT, "--ip", CLIENT_IP,
        "--add-host", f"server:{SERVER_IP}", "--cap-add", "NET_ADMIN", IMAGE, "sleep", "infinity")

    docker_exec(SERVER, "ip", "route", "add", "172.31.2.0/24", "via", ROUTER_IP_SERVER_SIDE)
    docker_exec(CLIENT, "ip", "route", "add", "172.31.1.0/24", "via", ROUTER_IP_CLIENT_SIDE)
    docker_exec(SERVER, "ethtool", "-K", "eth0", *OFFLOADS_OFF)
    docker_exec(CLIENT, "ethtool", "-K", "eth0", *OFFLOADS_OFF)

    interfaces = {}
    for line in docker_exec(ROUTER, "ip", "-o", "-4", "addr", "show").splitlines():
        name, address = line.split()[1], line.split()[3].split("/")[0]
        interfaces[address] = name
        if name != "lo":
            docker_exec(ROUTER, "ethtool", "-K", name, "gro", "off", "gso", "off", "tso", "off")

    for _ in range(40):
        ready = docker_exec(CLIENT, "curl", "--silent", "--cacert", "/certs/server.pem", "--output",
                            "/dev/null", "--write-out", "%{http_code}", f"{BASE_URL}/download/1", check=False)
        if ready == "200":
            return interfaces[ROUTER_IP_SERVER_SIDE], interfaces[ROUTER_IP_CLIENT_SIDE]
        time.sleep(0.5)
    raise RuntimeError("Server did not start; see: docker logs " + SERVER)


def set_link(to_server, to_client, rtt_ms, loss_percent):
    """Half of the round-trip delay in each direction; loss only toward the client."""
    delay = f"{rtt_ms / 2}ms"
    for interface in (to_client, to_server):  # delete first so the drop counters start at zero
        docker_exec(ROUTER, "tc", "qdisc", "del", "dev", interface, "root", check=False)
    docker_exec(ROUTER, "tc", "qdisc", "add", "dev", to_client, "root", "netem",
                "delay", delay, "loss", f"{loss_percent}%", "limit", "100000")
    docker_exec(ROUTER, "tc", "qdisc", "add", "dev", to_server, "root", "netem",
                "delay", delay, "limit", "100000")


def link_drop_percent(to_client):
    """Share of packets the router dropped toward the client since the last set_link."""
    words = docker_exec(ROUTER, "tc", "-s", "qdisc", "show", "dev", to_client).replace(",", "").split()
    sent, dropped = int(words[words.index("pkt") - 1]), int(words[words.index("(dropped") + 1])
    return 100 * dropped / max(sent + dropped, 1)


def curl(protocol, paths, parallel=1, max_time=120):
    """One curl process = one new connection. Returns one dict per transfer, times in ms."""
    flag, version = PROTOCOLS[protocol]
    command = ["curl", "--silent", "--cacert", "/certs/server.pem", flag,
               "--max-time", str(max_time), "--write-out", FORMAT]
    if parallel > 1:
        command += ["--parallel", "--parallel-max", str(parallel)]
    for path in paths:
        command += ["--output", "/dev/null", BASE_URL + path]

    transfers = []
    for line in docker_exec(CLIENT, *command, check=False).splitlines():
        row = dict(zip(FIELDS, line.split()))
        row["handshake"], row["total"] = float(row["handshake"]) * 1000, float(row["total"]) * 1000
        row["ok"] = row["exitcode"] == "0" and row["status"] == "200"
        if row["ok"] and row["version"] != version:
            raise RuntimeError(f"Expected {protocol}: {row}")
        transfers.append(row)
    if len(transfers) != len(paths):
        raise RuntimeError(f"curl gave {len(transfers)} results for {len(paths)} requests")
    return transfers


def complete(transfers, sizes):
    """True if every transfer finished with the right byte count on one connection."""
    return (all(t["ok"] for t in transfers)
            and sorted(int(t["size"]) for t in transfers) == sorted(sizes)
            and sum(int(t["connects"]) for t in transfers) == 1)


def test_handshake(protocol, record):
    """One 1 KB request on a new connection."""
    (transfer,) = curl(protocol, ["/download/1000"])
    if complete([transfer], [1000]):
        record("handshake", transfer["handshake"])
        record("first_request_done", transfer["total"])


def test_three_files(protocol, record):
    """The project workload: three downloads at the same time on one connection."""
    transfers = curl(protocol, [f"/download/{size}" for size in THREE_FILES], parallel=len(THREE_FILES))
    if complete(transfers, THREE_FILES):
        for transfer in sorted(transfers, key=lambda t: int(t["size"])):
            record(f"file_{transfer['size']}", transfer["total"])


def test_small_during_big(protocol, record):
    """1 KB requests, one after another, while a large download runs on the same connection."""
    paths = [f"/download/{BIG_FILE}"] + [f"/download/{SMALL_FILE}?n={n}" for n in range(SMALL_COUNT)]
    transfers = curl(protocol, paths, parallel=2, max_time=BIG_SECONDS)
    big = next(t for t in transfers if t["url"].endswith(str(BIG_FILE)))
    smalls = sorted((t for t in transfers if "?n=" in t["url"]), key=lambda t: int(t["url"].split("=")[1]))

    elapsed = 0.0
    for number, small in enumerate(smalls):
        elapsed += small["total"]
        # Keep a request only if it finished while the large download was still running.
        # Skip request 0: it also waits for the handshake.
        if number and small["ok"] and small["connects"] == "0" and elapsed < big["total"]:
            record("small_request", small["total"])


def report(rows, runs, pause):
    """Print one block per metric. With pause, wait for Enter before each test after the first."""
    if runs > 1:
        value = statistics.median
        print(f"\n{runs} runs per row, new connection per run. Each value is the median.")
    else:
        value = statistics.mean  # one measurement per row, except small_request
        print("\nOne run per row, new connection per run. "
              "small_request is the average of the small requests in the run.")

    tests = {}  # test -> metric -> (rtt, loss) -> protocol -> [milliseconds]
    for test, rtt, loss, protocol, metric, ms in rows:
        tests.setdefault(test, {}).setdefault(metric, {}).setdefault((rtt, loss), {}).setdefault(
            protocol, []).append(ms)
    for number, (test, metrics) in enumerate(tests.items()):
        if pause and number:
            input(f"\nPress Enter for the {test} results ")
        for metric, conditions in metrics.items():
            print(f"\n{test} / {metric}")
            for (rtt, loss), by_protocol in sorted(conditions.items()):
                cells = "   ".join(f"{protocol} {value(v):8.1f} ms" for protocol, v in by_protocol.items())
                print(f"  RTT {rtt:>3} ms, loss {loss}%:  {cells}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--runs", type=int,
                        help="runs of every test; the table shows medians. "
                             "Without it: demo, one run, Enter between the tests")
    parser.add_argument("--out", help="CSV file (default: netem/results.csv with --runs, "
                                      "netem/results_demo.csv for the demo)")
    parser.add_argument("--keep", action="store_true", help="leave the containers running")
    args = parser.parse_args()
    demo, runs = args.runs is None, args.runs or 1
    out = args.out or str(ROOT / "netem" / ("results_demo.csv" if demo else "results.csv"))

    to_server, to_client = setup()
    rows = []  # (test, rtt_ms, loss_percent, protocol, metric, milliseconds)
    plan = ([("handshake", test_handshake, rtt, 0) for rtt in HANDSHAKE_RTTS_MS]
            + [("three_files", test_three_files, LOSS_RTT_MS, loss) for loss in LOSSES_PERCENT]
            + [("small_during_big", test_small_during_big, LOSS_RTT_MS, loss) for loss in LOSSES_PERCENT])
    try:
        for name, test, rtt, loss in plan:
            set_link(to_server, to_client, rtt, loss)
            started = time.perf_counter()
            for _ in range(runs):
                for protocol in PROTOCOLS:  # alternate the protocols inside each run
                    test(protocol, lambda metric, ms: rows.append((name, rtt, loss, protocol, metric, ms)))
            print(f"{name}: RTT {rtt} ms, loss {loss}% set, {link_drop_percent(to_client):.2f}% measured "
                  f"({time.perf_counter() - started:.0f} s)", flush=True)
    finally:
        if not args.keep:
            teardown()

    with open(out, "w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(("test", "rtt_ms", "loss_percent", "protocol", "metric", "milliseconds"))
        writer.writerows(rows)

    report(rows, runs, pause=demo and sys.stdin.isatty())
    print(f"\nRaw data: {out}")


if __name__ == "__main__":
    main()
