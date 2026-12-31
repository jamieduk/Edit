#!/usr/bin/env bash
# ===========================================================================
# 00-arp-passive.sh
# Phase 2 - PASSIVE host discovery from the kernel ARP cache.
#
# Sends ZERO packets. It only reads /proc/net/arp, which the kernel populated
# from traffic that already happened (including earlier nmap runs).
#
# Why this matters: without root, nmap -sn cannot use ARP/ICMP and falls back
# to TCP pings, so it only finds hosts listening on the probed ports. Devices
# that answered ARP but have no TCP listener on those ports are invisible to
# nmap -sn. The ARP cache catches them for free.
#
# Usage: ./00-arp-passive.sh
# ===========================================================================
set -euo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/lib-scope.sh"

scope_load
[[ -r /proc/net/arp ]] || die "/proc/net/arp not readable on this host."

ARP_OUT="$OUT_DIR/${STAMP}-arp-passive.txt"
HOSTS_OUT="$OUT_DIR/${STAMP}-arp-live-hosts.txt"

note "--- passive ARP cache read (no packets sent) ---"
{
  printf '# Passive ARP cache %s (target scope: %s)\n' "$(date -Iseconds)" "${ALLOWED_CIDRS}"
  printf '# Flags: 0x2 = complete (host answered ARP). 0x0 = incomplete (no reply).\n'
  printf '%-16s %-20s %-8s %-8s %s\n' "IP" "MAC" "FLAGS" "STATE" "NOTE"
} > "$ARP_OUT"

: > "$HOSTS_OUT"

while read -r ip _hwtype flags mac _mask _dev; do
  [[ "$ip" == "IP" || -z "$ip" ]] && continue
  # Only hosts inside the authorised scope (rule 2).
  _ip_in_scope "$ip" || continue

  if [[ "$flags" == "0x2" && "$mac" != "00:00:00:00:00:00" ]]; then
    state="LIVE"
    # Second-least-significant bit of the first octet = locally administered
    # address. Randomised privacy MACs (modern iOS/Android) set this bit.
    first="${mac%%:*}"
    byte=$(( 16#${first} ))
    if (( (byte & 0x02) != 0 )); then
      note_txt="locally-administered MAC (randomised/privacy MAC)"
    else
      note_txt="globally-unique MAC"
    fi
    printf '%-16s %-20s %-8s %-8s %s\n' "$ip" "$mac" "$flags" "$state" "$note_txt" >> "$ARP_OUT"
    printf '%s\n' "$ip" >> "$HOSTS_OUT"
  else
    printf '%-16s %-20s %-8s %-8s %s\n' "$ip" "$mac" "$flags" "dead" "no ARP reply" >> "$ARP_OUT"
  fi
done < /proc/net/arp

sort -u -o "$HOSTS_OUT" "$HOSTS_OUT"
COUNT=$(wc -l < "$HOSTS_OUT" | tr -d ' ')

# Show only the live ones on the terminal; the dead entries stay in the file.
printf '%-16s %-20s %s\n' "IP" "MAC" "NOTE"
grep ' LIVE ' "$ARP_OUT" | awk '{printf "%-16s %-20s %s\n", $1, $2, $5, $6, $7, $8}' || true
note "live hosts (answered ARP): $COUNT -> $HOSTS_OUT"
note "full cache written to $ARP_OUT"

append_finding "$(cat <<EOF

## $(date -Iseconds) - passive ARP cache read (zero packets)
- Method: read /proc/net/arp, filtered to ALLOWED_CIDRS
- Live hosts (ARP complete): ${COUNT}
- Host list: output/${STAMP}-arp-live-hosts.txt
- Detail: output/${STAMP}-arp-passive.txt
EOF
)"
