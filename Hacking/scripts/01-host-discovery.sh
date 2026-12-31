#!/usr/bin/env bash
# ===========================================================================
# 01-host-discovery.sh
# Phase 3 - live host discovery + TCP port/service identification.
#
# DISRUPTION: low, but NOT zero. -sV sends banners/probes to every open port.
# Fragile devices (IoT, printers, NAS, older cameras) and cheap switches can
# misbehave. Rate is capped by MAX_RATE / MAX_TIMING in scope.env.
#
# Usage:
#   ./01-host-discovery.sh <cidr|ip>            # top-1000 TCP ports, gentle
#   ./01-host-discovery.sh <cidr|ip> --full     # all 65535 TCP ports, SLOW
#   ./01-host-discovery.sh <cidr|ip> --discover-only
#
# Refuses to run unless the target is inside ALLOWED_CIDRS in ../scope.env.
#
# SIDE EFFECT: writes the canonical live-host list to output/live-hosts.txt.
# 02-port-scan.sh reads that file when it is called with no arguments.
#
# Output: ../output/<timestamp>-discovery-* and ../output/<ip>-ports-*
# ===========================================================================
set -euo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/lib-scope.sh"

TARGET="${1:-}"
MODE="${2:-}"

scope_load
require_target_in_scope "$TARGET"
command -v nmap >/dev/null 2>&1 || die "nmap not installed (install: sudo apt install nmap)"

# Non-root nmap cannot do raw scans -> use TCP connect scan (-sT).
if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
  SCAN_TYPE=(-sS)          # SYN scan, needs root, half-open, quieter on apps
  PING_ARGS=(-PE -PS22,80,443,53)
else
  SCAN_TYPE=(-sT)          # connect scan, no root needed, fully logged by target
  PING_ARGS=(-PS22,80,443,53)
  warn "not root: using -sT (TCP connect). ARP-based LAN discovery will be weaker; re-run with sudo for a complete inventory."
fi

# ---------------------------------------------------------------------------
# STEP 1 - host discovery. -sn = no port scan, ping/ARP only.
#
# -n  : SKIP reverse-DNS lookups. Without this, -sn stalls for minutes on a
#       hotspot/LAN with no working rDNS, because nmap waits on each lookup.
#       DNS is passive anyway - we can resolve names later from the results.
# --max-retries 1 : one probe per host, do not wait for a slow second attempt.
# On the local subnet nmap uses ARP when it can (root), the most reliable way
# to find silent devices (IoT, TVs, phones with a firewall on).
# ---------------------------------------------------------------------------
BASE="$OUT_DIR/${STAMP}-discovery"
note "--- step 1: host discovery (-sn -n, no port probes) ---"
# --host-timeout 3s bounds the wait per host. Without root nmap cannot use
# ARP/ICMP here and falls back to TCP pings, which on a hotspot cost ~7s per
# address; that made a /24 take ~30 minutes. With the timeout a /24 is a few
# minutes. TRADE-OFF: a device slower than 3s to answer a TCP SYN is missed.
# Re-run with sudo (ARP discovery) for the authoritative inventory.
DISC_CMD=(nmap -sn -n "${PING_ARGS[@]}" -T"$MAX_TIMING" --max-retries 1 --host-timeout 3s --max-rate "$MAX_RATE" -oA "$BASE" "$TARGET")
log_header "$BASE.log" "${DISC_CMD[*]}"
printf '[*] running: %s\n' "${DISC_CMD[*]}"
"${DISC_CMD[@]}" | tee -a "$BASE.log"

LIVE="$OUT_DIR/${STAMP}-live-hosts.txt"
awk '/Status: Up/ {print $2}' "$BASE.gnmap" 2>/dev/null | sort -u > "$LIVE" || true
COUNT=$(wc -l < "$LIVE" | tr -d ' ')
note "live hosts: $COUNT  -> $LIVE"

if (( COUNT == 0 )); then
  warn "no live hosts found. Not a failure: try sudo $0 $TARGET for ARP discovery, or check the CIDR."
  exit 0
fi

# ---------------------------------------------------------------------------
# Publish the canonical host list that 02-port-scan.sh consumes.
# Also merge in any host the passive ARP cache knows about inside this target,
# because non-root nmap cannot see devices that ignore TCP pings.
# ---------------------------------------------------------------------------
if [[ -r /proc/net/arp ]]; then
  while read -r ip _hwtype flags mac _mask _dev; do
    [[ "$ip" == "IP" || -z "$ip" ]] && continue
    [[ "$flags" == "0x2" && "$mac" != "00:00:00:00:00:00" ]] || continue
    # Only fold in ARP entries that fall inside the requested target.
    if check_target_in_scope "$ip"; then
      printf '%s\n' "$ip" >> "$LIVE"
    fi
  done < /proc/net/arp
