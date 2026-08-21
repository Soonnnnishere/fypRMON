# Deploying the RMON backend to EC2 (self-signed HTTPS)

Goal: run the FastAPI backend on a **dedicated Ubuntu EC2 instance** with an **Elastic IP**,
polling the router/switch over SNMP, and have the iOS app talk to it over **HTTPS
(self-signed cert)** in Live mode.

**Architecture after this:**
```
iPhone (Live) ──https──▶ Backend EC2 (Elastic IP :8443) ──SNMPv3/ICMP──▶ Router + Switch EC2
```

You do the AWS console + SSH steps; the repo provides the scripts (`deploy/`). Placeholders:
`<ELASTIC_IP>` = the backend's Elastic IP once allocated.

---

## Step 1 — Provision the backend instance (AWS console)
1. **EC2 → Launch instance**: Ubuntu Server **24.04 LTS**, type **t3.micro** (free-tier ok),
   your existing key pair.
2. **Network**: same VPC as the router/switch boxes (so the backend can reach them; simplest).
3. Launch, then **EC2 → Elastic IPs → Allocate**, and **Associate** it with this instance.
   That address is your `<ELASTIC_IP>`.

## Step 2 — Security groups
On the **backend** instance's security group (inbound):
| Type | Port | Source | Why |
|---|---|---|---|
| SSH | 22 | your IP | you administer it |
| Custom TCP | **8443** | your phone's network (or 0.0.0.0/0 for demo) | iOS → backend HTTPS |

On the **router & switch** security groups (inbound) — allow the backend to poll them:
| Type | Port | Source | Why |
|---|---|---|---|
| Custom UDP | **161** | backend SG (or its private IP) | SNMP |
| All ICMP - IPv4 | — | backend SG | ping |

> If the backend is in the same VPC, prefer the devices' **private** IPs in `devices.yaml`
> and allow the backend's security group as the source — cleaner than public IPs.

## Step 3 — Install the backend (SSH)
```bash
ssh -i <your-key>.pem ubuntu@<ELASTIC_IP>

sudo apt-get update
sudo apt-get install -y python3.12-venv python3-pip git

sudo mkdir -p /opt/rmon && sudo chown ubuntu /opt/rmon
git clone https://github.com/Soonnnnishere/fypRMON.git /opt/rmon/repo
cd /opt/rmon/repo/backend

python3 -m venv .venv
./.venv/bin/pip install --upgrade pip
./.venv/bin/pip install -r requirements.txt
```

## Step 4 — Device inventory (`devices.yaml` is git-ignored, so create it)
```bash
cp app/devices.example.yaml app/devices.yaml
nano app/devices.yaml   # set the real router/switch IPs (private IPs if same VPC)
```
(Same SNMPv3 authPriv creds: `rmon_admin` / SHA `fyp12345` / AES `fyp12345`.)

Quick reachability check from the backend box:
```bash
./.venv/bin/python - <<'PY'
from app.config import load_config; from app.monitors.snmp import poll_interface; from pathlib import Path
for d in load_config(Path("app/devices.yaml")).devices:
    i=d.primary_interface
    print(d.device_id, poll_interface(d.ip_address, snmp=d.snmp, if_index=i.if_index, port=d.snmp.port)["oper_status"])
PY
```

## Step 5 — Self-signed TLS cert (Elastic IP baked in as SAN)
```bash
sudo mkdir -p /opt/rmon/certs && sudo chown ubuntu /opt/rmon/certs
bash deploy/gen-cert.sh <ELASTIC_IP> /opt/rmon/certs
```
Note the printed **SHA-256 fingerprint** (optional, for cert pinning).

