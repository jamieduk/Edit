# LAN device inventory — authorised testing toolkit

Everything in this folder is for scanning **networks you own or hold written
permission to test**. Every script refuses to run until `scope.env` proves
authorisation and the current time is inside the engagement window.

## Files

| Path | Purpose |
|---|---|
| `scope.env` | **The authorisation record.** Fill this in first. Everything reads it. |
| `scripts/lib-scope.sh` | Scope enforcement (CIDR maths), window check, logging, host-list loader. No traffic. |
| `scripts/00-arp-passive.sh` | **Zero packets.** Reads `/proc/net/arp` to find hosts nmap can't see. |
| `scripts/01-host-discovery.sh` | Live host discovery. Writes `output/live-hosts.txt` for `02`. |
| `scripts/02-port-scan.sh` | Per-device port scan + optional version ID. Builds the port table. |
| `scripts/03-dhcp-lease-parse.sh` | **Zero packets.** Parses a router DHCP lease table to name devices. |
| `scripts/04-rebuild-table.sh` | **Zero packets.** Rebuilds the port table from gnmap files already on disk. |
| `pentest-progress.md` | Running checklist so the job resumes after interruption. |
| `findings.md` | Timestamped log of every command + result (evidence). |
| `changes.txt` | What was created/changed and why. |
| `output/` | Raw nmap output, ARP dumps, port table, lease correlation. |
| `output/port-summary.txt` | **The table you want** — open ports per device, human readable. |
| `output/port-results.tsv` | Same data, machine readable, accumulates across runs. |
| `output/live-hosts.txt` | Canonical host list handed from `01` to `02`. |

## Before you scan anything

1. Edit `scope.env`. Fill in `AUTHORISED_BY`, `ENGAGEMENT_ID`, `ALLOWED_CIDRS`,
   `WINDOW_START`, `WINDOW_END`. Blank = scripts abort.
2. Find your own subnets first:
   ```bash
   ip -brief addr        # your interfaces
   ip route              # your local subnets
   ```
   Only those subnets (minus anything you don't own) belong in `ALLOWED_CIDRS`.
   Put anything you must not touch (ISP gateway, flatmate's NAS) in `DENIED_CIDRS`.
3. Make scripts executable:
   ```bash
   chmod +x scripts/*.sh
   ```

## The normal workflow

```bash
cd Hacking

# 1. Zero-packet look at what the kernel already knows
bash scripts/00-arp-passive.sh

# 2. Host discovery -> writes output/live-hosts.txt
sudo bash scripts/01-host-discovery.sh 192.168.43.0/24

# 3. Port scan EVERY host in that list (no argument needed)
sudo bash scripts/02-port-scan.sh

# 4. Name the anonymous devices (paste the router's DHCP table into a file)
bash scripts/03-dhcp-lease-parse.sh ~/leases.txt

# 5. Rebuild the table from existing scan data (zero packets, no rescan)
bash scripts/04-rebuild-table.sh
```

`02-port-scan.sh` with **no arguments** reads `output/live-hosts.txt`. You can
also pass a single IP (`sudo bash scripts/02-port-scan.sh 192.168.43.1`).

### Useful flags

```bash
# 01
sudo bash scripts/01-host-discovery.sh 192.168.43.0/24 --discover-only   # no port probes
sudo bash scripts/01-host-discovery.sh 192.168.43.0/24 --full           # all 65535 ports, prompts

# 02
sudo bash scripts/02-port-scan.sh --no-sv              # skip slow banner grabbing
sudo bash scripts/02-port-scan.sh --top-ports 100      # default
sudo bash scripts/02-port-scan.sh 192.168.43.1 --full  # one host, all 65535 ports, prompts

# 03
bash scripts/03-dhcp-lease-parse.sh -                  # read leases from stdin
cat leases.txt | bash scripts/03-dhcp-lease-parse.sh -
```

`sudo` matters: as root nmap uses ARP for discovery (finds silent IoT/TV/phone
devices) and SYN scans. Without root it falls back to TCP connect scans, which
are much slower and **miss devices that don't answer TCP pings**.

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

## Interrupting and resuming

`02-port-scan.sh` rewrites `output/port-summary.txt` after **every host**, and
accumulates results in `output/port-results.tsv`. If you Ctrl-C halfway, the
table is already there — just re-run it and the missing hosts get filled in.

## Tools

Installed and used here: `nmap`, `dig`, `curl`, `openssl`, `nc`, `wget`,
`arp-scan`, `whois`, `fping`, `nbtscan`, `masscan`.

Notes on the extras:

- **`arp-scan`** needs `CAP_NET_RAW` (i.e. `sudo`). Unprivileged it fails with
  `pcap_activate: ... CAP_NET_RAW may be required`. As root it is the best LAN
  discovery tool: fast, low-impact, reports MAC vendors.
- **`masscan` is NOT recommended** for a home LAN — it is designed for speed
  and will overwhelm consumer switches. Use nmap `-sS` as root instead.
- **`fping`** is handy for a fast live-host sweep, but it sends ICMP which
  firewalled devices ignore; ARP is more reliable on a local subnet.

If a tool is missing the scripts skip it gracefully with a warning rather than
failing.

## Sandbox allowlist (if running under an AI sandbox)

Add these to *AI Settings → Sandbox* so the scripts can be run from the editor:
`nmap`, `arp-scan`, `whois`, `fping`, `masscan`, `nbtscan`.

Also useful: `bash`, `cat`, `ls`, `grep`, `awk`, `sort`, `date`, `curl`,
`openssl`, `sed`, `tr`, `cut`, `head`, `tail`, `wc`, `mktemp`.

`sudo` is **blocked** by the sandbox — run the `sudo` commands yourself in a
normal terminal. That is why root-only paths (ARP discovery, SYN scan) were
not exercised by the assistant.
