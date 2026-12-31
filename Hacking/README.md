# LAN device inventory — authorised testing toolkit

Everything in this folder is for scanning **networks you own or hold written
permission to test**. Every script refuses to run until `scope.env` proves
authorisation and the current time is inside the engagement window.

## Files

| Path | Purpose |
|---|---|
| `scope.env` | **The authorisation record.** Fill this in first. Everything reads it. |
| `scripts/lib-scope.sh` | Scope enforcement (CIDR maths), window check, logging. No traffic. |
| `scripts/01-host-discovery.sh` | Live host discovery + port/service scan. Rate-limited. |
| `pentest-progress.md` | Running checklist so the job resumes after interruption. |
| `findings.md` | Created on first run; timestamped log of every command + result. |
| `output/` | Created on first run; raw nmap output (`.nmap`, `.gnmap`, `.xml`). |

## Before you scan anything

1. Edit `scope.env`. Fill in `AUTHORISED_BY`, `ENGAGEMENT_ID`, `ALLOWED_CIDRS`,
   `WINDOW_START`, `WINDOW_END`. Blank = scripts abort.
2. Find your own subnets first:
   ```bash
   ip -brief addr        # your interfaces
   ip route              # your local subnets
   ```
   Only those subnets (minus anything you don't own) belong in `ALLOWED_CIDRS`.
3. Make scripts executable:
   ```bash
   chmod +x scripts/*.sh
   ```

## Run

```bash
cd scripts

# Gentle default: discover hosts, then top-1000 TCP ports + service versions
sudo ./01-host-discovery.sh 192.168.1.0/24

# Discovery only (no port probes at all — zero banner grabbing)
sudo ./01-host-discovery.sh 192.168.1.0/24 --discover-only

# All 65535 ports — SLOW, prompts for confirmation, still rate-capped
sudo ./01-host-discovery.sh 192.168.1.0/24 --full
```

`sudo` matters: as root nmap can use ARP for discovery (finds silent IoT/TV/phone
devices) and SYN scans. Without root it falls back to TCP connect scans and the
inventory will be incomplete.

## What the scans do to your network

- `-sn`: ARP/ping only. No port probes. Safe.
- `-sV --version-intensity 2`: sends a short banner probe to **each open port**.
  This is the noisy part. Weak devices (cheap IP cameras, older printers, NAS
  boxes, unmanaged switches) can reboot or drop off the network.
- `-T2 --max-rate 200`: deliberately slow. Slow is the point.
- Hosts are scanned **serially**, never in parallel. A /24 will take a while.

**Stop conditions:** devices dropping offline, video calls stuttering, the router
becoming unresponsive, or anything on the network behaving oddly → Ctrl-C and
note it in `pentest-progress.md`.

## Missing tools?

sudo apt install -y arp-scan whois fping masscan nbtscan nbtscan


Installed: `nmap`, `dig`, `arp-scan`, `whois`, `fping`, `masscan`, `nbtscan`.

Add to allow sandbox list in AI Settings the following
nmap
arp-scan
whois
fping
masscan
nbtscan


```
`masscan` is **not** recommended here — it is designed for speed and will
overwhelm consumer switches. `arp-scan` is the better LAN tool: it is fast,
low-impact, and reports the MAC vendor of every device.
