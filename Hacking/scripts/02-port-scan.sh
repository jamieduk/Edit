#!/usr/bin/env bash
# ===========================================================================
# 02-port-scan.sh
# Phase 3 - open-port discovery per device, then optional service/version ID.
#
# Stage order is deliberate: the port table is built from the FAST plain scans
# (stages 1+2) so you always get a complete, readable answer. The slow -sV
# stage (stage 3) only enriches that table with version strings, and is
# allowed to fail without losing anything.
#
# DISRUPTION: moderate. Every open port gets a banner probe in stage 3.
# Rate is capped by MAX_RATE / MAX_TIMING from scope.env.
#
# Usage:
#   ./02-port-scan.sh                      # scan EVERY host in output/live-hosts.txt
#   ./02-port-scan.sh <ip>                 # scan one host
#   ./02-port-scan.sh <ip> --top-ports 100
#   ./02-port-scan.sh <ip> --full          # all 65535 ports, SLOW, prompts
#   ./02-port-scan.sh --no-sv              # skip version detection entirely
#
# With no host argument it reads the host list written by 01-host-discovery.sh.
# Results accumulate in output/port-results.tsv, so an interrupted run can
# simply be re-run to fill in the hosts that were missed.
#
# Refuses to scan anything outside ALLOWED_CIDRS in ../scope.env.
# ===========================================================================
set -euo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/lib-scope.sh"

TARGET="${1:-}"
MODE="${2:-}"
TOPPORTS="100"
DO_SV=1

scope_load
command -v nmap >/dev/null 2>&1 || die "nmap not installed (install: sudo apt install nmap)"

# --- build the target list --------------------------------------------------
TARGETS=()
if [[ -z "$TARGET" || "$TARGET" == --* ]]; then
  # No host argument: pick up whatever 01-host-discovery.sh found.
  load_hostlist
  TARGETS=("${HOSTS[@]}")