fi

sort -u -o "$LIVE" "$LIVE"
COUNT=$(wc -l < "$LIVE" | tr -d ' ')
cp -f "$LIVE" "$HOSTLIST"
note "host list written: $HOSTLIST ($COUNT host(s)) - 02-port-scan.sh will use it with no arguments"

if [[ "$MODE" == "--discover-only" ]]; then
  note "--discover-only requested: stopping before port scan."
  echo "  host list : $HOSTLIST"
  exit 0
fi

# ---------------------------------------------------------------------------
# STEP 2 - port + service scan, one host at a time.
# Deliberately serial: scanning a whole subnet at once is how you knock a
# consumer router offline.
# ---------------------------------------------------------------------------
PORTS=()   # default: nmap top 1000 TCP ports
if [[ "$MODE" == "--full" ]]; then
  PORTS=(-p-)
  cat <<'EOF'

[!] FULL PORT SCAN REQUESTED
    -p- sends ~65535 probes to EVERY listed host. On a /24 this can take hours
    and will hammer weak devices.
    - Rate stays capped at MAX_RATE from scope.env.
    - Run this only inside the agreed window, and stop if the network feels
      sluggish (video calls, IoT dropping off = your stop condition).
EOF
  read -r -p "[?] type YES to continue: " ok
  [[ "$ok" == "YES" ]] || die "aborted by operator."
fi

while IFS= read -r host; do
  [[ -n "$host" ]] || continue
  # Re-check every single host: scope is re-read before each command batch (rule 2).
  if ! check_target_in_scope "$host"; then
    warn "skipping out-of-scope host $host"
    continue
  fi

  tagname="${host//[^0-9A-Za-z._-]/_}"
  HBASE="$OUT_DIR/${STAMP}-ports-${tagname}"
  SCAN_CMD=(nmap "${SCAN_TYPE[@]}" -Pn -n -sV --version-intensity 2
            -T"$MAX_TIMING" --max-rate "$MAX_RATE" --max-retries 2
            --host-timeout 20m -oA "$HBASE" "${PORTS[@]}" "$host")
  log_header "$HBASE.log" "${SCAN_CMD[*]}"
  printf '[*] %s\n' "${SCAN_CMD[*]}"
  "${SCAN_CMD[@]}" | tee -a "$HBASE.log" || warn "nmap returned non-zero for $host (host may be filtering) - output kept for review."
done < "$LIVE"

# ---------------------------------------------------------------------------
# STEP 3 - human-readable inventory -> findings.md
# ---------------------------------------------------------------------------
INVENTORY="$OUT_DIR/${STAMP}-inventory.txt"
{
  printf '# Host inventory %s (target range: %s)\n' "$(date -Iseconds)" "$TARGET"
  for f in "$OUT_DIR/${STAMP}"-ports-*.gnmap; do
    [[ -f "$f" ]] || continue
    awk -F'\t ' '/Ports:/ {printf "%-16s %s\n", $1, $2}' "$f" \
      | sed 's|Host: ||; s| (.*)||'
  done
} > "$INVENTORY"

append_finding "$(cat <<EOF

## $(date -Iseconds) - host discovery + port scan: $TARGET
- Authorised by: ${AUTHORISED_BY} (ref ${ENGAGEMENT_ID})
- Method: nmap -sn -n (discovery) then nmap ${SCAN_TYPE[*]} -Pn -n -sV --version-intensity 2 -T${MAX_TIMING} --max-rate ${MAX_RATE} ${PORTS[*]}
- Live hosts: ${COUNT}
- Raw output: output/${STAMP}-discovery.* , output/${STAMP}-ports-*.nmap/.gnmap/.xml
- Inventory: output/${STAMP}-inventory.txt
- Host list: ${HOSTLIST}
EOF
)"

note "--- done ---"
echo "  live hosts : $LIVE"
echo "  host list  : $HOSTLIST"
echo "  inventory  : $INVENTORY"
echo "  raw nmap   : $OUT_DIR/${STAMP}-ports-*.nmap"
echo "  findings   : $FINDINGS"
