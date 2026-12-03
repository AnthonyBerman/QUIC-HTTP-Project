"""Generate test-only TLS certificates for the server's Wi-Fi IP address.

Run on the server laptop:
    python generate_wifi_cert.py 192.168.1.50

Share ONLY client.pem with the other laptop. Never commit or share server.key.
"""

import argparse
import ipaddress
from pathlib import Path

import trustme


def main():
    parser = argparse.ArgumentParser(description="Make HTTPS test certificates for a LAN server")
    parser.add_argument("server_ip", help="Server laptop's Wi-Fi IPv4 address (from ipconfig)")
    args = parser.parse_args()

    address = ipaddress.ip_address(args.server_ip)
    if address.version != 4:
        parser.error("Use the server's IPv4 address for this first Wi-Fi experiment.")

    ca = trustme.CA()
    cert = ca.issue_cert("localhost", "127.0.0.1", args.server_ip)

    ca.cert_pem.write_to_path("client.pem")
    cert.cert_chain_pems[0].write_to_path("server.pem")
    cert.private_key_pem.write_to_path("server.key")

    print(f"Created test certificate valid for {args.server_ip}, localhost, 127.0.0.1")
    print("Keep server.key on the SERVER laptop only.")
    print("Copy client.pem to the CLIENT laptop, next to the client scripts.")
    print("Do not commit any of the three .pem/.key files to GitHub.")


if __name__ == "__main__":
    main()