else
  [[ "$TARGET" == */* ]] && die "this script takes a single IP or nothing. Use 01-host-discovery.sh for ranges."
  TARGETS=("$TARGET")
fi

# Flags may appear as $1 when no host was given, or as $2 when one was.
for arg in "$@"; do
  case "$arg" in
    --no-sv) DO_SV=0 ;;
    --full)  MODE="--full" ;;
  esac
done

if [[ "$MODE" == "--top-ports" ]]; then
  TOPPORTS="${3:-100}"
  [[ "$TOPPORTS" =~ ^[0-9]+$ ]] || die "--top-ports needs a number"
fi

# Scope-check EVERY target up front, before any packet is sent (rule 2).
for t in "${TARGETS[@]}"; do
  require_target_in_scope "$t"
done

if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
  SCAN_TYPE=(-sS)
else
  SCAN_TYPE=(-sT)
  warn "not root: using -sT (TCP connect). Fine for finding open ports; slower than -sS."
fi

# Port set used for the targeted follow-up. Catches services the top-100 list
# misses on consumer gear: Cast 8009, RTSP 554, printer IPP 631, etc.
COMMON_PORTS="21,22,23,25,53,80,110,139,143,443,445,554,631,993,995,1900,3306,3389,5000,5353,5900,8000,8008,8009,8080,8443,8888,9000,9100,49152,49153"

# Persistent results, one row per open port:
#     host <TAB> port <TAB> service <TAB> version
# Rows for a host are replaced each time that host is scanned, so partial or
# repeated runs accumulate instead of clobbering each other. That is what
# makes "resume after an interruption" work: re-run the script and the table
# fills in the hosts that were missed.
RESULTS="$OUT_DIR/port-results.tsv"
[[ -f "$RESULTS" ]] || : > "$RESULTS"

# Per-run copy of just the rows produced in THIS run (for the findings entry).
TABLE="$OUT_DIR/${STAMP}-port-summary.tsv"
: > "$TABLE"
SUMMARY="$OUT_DIR/${STAMP}-port-summary.txt"

# Rebuild the human-readable table from $RESULTS. Called after EVERY host so a
# run that is interrupted (Ctrl-C, timeout, closed window) still leaves a
# readable summary on disk rather than nothing at all.
render_summary() {
  {
    printf 'Open ports per device - %s\n' "$(date -Iseconds)"
    printf 'Scope: %s | authorised by %s (ref %s)\n' "$ALLOWED_CIDRS" "$AUTHORISED_BY" "$ENGAGEMENT_ID"
    printf 'Rate: -T%s, max %s pps | hosts in list: %s\n\n' "$MAX_TIMING" "$MAX_RATE" "${#TARGETS[@]}"
    printf '%-16s %-8s %-18s %s\n' "HOST" "PORT" "SERVICE" "VERSION"
    printf '%-16s %-8s %-18s %s\n' "----------------" "--------" "------------------" "-------"
    sort -t$'\t' -k1,1 -k2,2n "$RESULTS" | while IFS=$'\t' read -r h p s v; do
      printf '%-16s %-8s %-18s %s\n' "$h" "$p" "${s:--}" "${v:--}"
    done
  } > "$SUMMARY"
  cp -f "$SUMMARY" "$OUT_DIR/port-summary.txt"
}

# Replace all rows for one host in $RESULTS with the freshly scanned rows.
store_rows() { # store_rows <host> <rowsfile>
  local host="$1" rows="$2" tmp
  tmp="$(mktemp)"
  grep -v -F "$host"$'\t' "$RESULTS" > "$tmp" 2>/dev/null || true
  cat "$rows" >> "$tmp"
  sort -t$'\t' -k1,1 -k2,2n "$tmp" | awk -F'\t' '!seen[$1" "$2]++' > "$RESULTS"
  rm -f "$tmp"
}

for TARGET in "${TARGETS[@]}"; do
  TAG="${TARGET//[^0-9A-Za-z._-]/_}"
  BASE="$OUT_DIR/${STAMP}-scan-${TAG}"

  note "=============================================================="
  note "scanning $TARGET"
  note "=============================================================="

  # -------------------------------------------------------------------------
  # STAGE 1 - which ports are open? Plain scan, no version probing.
  # -------------------------------------------------------------------------
  if [[ "$MODE" == "--full" ]]; then
    PORT_ARGS=(-p-)
    cat <<'EOF'

[!] FULL PORT SCAN REQUESTED
    -p- probes all 65535 TCP ports on this host. This takes a long time and is
    the most disruptive thing in this toolkit. Rate stays capped by MAX_RATE.
EOF
    read -r -p "[?] type YES to continue: " ok
    [[ "$ok" == "YES" ]] || die "aborted by operator."
  else
    PORT_ARGS=(--top-ports "$TOPPORTS")
  fi

  note "--- stage 1: open-port discovery (${PORT_ARGS[*]}) ---"
  S1=(nmap "${SCAN_TYPE[@]}" -Pn -n "${PORT_ARGS[@]}" -T"$MAX_TIMING" --max-rate "$MAX_RATE" --max-retries 1 --host-timeout 4m -oA "$BASE" "$TARGET")
  log_header "$BASE.log" "${S1[*]}"
  printf '[*] running: %s\n' "${S1[*]}"
  "${S1[@]}" | tee -a "$BASE.log" || warn "stage 1 returned non-zero for $TARGET"

  # -------------------------------------------------------------------------
  # STAGE 2 - targeted follow-up on the common device/service ports.
  # -------------------------------------------------------------------------
  note "--- stage 2: targeted common device/service ports ---"
  BASE2="$OUT_DIR/${STAMP}-common-${TAG}"
  S2=(nmap "${SCAN_TYPE[@]}" -Pn -n -p "$COMMON_PORTS" -T"$MAX_TIMING" --max-rate "$MAX_RATE" --max-retries 1 --host-timeout 2m -oA "$BASE2" "$TARGET")
  log_header "$BASE2.log" "${S2[*]}"
  "${S2[@]}" | tee -a "$BASE2.log" || warn "stage 2 returned non-zero for $TARGET"

  # -------------------------------------------------------------------------
  # Collect open ports from BOTH plain scans. "filtered" is excluded: probing
  # it with -sV burns a full timeout each and returns nothing.
  # -------------------------------------------------------------------------
  COLLECT="$OUT_DIR/${STAMP}-open-${TAG}.txt"
  : > "$COLLECT"
  for f in "$BASE.gnmap" "$BASE2.gnmap"; do
    [[ -s "$f" ]] || continue
    awk -F'Ports: ' '/Ports:/ {print $2}' "$f" \
      | tr ',' '\n' | awk '{$1=$1; print}' | grep -E '^[0-9]+/open' >> "$COLLECT" || true
  done
  sort -u -o "$COLLECT" "$COLLECT"

  OPEN_COUNT=$(wc -l < "$COLLECT" | tr -d ' ')
  if (( OPEN_COUNT == 0 )); then
    note "no open TCP ports on $TARGET"
    printf '%s\t%s\t%s\t%s\n' "$TARGET" "none" "-" "no open TCP ports in scanned sets" > "$TABLE"
    store_rows "$TARGET" "$TABLE"
    render_summary
    append_finding "$(cat <<EOF

## $(date -Iseconds) - port scan: $TARGET
- Authorised by: ${AUTHORISED_BY} (ref ${ENGAGEMENT_ID})
- Method: nmap ${SCAN_TYPE[*]} -Pn -n ${PORT_ARGS[*]}, then targeted common ports
- Result: **no open TCP ports**
- Raw output: output/${STAMP}-scan-${TAG}.* , output/${STAMP}-common-${TAG}.*
EOF
)"
    continue
  fi

  ALL_OPEN=$(cut -d/ -f1 "$COLLECT" | sort -n -u | paste -sd, -)
  note "open TCP ports on $TARGET: $ALL_OPEN"

  # -------------------------------------------------------------------------
  # STAGE 3 - version detection on the open ports ONLY. Best effort: a hung
  # banner grab must never cost us the port table, so this is capped at 90s
  # and any failure just leaves the nmap-services guess in place.
  # -------------------------------------------------------------------------
  SRC="$COLLECT"
  if (( DO_SV == 1 )); then
    BASE3="$OUT_DIR/${STAMP}-svc-${TAG}"
    note "--- stage 3: version detection on open ports (best effort, 90s cap) ---"
    S3=(nmap "${SCAN_TYPE[@]}" -Pn -n -sV --version-intensity 2 -p "$ALL_OPEN"
        -T"$MAX_TIMING" --max-rate "$MAX_RATE" --max-retries 1 --host-timeout 90s
        -oA "$BASE3" "$TARGET")
    log_header "$BASE3.log" "${S3[*]}"
    "${S3[@]}" | tee -a "$BASE3.log" || warn "stage 3 (-sV) did not finish for $TARGET - keeping plain port table"

    if [[ -s "$BASE3.gnmap" ]] && grep -q 'Ports:' "$BASE3.gnmap" 2>/dev/null; then
      SRC="$BASE3.gnmap"
      note "version detection completed for $TARGET"
    else
      warn "version detection produced no data for $TARGET (banner grab likely hung); using plain scan results"
    fi
  fi

  # -------------------------------------------------------------------------
  # STAGE 4 - one table row per open port.
  #
  # gnmap port field format is:
  #     port/state/proto/rpc/service/version/extra/
  # e.g. 53/open/tcp//domain///                          -> no version
  #      8009/open/tcp//http//Amazon Whisperplay DIAL/   -> version in $7
  # so: $1=port $2=state $3=proto $4=rpc $5=service $6=EMPTY $7=version
  # NOTE: $6 is always empty in practice - the version lives in $7. Reading
  # $6 silently yields "-" for every port even when -sV succeeded.
  # -------------------------------------------------------------------------
  ROWS="$OUT_DIR/${STAMP}-rows-${TAG}.tsv"
  : > "$ROWS"
  if [[ "$SRC" == "$COLLECT" ]]; then
    # Plain-scan path: no version string available.
    awk -F'/' -v host="$TARGET" '
      NF >= 5 && $2 == "open" {
        svc = ($5 == "" ? "-" : $5)
        printf "%s\t%s\t%s\t%s\n", host, $1, svc, "-"
      }' "$COLLECT" >> "$ROWS" 2>/dev/null || true
  else
    awk -F'/' -v host="$TARGET" '
      NF >= 5 && $2 == "open" {
        svc = ($5 == "" ? "-" : $5)
        ver = ($7 == "" ? "-" : $7)
        printf "%s\t%s\t%s\t%s\n", host, $1, svc, ver
      }' <(awk -F'Ports: ' '/Ports:/ {print $2}' "$SRC" | tr ',' '\n' \
            | awk '{$1=$1; print}' | grep -E '^[0-9]+/open') >> "$ROWS"
  fi
  cp -f "$ROWS" "$TABLE"
  store_rows "$TARGET" "$ROWS"
  render_summary

  SERVICES=$(awk -F'Ports: ' '/Ports:/ {print $2}' "$SRC" 2>/dev/null \
    | tr ',' '\n' | awk '{$1=$1; print}' | grep -E '^[0-9]+/open' || true)

  append_finding "$(cat <<EOF

## $(date -Iseconds) - port + service scan: $TARGET
- Authorised by: ${AUTHORISED_BY} (ref ${ENGAGEMENT_ID})
- Method: nmap ${SCAN_TYPE[*]} -Pn -n ${PORT_ARGS[*]}, then targeted common ports, then -sV on open ports
- Rate: -T${MAX_TIMING}, max ${MAX_RATE} pps
- Open TCP ports: ${ALL_OPEN}
- Services:
${SERVICES}
- Raw output: output/${STAMP}-scan-${TAG}.* , output/${STAMP}-common-${TAG}.* , output/${STAMP}-svc-${TAG}.*
EOF
)"
done

# ---------------------------------------------------------------------------
# Final summary (already rendered incrementally; render once more to be sure)
# ---------------------------------------------------------------------------
render_summary

note "=============================================================="
note "SUMMARY - open ports per device"
note "=============================================================="
cat "$SUMMARY"
note "saved: $SUMMARY  (and output/port-summary.txt)"
note "persistent results: $RESULTS - re-run to fill in missed hosts"
note "raw nmap output: $OUT_DIR/"
note "findings: $FINDINGS"
