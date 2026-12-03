# Two-laptop HTTP/2 versus HTTP/3 test — Windows / Wi-Fi

Use this guide with the same project and Python virtual environment as the localhost demonstration. Both clients download **1,000, 100,000, and 1,000,000 bytes concurrently**, measuring completion time after a warm-up request, with one connection per protocol and a fresh connection per trial.

## Verified troubleshooting progress

During setup, the server correctly listened on `0.0.0.0:8443`, and `Test-NetConnection 127.0.0.1 -Port 8443` succeeded on the server. The client originally could not reach the hotspot server until the Windows network profile was changed from Public to Private. Once reachable, the HTTP/2 request returned `500 Internal Server Error` because `validate_size` referenced `urllib.request` rather than Starlette's request object. The main-folder server code was corrected, and the team subsequently reported successful operation.

**No numerical Wi-Fi benchmark output has been provided for inclusion in the project report yet.** Preserve your actual runs rather than fabricating data.

## Server laptop: configure once per Wi-Fi network/IP change

1. Connect the laptops to **your own trusted hotspot or LAN**. The network must allow client-to-client communication.
2. Find the server's _active Wi-Fi adapter_ IP: `ipconfig`. In one of our earlier runs, the server IP was `172.20.10.3` and the client IP was `172.20.10.2`. These addresses may change.
3. Find the correct Wi-Fi adapter name and security category:

   ```powershell
   Get-NetConnectionProfile
   ```

   In our setup, the active adapter was called **`Wi-Fi 2`**, not `Wi-Fi`, so the command with `-InterfaceAlias "Wi-Fi"` failed. If you control and trust this network and its profile is `Public`, run an elevated PowerShell session:

   ```powershell
   Set-NetConnectionProfile -InterfaceAlias "Wi-Fi 2" -NetworkCategory Private
   ```

   Substitute the actual adapter name from `Get-NetConnectionProfile`; don't change unrelated interfaces (such as a VPN). If your connection is not trusted, do not switch it to Private.

4. Generate a fresh test certificate **matching the actual server IP**:

   ```powershell
   .\.venv\Scripts\python.exe generate_wifi_cert.py 172.20.10.3
   ```

   Replace the example IP above. This writes `server.pem`, `server.key`, and `client.pem`. Keep `server.key` private and out of GitHub. Copy **only `client.pem`** to the client laptop; if the IP changes, regenerate and recopy it.

5. Allow local-subnet access to port 8443, in **Administrator PowerShell**:

   ```powershell
   New-NetFirewallRule -DisplayName "QUIC Lab HTTP2" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8443 -RemoteAddress LocalSubnet -Profile Private
   New-NetFirewallRule -DisplayName "QUIC Lab HTTP3" -Direction Inbound -Action Allow -Protocol UDP -LocalPort 8443 -RemoteAddress LocalSubnet -Profile Private
   ```

   Run these only if equivalent rules aren't already present. Check using `Get-NetFirewallRule -DisplayName "QUIC Lab HTTP*"`. We previously observed duplicate HTTP/3 rules; don't add more duplicates.

6. From the **project root**, start the server:

   ```powershell
   .\.venv\Scripts\python.exe -m hypercorn server:app --bind 0.0.0.0:8443 --quic-bind 0.0.0.0:8443 --certfile server.pem --keyfile server.key
   ```

   Leave it running. Confirm with `Get-NetTCPConnection -LocalPort 8443 -State Listen`; `0.0.0.0` means the server accepts traffic on available IPv4 interfaces. Verify the current main-folder module with `.\.venv\Scripts\python.exe -c "import server; print(server.__file__)"`.

## Client laptop

1. Clone the GitHub repository and install requirements inside the project's `.venv`:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

2. Put the copied `client.pem` in the project root.
3. **Use the real server IP**, not an illustrative address from an earlier instruction. For example, using the IP from our tests:

   ```powershell
   Test-NetConnection 172.20.10.3 -Port 8443
   .\.venv\Scripts\python.exe wifi_http2.py 172.20.10.3 --runs 5
   .\.venv\Scripts\python.exe wifi_http3.py 172.20.10.3 --runs 5
   ```

   Replace `172.20.10.3` if the address has changed. `Test-NetConnection` tests TCP, not UDP. For HTTP/3, the proof is the client actually negotiating `h3` and receiving correct bytes.

4. Save the terminal output from **both** protocols, including individual run totals and the reported averages. These are necessary for the results slide.

## Troubleshooting, in diagnostic order

| Symptom                            | What it usually means                                      | What to check                                                                                                                                                                     |
| ---------------------------------- | ---------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `TcpTestSucceeded: False`          | Server unreachable on TCP 8443                             | Actual server IP, Hypercorn listener, Windows firewall Private profile, hotspot client isolation.                                                                                 |
| Connecting to `192.168.1.50` fails | The IP may be only an example, not the server IP           | Use `ipconfig` on the server; our test used `172.20.10.3`.                                                                                                                        |
| `500 Internal Server Error`        | Request reached the server, but code failed                | Inspect server terminal traceback. Fix main `server.py`: use `def validate_size(request)` and `request.path_params["size"]`, not `from urllib import request`. Restart Hypercorn. |
| Certificate verification fails     | CA file or certificate subject doesn't match the server IP | Regenerate with `generate_wifi_cert.py <actual-ip>`, restart server, replace client's `client.pem`.                                                                               |
| HTTP/2 works but HTTP/3 hangs      | UDP connectivity may be blocked                            | Check inbound UDP 8443 on server, listener and network client isolation. TCP connectivity alone does not verify QUIC.                                                             |
| `ModuleNotFoundError`              | Python virtual environment or package missing              | Run `.\.venv\Scripts\python.exe -m pip install -r requirements.txt` from the project root.                                                                                        |

## Fair experiment and write-up

Run both protocols in the same Wi-Fi conditions, with the **same file sizes**, one shared connection each, an initial warm-up, and multiple trials. Report averages, preferably alongside a range or median. The scripts measure post-warm-up request completion time rather than a full cold-start handshake. Do not assert HTTP/3 is always faster or that your tests demonstrate packet-loss recovery.

## Security and cleanup

These rules are for a **trusted private LAN only**. Do not open the test server to the public Internet or test others' traffic. When done, stop Hypercorn and remove only the lab rules:

```powershell
Get-NetFirewallRule -DisplayName "QUIC Lab HTTP*" | Remove-NetFirewallRule
```

If you changed a network's profile to Private specifically for this experiment, you can change it back to Public after testing:

```powershell
Set-NetConnectionProfile -InterfaceAlias "Wi-Fi 2" -NetworkCategory Public
```

Use the current correct alias. Generated development cert files must remain excluded from GitHub (`server.key`, `server.pem`, `client.pem`).
