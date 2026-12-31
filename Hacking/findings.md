# Findings log

Engagement: **LAN device inventory, 192.168.43.0/24**
Authorised by: jay (ref 1) — operator's own Android mobile hotspot network.
Window: 2026-12-31 15:10 → 18:00 GMT
Host running the tools: jnetreloadedagain, interface eth0 (192.168.43.0/24), not root.

---

## 2026-12-31T15:33:08+00:00 — passive ARP cache read (zero packets)
- Method: read `/proc/net/arp`, filtered to ALLOWED_CIDRS
- Live hosts (ARP complete): **5**
- Host list: `output/20261231-153307-arp-live-hosts.txt`
- Detail: `output/20261231-153307-arp-passive.txt`

---

## 2026-12-31T15:41 — host discovery + port scans

### Method
- `nmap -sn -n -PS22,80,443,53 -T2 --max-retries 1 --host-timeout 3s --max-rate 200`
  (discovery; **not root**, so TCP ping only — no ARP/ICMP)
- `nmap -sT -Pn -n --top-ports 100 -T2 --max-rate 200 --max-retries 1`
  (open-port discovery, top 100 TCP)
- `nmap -sT -Pn -n -p <31 common device/service ports> -T2 --max-rate 200`
  (targeted follow-up)
- `curl -sS -m 8 -I` / `-i` for HTTP banner + header review
- MAC vendor: `/usr/share/nmap/nmap-mac-prefixes`

### Result — 5 live devices

| IP | MAC | Vendor (OUI) | Open ports (top-100 + targeted set) | Notes |
|---|---|---|---|---|
| 192.168.43.1 | c0:2e:5f:25:45:60 | not in nmap OUI db | 53, 80, 443, 5000, 49152, 49153 (21/22/23 filtered) | **Zyxel router**, web config UI + MiniUPnPd |
| 192.168.43.9 | cc:9e:a2:ab:2a:a8 | **Amazon Technologies** | 8009, 8888 | Cast (8009) open; 8888 resets on HTTP |
| 192.168.43.91 | 00:33:7a:f8:ee:10 | not in nmap OUI db | none in scanned sets | closed ports only |
| 192.168.43.176 | 00:33:7a:f8:f2:42 | not in nmap OUI db | none in scanned sets | closed ports only |
| 192.168.43.243 | aa:cf:c8:35:52:1b | locally-administered (privacy MAC) | none in scanned sets | randomised MAC — likely phone/tablet |

Note: 116 addresses in `/proc/net/arp` were `0x0` (incomplete = no ARP reply = dead).
Non-root `nmap -sn` found only 2 of the 5 hosts; the ARP cache found all 5.

### 192.168.43.1 — router detail
```
HTTP/1.1 200 OK                       # http://192.168.43.1/
Content-Type: text/html
X-Frame-Options: sameorigin
Content-Security-Policy: frame-ancestors 'self'
Strict-Transport-Security: max-age=31536000; includeSubDomains
X-Content-Type-Options: nosniff
X-XSS-Protection: 1; mode=block
<title>.::Welcome to the Web-Based Configurator::.</title>
/static/images/FaviconZyxel.png   /static/js/zyxel.js   (jquery-3.5.1, bootstrap-5.3.3)
```
```
HTTP/1.1 404 Not Found                # http://192.168.43.1:5000/
Server: OpenWrt/3.18.21 UPnP/1.1 MiniUPnPd/2.3.1
```

### Raw output
- `output/20261231-153642-scan-192.168.43.1.{nmap,gnmap,xml}` — gateway top-100
- `output/20261231-scan-rest.{nmap,gnmap,xml}` — .9/.91/.176/.243 top-100
- `output/20261231-svcset-9.{nmap,gnmap,xml}` — .9 targeted 31 ports
- `output/20261231-svcset-rest.{nmap,gnmap,xml}` — .91/.176/.243 targeted 31 ports
- `output/20261231-153307-arp-passive.txt` — full ARP cache (live + dead)
- `output/20261231-gw-svc.*` — gateway -sV attempt (timed out, no data)

### Coverage caveats
- **Not a full 65535-port scan.** 1000-port scans exceeded the per-command time
  budget on this link (>100s per host). Coverage = top 100 TCP ports + a 31-port
  common device/service set. A `sudo` run (ARP + SYN, much faster) is needed for
  a complete inventory.
- No UDP scan (not requested; UPnP/SSDP on 1900 and mDNS 5353 are UDP and would
  need `-sU`).
