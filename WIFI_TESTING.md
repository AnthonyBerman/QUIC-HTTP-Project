# Two-laptop HTTP/2 versus HTTP/3 test

These scripts extend your **existing** `server.py`. They run real HTTP/2 over TCP and HTTP/3 over QUIC/UDP, transferring 1,000, 100,000 and 1,000,000 bytes simultaneously over a single connection per protocol.

## Server laptop (Windows PowerShell)

1. Connect **both laptops to the same trusted Wi-Fi network or hotspot**. The hotspot must allow clients to communicate with each other.
2. From PowerShell, run `ipconfig` and find the active **Wi-Fi adapter's IPv4 address** (e.g. `192.168.1.50`, an example only).
3. In the project folder, run `\.venv\Scripts\python.exe generate_wifi_cert.py 192.168.1.50` (use your actual IP). This creates **test-only** `server.pem`, `server.key`, and `client.pem`; it replaces any previous test cert files. **Do not commit them to GitHub.**
4. Run as administrator, restricted to local subnet traffic:

   ```powershell
   New-NetFirewallRule -DisplayName "QUIC lab HTTP2" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8443 -RemoteAddress LocalSubnet -Profile Private
   New-NetFirewallRule -DisplayName "QUIC lab HTTP3" -Direction Inbound -Action Allow -Protocol UDP -LocalPort 8443 -RemoteAddress LocalSubnet -Profile Private
   ```

   Use only your own trusted private network. If Windows labels it Public, adjust to Private **only if it really is your own trusted network**; do not make broad firewall changes on campus/public networks.
5. Stop the old Hypercorn process. Start the updated listener:

   ```powershell
   .\.venv\Scripts\python.exe -m hypercorn server:app --bind 0.0.0.0:8443 --quic-bind 0.0.0.0:8443 --certfile server.pem --keyfile server.key
   ```

6. Copy **only `client.pem`** to the other laptop, next to the scripts. Do not copy `server.key`.

## Client laptop

1. Clone/copy the project. Create a virtual environment and install dependencies:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\python.exe -m pip install "httpx[http2]" aioquic
   ```

2. Put the copied `client.pem` in the project folder.
3. Replace the example IP below with the server's actual Wi-Fi IP.
4. Check TCP reachability: `Test-NetConnection 192.168.1.50 -Port 8443`. This does **not** test QUIC/UDP.
5. Run:

   ```powershell
   .\.venv\Scripts\python.exe wifi_http2.py 192.168.1.50 --runs 5
   .\.venv\Scripts\python.exe wifi_http3.py 192.168.1.50 --runs 5
   ```

The tests include a warm-up after the connection is established; measured times are for the three concurrent file downloads, **not** initial handshake time. Each new trial uses a fresh connection. Treat results as observations of this LAN and Python implementations, not proof that one protocol is always faster.

## Troubleshooting

- **Timeout for both**: Are both laptops on the same Wi-Fi network? Can they see each other? Does your hotspot isolate its clients? Is the server bound to `0.0.0.0`? Check Windows Firewall Private network rules.
- **HTTP/2 works but HTTP/3 times out**: Check the UDP port 8443 firewall rule. A TCP port test does not test UDP.
- **Certificate verify failed**: Re-run `generate_wifi_cert.py` with the server's current Wi-Fi IP, restart the server, and recopy the newly generated `client.pem`. Use that same IP in both client commands.
- **`ModuleNotFoundError`**: Install dependencies into the active venv using the commands above.
- **Both on campus Wi-Fi**: Some networks use client isolation. Use your own authorized hotspot/network instead.

## Repository hygiene

Include these in `.gitignore`:

```gitignore
.venv/
__pycache__/
*.pyc
server.key
server.pem
client.pem
```

For this assignment, do not expose the HTTPS test service to the public Internet. Stop Hypercorn and remove the temporary firewall rules after your experiment:

```powershell
Remove-NetFirewallRule -DisplayName "QUIC lab HTTP2"
Remove-NetFirewallRule -DisplayName "QUIC lab HTTP3"
```
