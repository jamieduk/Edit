#!/usr/bin/env bash
# ===========================================================================
# 03-dhcp-lease-parse.sh
# Phase 2 - correlate the router's DHCP lease table with what we discovered.
#
# Sends ZERO packets. You paste/save the lease table from the router admin UI
# (or point it at a dnsmasq.leases file) and this resolves the anonymous
# "unknown OUI" devices to real hostnames.
#
# Usage:
#   ./03-dhcp-lease-parse.sh <lease-file>
#   cat leases.txt | ./03-dhcp-lease-parse.sh -
#
# Where to get the lease file:
#   - Zyxel router: http://<gateway>/ -> System Status / DHCP Table, copy-paste
#     the table into a text file.
#   - OpenWrt/dnsmasq: /tmp/dhcp.leases or /var/lib/misc/dnsmasq.leases
#     (format: <expiry> <mac> <ip> <hostname> <client-id>)
#
# Understands both the dnsmasq lease format and loose copy-pasted router tables
# (anything with an IP and/or a MAC on a line).
# ===========================================================================
set -euo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/lib-scope.sh"

SRC="${1:-}"

scope_load

if [[ -z "$SRC" ]]; then
  die "usage: $0 <lease-file>   (use - to read stdin)"
fi
if [[ "$SRC" == "-" ]]; then
  RAW="$(cat)"
else
  [[ -r "$SRC" ]] || die "cannot read lease file: $SRC"
  RAW="$(cat "$SRC")"
fi
[[ -n "$RAW" ]] || die "lease file is empty"

OUI_DB="/usr/share/nmap/nmap-mac-prefixes"
[[ -r "$OUI_DB" ]] || warn "OUI database not readable at $OUI_DB - vendor column will be blank"

# --- extract ip / mac / hostname from each line -----------------------------
# Records are written as: ip <TAB> mac <TAB> hostname
RECORDS="$(mktemp)"
trap 'rm -f "$RECORDS"' EXIT
: > "$RECORDS"