- Service/version detection (`-sV`) did not complete on the router: port 5000
  (MiniUPnPd) made nmap soft-match upnp/rtsp/sip and stall until host timeout.
  Version info above came from HTTP banners instead.

## 2026-12-31T16:00:52+00:00 - port + service scan: 192.168.43.1
- Authorised by: jay (ref 1)
- Method: nmap -sT -Pn -n --top-ports 100, then targeted common ports, then -sV on open ports
- Rate: -T2, max 200 pps
- Open TCP ports: 53,80,443,5000,49152,49153
- Services:

- Raw output: output/20261231-155953-scan-192.168.43.1.* , output/20261231-155953-common-192.168.43.1.* , output/20261231-155953-svc-192.168.43.1.*

## 2026-12-31T16:01:45+00:00 - port scan: 192.168.43.176
- Authorised by: jay (ref 1)
- Method: nmap -sT -Pn -n --top-ports 100, then targeted common ports
- Result: **no open TCP ports**
- Raw output: output/20261231-155953-scan-192.168.43.176.* , output/20261231-155953-common-192.168.43.176.*

## 2026-12-31T16:03:49+00:00 - port + service scan: 192.168.43.1
- Authorised by: jay (ref 1)
- Method: nmap -sT -Pn -n --top-ports 100, then targeted common ports, then -sV on open ports
- Rate: -T2, max 200 pps
- Open TCP ports: 53,80,443,5000,49152,49153
- Services:

- Raw output: output/20261231-160250-scan-192.168.43.1.* , output/20261231-160250-common-192.168.43.1.* , output/20261231-160250-svc-192.168.43.1.*

## 2026-12-31T16:04:42+00:00 - port scan: 192.168.43.176
- Authorised by: jay (ref 1)
- Method: nmap -sT -Pn -n --top-ports 100, then targeted common ports
- Result: **no open TCP ports**
- Raw output: output/20261231-160250-scan-192.168.43.176.* , output/20261231-160250-common-192.168.43.176.*

## 2026-12-31T16:06:38+00:00 - port + service scan: 192.168.43.1
- Authorised by: jay (ref 1)
- Method: nmap -sT -Pn -n --top-ports 100, then targeted common ports, then -sV on open ports
- Rate: -T2, max 200 pps
- Open TCP ports: 53,80,443,5000,49152,49153
- Services:

- Raw output: output/20261231-160539-scan-192.168.43.1.* , output/20261231-160539-common-192.168.43.1.* , output/20261231-160539-svc-192.168.43.1.*

## 2026-12-31T16:08:19+00:00 - port + service scan: 192.168.43.1
- Authorised by: jay (ref 1)
- Method: nmap -sT -Pn -n --top-ports 100, then targeted common ports, then -sV on open ports
- Rate: -T2, max 200 pps
- Open TCP ports: 53,80,443,5000,49152,49153
- Services:

- Raw output: output/20261231-160721-scan-192.168.43.1.* , output/20261231-160721-common-192.168.43.1.* , output/20261231-160721-svc-192.168.43.1.*

## 2026-12-31T16:09:12+00:00 - port scan: 192.168.43.176
- Authorised by: jay (ref 1)
- Method: nmap -sT -Pn -n --top-ports 100, then targeted common ports
- Result: **no open TCP ports**
- Raw output: output/20261231-160721-scan-192.168.43.176.* , output/20261231-160721-common-192.168.43.176.*

## 2026-12-31T16:11:00+00:00 - port scan: 192.168.43.91
- Authorised by: jay (ref 1)
- Method: nmap -sT -Pn -n --top-ports 100, then targeted common ports
- Result: **no open TCP ports**
- Raw output: output/20261231-161007-scan-192.168.43.91.* , output/20261231-161007-common-192.168.43.91.*

## 2026-12-31T16:11:53+00:00 - port scan: 192.168.43.243
- Authorised by: jay (ref 1)
- Method: nmap -sT -Pn -n --top-ports 100, then targeted common ports
- Result: **no open TCP ports**
- Raw output: output/20261231-161100-scan-192.168.43.243.* , output/20261231-161100-common-192.168.43.243.*

## 2026-12-31T16:12:52+00:00 - port scan: 192.168.43.176
- Authorised by: jay (ref 1)
- Method: nmap -sT -Pn -n --top-ports 100, then targeted common ports
- Result: **no open TCP ports**
- Raw output: output/20261231-161159-scan-192.168.43.176.* , output/20261231-161159-common-192.168.43.176.*

