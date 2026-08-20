# Live throughput demo (iperf3) — for the viva

Generate real traffic between the router and switch so the dashboard shows live
Mbps and (optionally) fires a **congestion WARNING**. `iperf3` is already
installed on both devices.

**Devices (private IPs, stable):** RT-01 `172.31.30.125` · SW-01 `172.31.22.44`
**Edge node (jump host / backend):** `54.252.207.179`
**Congestion threshold:** 85% of the 1000 Mbps link = **850 Mbps** (`devices.yaml`).

## One-time per session: load the SSH key into the agent
```bash
ssh-add ~/.ssh/fyp-key.pem
```

## Two terminals — server on the router, client on the switch
`iperf3` is a pair: a **server** on one box, a **client** on the other. Running
the client with no server gives `Connection refused`.

**Terminal A — RT-01 (Core-Router): start the server, leave it running**
```bash
ssh -J ubuntu@54.252.207.179 ubuntu@172.31.30.125
iperf3 -s
```

**Terminal B — SW-01 (Managed-Switch): run the client**
```bash
ssh -J ubuntu@54.252.207.179 ubuntu@172.31.22.44

# CONGESTION demo (~906 Mbps each way -> >85% -> congestion WARNING fires):
iperf3 -c 172.31.30.125 --bidir -b 900M -t 300

# HEALTHY demo (busy links, no alert):
iperf3 -c 172.31.30.125 --bidir -b 150M -t 300
```
`-t 300` runs 5 min. **Ctrl+C** stops it — and the congestion alert then
auto-resolves (good to show the recovery too).

## What to expect
- Within ~1–2 s both devices show live rx/tx Mbps on the dashboard.
- Congestion mode: an alert appears in the Alerts tab; clears when you Ctrl+C.

## Troubleshooting
- **`Connection refused`** → no server running: start `iperf3 -s` on RT-01 first,
  and make sure the client runs on SW-01 (a *different* box).
- **`Connection timed out`** → the security group is blocking TCP 5201 between the
  devices: add an inbound rule Custom TCP **5201** from source **172.31.0.0/16**.
- The Elastic IP change does **not** affect this — it's on the edge node; the
  router/switch private IPs never change.

## After the demo (save credits!)
```bash
# Ctrl+C both iperf3 terminals, then in the AWS console STOP all 3 instances.
```
Credits are limited (~$7.49) — stopping when idle is what makes them last to the
viva. Everything comes back on the same addresses (Elastic IP + private IPs).