# Token that is not an IP, not a MAC, not a bare number/date/header word.
_is_hostname_like() {
  local t="$1"
  [[ "$t" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] && return 1          # IP
  [[ "$t" =~ ^([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}$ ]] && return 1    # MAC
  [[ "$t" =~ ^[0-9]+$ ]] && return 1                                # bare number
  [[ "$t" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2} ]] && return 1             # date
  [[ "$t" =~ ^[0-9:]{4,}$ ]] && return 1                            # time
  # dnsmasq writes "*" when a client gave no hostname. It must never be
  # treated as a name - and must never reach a glob (see the read -ra below).
  [[ "$t" == "*" ]] && return 1
  # Common table headers / states that are not hostnames.
  case "${t,,}" in
    dhcp|lease|leases|expires|expiry|expire|dynamic|static|client|clientid|id|\
    name|hostname|host|address|ip|mac|type|state|interface|remaining|active|\
    enabled|unknown|bound|offered|none|null|n/a) return 1 ;;
  esac
  [[ "$t" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || return 1
  (( ${#t} >= 2 )) || return 1
  return 0
}

while IFS= read -r line; do
  [[ -n "${line// /}" ]] || continue

  # Normalise separators so tabs/commas/pipes behave like spaces.
  clean="$(printf '%s' "$line" | tr '\t,|' '   ')"

  ip="$(printf '%s' "$clean" | grep -oE '([0-9]{1,3}\.){3}[0-9]{1,3}' | head -1 || true)"
  [[ -n "$ip" ]] || continue

  mac="$(printf '%s' "$clean" | grep -oiE '([0-9a-f]{2}:){5}[0-9a-f]{2}' | head -1 || true)"
  mac="${mac,,}"

  # Hostname: first remaining token that looks like a name.
  # NOTE: use read -ra to split, NOT "for tok in $clean". Unquoted word
  # splitting performs pathname expansion, so dnsmasq's "*" (meaning "no
  # hostname") would expand to the files in the current directory and get
  # picked up as the hostname. read -ra never globs.
  name=""
  read -ra toks <<< "$clean"
  for tok in "${toks[@]}"; do
    [[ "$tok" == "$ip" ]] && continue
    [[ -n "$mac" && "${tok,,}" == "$mac" ]] && continue
    if _is_hostname_like "$tok"; then name="$tok"; break; fi
  done

  printf '%s\t%s\t%s\n' "$ip" "${mac:--}" "${name:--}" >> "$RECORDS"
done <<< "$RAW"

TOTAL=$(wc -l < "$RECORDS" | tr -d ' ')
(( TOTAL > 0 )) || die "no IP addresses found in the input - is this really a DHCP lease table?"

# --- scope filter + vendor lookup -------------------------------------------
OUT="$OUT_DIR/${STAMP}-dhcp-leases.txt"
{
  printf 'DHCP lease correlation - %s\n' "$(date -Iseconds)"
  printf 'Source: %s | scope: %s | authorised by %s (ref %s)\n\n' \
    "$([[ "$SRC" == "-" ]] && echo stdin || echo "$SRC")" "$ALLOWED_CIDRS" "$AUTHORISED_BY" "$ENGAGEMENT_ID"
  printf '%-16s %-20s %-22s %s\n' "IP" "MAC" "VENDOR" "HOSTNAME"
  printf '%-16s %-20s %-22s %s\n' "----------------" "--------------------" "----------------------" "----------------"
  sort -t$'\t' -k1,1V "$RECORDS" | while IFS=$'\t' read -r ip mac name; do
    # Rule 2: never report on addresses outside the authorised scope.
    _ip_in_scope "$ip" || continue
    vendor="-"
    if [[ "$mac" != "-" && -r "$OUI_DB" ]]; then
      prefix="$(printf '%s' "$mac" | cut -d: -f1-3 | tr -d ':' | tr 'a-f' 'A-F')"
      vendor="$(grep -i "^${prefix}" "$OUI_DB" 2>/dev/null | awk '{print $2}' | paste -sd' ' - || true)"
      [[ -n "$vendor" ]] || vendor="(unknown OUI)"
      # Locally-administered bit = randomised/privacy MAC.
      first="${mac%%:*}"
      if (( (16#${first} & 0x02) != 0 )); then
        vendor="PRIVACY MAC / ${vendor}"
      fi
    fi
    printf '%-16s %-20s %-22s %s\n' "$ip" "$mac" "$vendor" "$name"
  done
} > "$OUT"

# --- cross-reference with the scan results ----------------------------------
IN_SCAN="$OUT_DIR/port-results.tsv"
CROSS=""
if [[ -r "$IN_SCAN" ]]; then
  CROSS="$OUT_DIR/${STAMP}-dhcp-vs-scan.txt"
  {
    printf 'DHCP leases vs scanned hosts - %s\n\n' "$(date -Iseconds)"

    printf 'In DHCP but NOT in the port scan (device offline / not answering):\n'
    found=0
    while IFS=$'\t' read -r ip _mac _name; do
      _ip_in_scope "$ip" || continue
      if ! grep -qF "$ip"$'\t' "$IN_SCAN" 2>/dev/null; then
        printf '  - %s\n' "$ip"
        found=1
      fi
    done < "$RECORDS"
    (( found == 0 )) && printf '  (none)\n'

    printf '\nScanned but NOT in the DHCP leases (static IP, or lease expired):\n'
    found=0
    while IFS= read -r ip; do
      [[ -n "$ip" ]] || continue
      if ! grep -qF "$ip"$'\t' "$RECORDS" 2>/dev/null; then
        printf '  - %s\n' "$ip"
        found=1
      fi
    done < <(cut -f1 "$IN_SCAN" | sort -u)
    (( found == 0 )) && printf '  (none)\n'
  } > "$CROSS"
fi

note "=============================================================="
note "DHCP LEASES (in scope)"
note "=============================================================="
cat "$OUT"
if [[ -n "$CROSS" ]]; then
  note "--- correlation with scan results ---"
  cat "$CROSS"
fi

append_finding "$(cat <<EOF

## $(date -Iseconds) - DHCP lease correlation (zero packets)
- Method: parsed operator-supplied lease table, filtered to ALLOWED_CIDRS
- Output: output/${STAMP}-dhcp-leases.txt
$( [[ -n "$CROSS" ]] && printf -- '- Correlation: output/%s-dhcp-vs-scan.txt\n' "$STAMP" )
- Purpose: resolve anonymous devices (unknown OUI / privacy MAC) to hostnames
EOF
)"

note "saved: $OUT"
[[ -n "$CROSS" ]] && note "correlation: $CROSS"