## Step 6 — Enable unprivileged ICMP (REQUIRED — poller runs as non-root)
The backend runs as `ubuntu` (not root) and pings devices with `icmplib`
(`privileged=False`), which uses ICMP **datagram** sockets. Those need the user's
group inside `net.ipv4.ping_group_range`, which defaults to `1 0` (disabled) and
**resets on every reboot**. Without this, devices show OFFLINE even though the box
can `ping` them (the OS `ping` is setuid-root; the backend isn't). Make it persistent:
```bash
echo "net.ipv4.ping_group_range = 0 2147483647" | sudo tee /etc/sysctl.d/99-rmon-icmp.conf
sudo sysctl --system      # apply now (also survives reboots via the file above)
```

## Step 7 — JWT secret + run as a service
```bash
# strong secret (required off-localhost)
echo "RMON_JWT_SECRET=$(python3 -c 'import secrets;print(secrets.token_hex(32))')" | sudo tee /etc/rmon.env

# install the systemd unit (fill placeholders)
sudo cp deploy/rmon-backend.service /etc/systemd/system/rmon-backend.service
sudo sed -i "s#__USER__#ubuntu#g; s#__BACKEND_DIR__#/opt/rmon/repo/backend#g; s#__CERTS_DIR__#/opt/rmon/certs#g" \
    /etc/systemd/system/rmon-backend.service

sudo systemctl daemon-reload
sudo systemctl enable --now rmon-backend
sudo systemctl status rmon-backend --no-pager
journalctl -u rmon-backend -f     # live logs (Ctrl-C to stop)
```

## Step 8 — Verify the backend over HTTPS
From your Mac:
```bash
curl -k https://<ELASTIC_IP>:8443/health          # -k = accept self-signed → {"status":"ok"}
curl -k -X POST https://<ELASTIC_IP>:8443/auth/login \
     -H 'Content-Type: application/json' -d '{"username":"admin","password":"admin123"}'
```

## Step 9 — Point the iOS app at it (self-signed trust)
Two edits in the Xcode app, then rebuild:

**8a. Base URL** — `ios/RMONDashboard/RMONDashboard/APIClient.swift`, `APIConfig`:
```swift
enum APIConfig {
    static let backendHost = "<ELASTIC_IP>"
    static let baseURL = URL(string: "https://\(backendHost):8443")!
}
```

**8b. Trust the self-signed cert** — a self-signed cert isn't in the system trust store, so
`URLSession` will reject it unless the app explicitly trusts it for this host. Add a delegate
and use it for the client's session (replace `URLSession.shared`):
```swift
final class SelfSignedTrust: NSObject, URLSessionDelegate {
    func urlSession(_ s: URLSession, didReceive c: URLAuthenticationChallenge,
        completionHandler done: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        guard c.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust,
              c.protectionSpace.host == APIConfig.backendHost,
              let trust = c.protectionSpace.serverTrust
        else { done(.performDefaultHandling, nil); return }
        done(.useCredential, URLCredential(trust: trust))   // accept our backend's self-signed cert
    }
}
// in LiveDataSource / APIClient: build the session once with the delegate
private let session = URLSession(configuration: .default, delegate: SelfSignedTrust(), delegateQueue: nil)
// ...and call session.data(for:) instead of URLSession.shared.data(for:)
```

**8c. ATS** (only if the handshake is still blocked): in the target's **Info** tab add
`App Transport Security Settings → Allow Arbitrary Loads = YES` (demo-grade; state it as a
known limitation in your writeup — a real deployment would use a domain + a CA-signed cert).

Rebuild (Cmd+R), flip to **Live**, log in `admin`/`admin123` → you should see both devices
ONLINE, served from EC2 over HTTPS.

---

## Step 10 — Push notifications (APNs) — for TC04

Critical alerts push to the iPhone via APNs (token-based `.p8` auth, `app/notifier.py`).
**If APNs env is unset, `send_push` is a silent no-op** — so this must be configured.

**Apple side (needs a *paid* Developer account):**
1. developer.apple.com → **Keys** → create a key with **Apple Push Notifications service (APNs)**;
   Environment = **Sandbox** (or Sandbox & Production), Team Scoped. Download `AuthKey_<KeyID>.p8`
   (one-time). The 10-char Key ID is the filename.
2. Xcode → target → **Signing & Capabilities → + Capability → Push Notifications** (creates the
   `aps-environment=development` entitlement). A development build uses the APNs **sandbox** host.

**Server side:**
```bash
scp AuthKey_<KeyID>.p8 ubuntu@<eip>:/opt/rmon/certs/     # *.p8 is gitignored — keep it secret
sudo chmod 600 /opt/rmon/certs/AuthKey_<KeyID>.p8
# append to /etc/rmon.env:
#   APNS_KEY_PATH=/opt/rmon/certs/AuthKey_<KeyID>.p8
#   APNS_KEY_ID=<KeyID>          # = filename's 10 chars
#   APNS_TEAM_ID=<TeamID>        # Xcode DEVELOPMENT_TEAM / Membership team id
#   APNS_TOPIC=<bundle id>       # e.g. fyp.RMONDashboard
#   APNS_ENV=sandbox             # development entitlement -> sandbox APNs host
sudo systemctl restart rmon-backend
```
The app registers its device token to `POST /apns/register` after login (Live mode); the poller
then pushes each NEW critical alert once (deduped via `alerts.notified`). A quick delivery check:
a direct POST to `https://api.sandbox.push.apple.com/3/device/<token>` returning **HTTP 200** = delivered.

## Troubleshooting
- **`curl -k .../health` hangs** → backend SG isn't allowing 8443 from your IP, or the service
  isn't up (`sudo systemctl status rmon-backend`, `journalctl -u rmon-backend`).
- **Devices show OFFLINE from EC2** → most commonly the poller can't send ICMP: the backend
  runs as non-root and needs `net.ipv4.ping_group_range` opened (Step 6) — it resets to the
  locked-down default on every reboot, so a restarted edge node silently marks everything
  OFFLINE even though the box can `ping` them. Also check the *device* security groups allow
  UDP 161 / ICMP from the backend, and that `devices.yaml` uses **private** IPs (same VPC).
  Diagnose on the box: `.venv/bin/python -c "from icmplib import ping; print(ping('<priv-ip>', privileged=False).is_alive)"` — a `SocketPermissionError` means Step 6 wasn't applied.
- **Throughput reads jump between 0 and ~3× under load** → you're polling faster than
  the device `snmpd` refreshes its interface-counter cache (net-snmp caches ifTable/ifXTable
  for ~3s; a poll only sees a new value every ~3s, so a 1s interval reads stale-then-jump).
  Set `polling_interval_seconds` in `devices.yaml` to match the agent cache (**3.0** works
  for stock net-snmp). The backend uses 64-bit HC counters (ifHCInOctets) so this is a cache
  artifact, not counter wrap.
- **iOS "cannot connect / TLS error"** → `backendHost` must exactly equal the IP in the cert's
  SAN (Step 5); confirm the delegate is actually wired into the session used for requests.
- **401 on data endpoints** → expected until you log in; get a token via `/auth/login`.

## Security notes (for the viva)
- Self-signed + app-side trust is encrypted but not CA-validated — fine for a demo, called out
  as a limitation. Production: a domain name + Let's Encrypt (Caddy) for a real cert, no ATS
  exception, no in-app trust override.
- `RMON_JWT_SECRET` is now set (Step 7) — the public dev fallback is NOT used on EC2.
- Remove the demo-only plaintext `password` column before any real deployment.