## 2026-12-31T16:13:52+00:00 - port + service scan: 192.168.43.1
- Authorised by: jay (ref 1)
- Method: nmap -sT -Pn -n --top-ports 100, then targeted common ports, then -sV on open ports
- Rate: -T2, max 200 pps
- Open TCP ports: 53,80,443,5000,49152,49153
- Services:

- Raw output: output/20261231-161252-scan-192.168.43.1.* , output/20261231-161252-common-192.168.43.1.* , output/20261231-161252-svc-192.168.43.1.*

## 2026-12-31T16:14:41+00:00 - port + service scan: 192.168.43.1
- Authorised by: jay (ref 1)
- Method: nmap -sS -Pn -n --top-ports 100, then targeted common ports, then -sV on open ports
- Rate: -T2, max 200 pps
- Open TCP ports: 53,80,443,5000,49152,49153
- Services:

- Raw output: output/20261231-161209-scan-192.168.43.1.* , output/20261231-161209-common-192.168.43.1.* , output/20261231-161209-svc-192.168.43.1.*

## 2026-12-31T16:14:47+00:00 - port + service scan: 192.168.43.9
- Authorised by: jay (ref 1)
- Method: nmap -sT -Pn -n --top-ports 100, then targeted common ports, then -sV on open ports
- Rate: -T2, max 200 pps
- Open TCP ports: 8009,8888
- Services:

- Raw output: output/20261231-161354-scan-192.168.43.9.* , output/20261231-161354-common-192.168.43.9.* , output/20261231-161354-svc-192.168.43.9.*

---

## 2026-12-31T16:14:50+00:00 - CONSOLIDATED PORT TABLE (all devices)

Command: bash scripts/02-port-scan.sh --no-sv   (auto-loaded output/live-hosts.txt)
Coverage: top-100 TCP ports + 31 targeted common device/service ports per host.
Version detection (-sV) skipped in this pass; HTTP banners captured separately.

```
Open ports per device - 2026-12-31T16:14:47+00:00
Scope: 192.168.43.0/24 | authorised by jay (ref 1)
Rate: -T2, max 200 pps | hosts in list: 1

HOST             PORT     SERVICE            VERSION
---------------- -------- ------------------ -------
192.168.43.1     53       domain             -
192.168.43.1     80       http               -
192.168.43.1     443      https              -
192.168.43.1     5000     upnp               -
192.168.43.1     49152    -                  -
192.168.43.1     49153    -                  -
192.168.43.176   none     -                  no open TCP ports in scanned sets
192.168.43.243   none     -                  no open TCP ports in scanned sets
192.168.43.9     8009     ajp13              -
192.168.43.9     8888     sun-answerbook     -
192.168.43.91    none     -                  no open TCP ports in scanned sets
```

Machine-readable: output/port-results.tsv
Per-host raw nmap: output/*-scan-<ip>.* and output/*-common-<ip>.*

## 2026-12-31T16:15:35+00:00 - port scan: 192.168.43.176
- Authorised by: jay (ref 1)
- Method: nmap -sS -Pn -n --top-ports 100, then targeted common ports
- Result: **no open TCP ports**
- Raw output: output/20261231-161209-scan-192.168.43.176.* , output/20261231-161209-common-192.168.43.176.*

## 2026-12-31T16:16:28+00:00 - port scan: 192.168.43.243
- Authorised by: jay (ref 1)
- Method: nmap -sS -Pn -n --top-ports 100, then targeted common ports
- Result: **no open TCP ports**
- Raw output: output/20261231-161209-scan-192.168.43.243.* , output/20261231-161209-common-192.168.43.243.*

## 2026-12-31T16:17:30+00:00 - port + service scan: 192.168.43.9
- Authorised by: jay (ref 1)
- Method: nmap -sS -Pn -n --top-ports 100, then targeted common ports, then -sV on open ports
- Rate: -T2, max 200 pps
- Open TCP ports: 8009,8888
- Services:
8009/open/tcp//http//Amazon Whisperplay DIAL REST service/
8888/open/tcp//tcpwrapped///
- Raw output: output/20261231-161209-scan-192.168.43.9.* , output/20261231-161209-common-192.168.43.9.* , output/20261231-161209-svc-192.168.43.9.*

## 2026-12-31T16:18:24+00:00 - port scan: 192.168.43.91
- Authorised by: jay (ref 1)
- Method: nmap -sS -Pn -n --top-ports 100, then targeted common ports
- Result: **no open TCP ports**
- Raw output: output/20261231-161209-scan-192.168.43.91.* , output/20261231-161209-common-192.168.43.91.*
