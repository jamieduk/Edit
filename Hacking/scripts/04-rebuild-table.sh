#!/usr/bin/env bash
# ===========================================================================
# 04-rebuild-table.sh
# Rebuild output/port-results.tsv from nmap gnmap files ALREADY on disk.
#
# Sends ZERO packets. Use it after fixing a parser bug, or to re-derive the
# table from an older scan run without rescanning the network.
#
# Usage:
#   ./04-rebuild-table.sh                 # use the most recent scan stamp
#   ./04-rebuild-table.sh 20261231-161209 # use a specific stamp
#   ./04-rebuild-table.sh --all           # merge every stamp on disk
# ===========================================================================
set -euo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/lib-scope.sh"

scope_load

STAMP_ARG="${1:-}"
RESULTS="$OUT_DIR/port-results.tsv"

# Extract "host<TAB>port<TAB>service<TAB>version" rows from one gnmap file.
# gnmap port field: port/state/proto/rpc/service/EMPTY/version/
#   $1=port $2=state $3=proto $4=rpc $5=service $6=empty $7=version
gnmap_rows() { # gnmap_rows <gnmap> <host>
  local src="$1" host="$2"
  awk -F'Ports: ' '/Ports:/ {print $2}' "$src" 2>/dev/null \
    | tr ',' '\n' | awk '{$1=$1; print}' | grep -E '^[0-9]+/open' \
    | awk -F'/' -v host="$host" '
        NF >= 5 && $2 == "open" {
          svc = ($5 == "" ? "-" : $5)
          ver = ($7 == "" ? "-" : $7)
          printf "%s\t%s\t%s\t%s\n", host, $1, svc, ver
        }' || true
}

# Hosts known for a stamp = anything named in that stamp's gnmap files, plus
# the canonical host list (so devices with no open ports still get a row).
# NOTE: sed delimiter is '#', not '|' - the regex itself contains '|'.
stamp_hosts() { # stamp_hosts <stamp> -> host per line
  local stamp="$1"
  {
    ls "$OUT_DIR/${stamp}"-*.gnmap 2>/dev/null \
      | sed -E 's#.*/[0-9]{8}-[0-9]{6}-(svc|scan|common)-##; s/\.gnmap$//; s/_/./g'
    [[ -s "$HOSTLIST" ]] && cat "$HOSTLIST"
  } | grep -E '^[0-9]{1,3}(\.[0-9]{1,3}){3}$' | sort -u
}

collect_for_stamp() { # collect_for_stamp <stamp> <outfile>
  local stamp="$1" out="$2" host svc_rows plain_rows r f kind
  : > "$out"
  while IFS= read -r host; do
    [[ -n "$host" ]] || continue
    _ip_in_scope "$host" || continue        # rule 2

    svc_rows=""
    # Prefer -sV data, but ONLY if it actually contains port lines. A timed-out
    # -sV run leaves a gnmap with no "Ports:" entry, and trusting it blindly
    # would drop the host from the table entirely.
    if [[ -s "$OUT_DIR/${stamp}-svc-${host}.gnmap" ]] \
       && grep -q 'Ports:' "$OUT_DIR/${stamp}-svc-${host}.gnmap" 2>/dev/null; then
      svc_rows="$(gnmap_rows "$OUT_DIR/${stamp}-svc-${host}.gnmap" "$host")"
    fi

    if [[ -n "$svc_rows" ]]; then
      printf '%s\n' "$svc_rows" >> "$out"
      continue
    fi

    # Fall back to the plain scans for this host.
    plain_rows=""
    for kind in scan common; do
      f="$OUT_DIR/${stamp}-${kind}-${host}.gnmap"
      [[ -s "$f" ]] || continue
      r="$(gnmap_rows "$f" "$host")"
      [[ -n "$r" ]] && plain_rows+="$r"$'\n'
    done

    if [[ -n "${plain_rows//[$'\n']/}" ]]; then
      printf '%s' "$plain_rows" >> "$out"
    else
      # Host was alive but nothing was open in the scanned sets.
      printf '%s\t%s\t%s\t%s\n' "$host" "none" "-" "no open TCP ports in scanned sets" >> "$out"
    fi
  done < <(stamp_hosts "$stamp")

  sort -t$'\t' -k1,1 -k2,2n "$out" | awk -F'\t' '!seen[$1" "$2]++' > "$out.dedup"
  mv -f "$out.dedup" "$out"
}

TMP="$(mktemp)"
trap 'rm -f "$TMP"' EXIT

if [[ "$STAMP_ARG" == "--all" ]]; then
  : > "$TMP"
  for stamp in $(ls "$OUT_DIR" | grep -oE '^[0-9]{8}-[0-9]{6}' | sort -u); do
    part="$(mktemp)"
    collect_for_stamp "$stamp" "$part"
    cat "$part" >> "$TMP"
    rm -f "$part"
  done
  # Newest stamp is processed last, so its rows overwrite older ones.
  sort -t$'\t' -k1,1 -k2,2n "$TMP" | awk -F'\t' '!seen[$1" "$2]++' > "$RESULTS"
else
  STAMP_USE="$STAMP_ARG"
  if [[ -z "$STAMP_USE" ]]; then
    STAMP_USE="$(ls -t "$OUT_DIR"/*.gnmap 2>/dev/null | head -1 \
      | grep -oE '[0-9]{8}-[0-9]{6}' || true)"
    [[ -n "$STAMP_USE" ]] || die "no gnmap files found in $OUT_DIR - run 02-port-scan.sh first"
  fi
  note "rebuilding from stamp: $STAMP_USE"
  collect_for_stamp "$STAMP_USE" "$TMP"
  cp -f "$TMP" "$RESULTS"
fi

ROWS=$(wc -l < "$RESULTS" | tr -d ' ')
note "rebuilt $RESULTS ($ROWS row(s)) - no packets sent"

SUMMARY="$OUT_DIR/port-summary.txt"
{
  printf 'Open ports per device - %s\n' "$(date -Iseconds)"
  printf 'Scope: %s | authorised by %s (ref %s)\n' "$ALLOWED_CIDRS" "$AUTHORISED_BY" "$ENGAGEMENT_ID"
  printf 'Rebuilt from existing scan data (04-rebuild-table.sh) - no new traffic.\n\n'
  printf '%-16s %-8s %-18s %s\n' "HOST" "PORT" "SERVICE" "VERSION"
  printf '%-16s %-8s %-18s %s\n' "----------------" "--------" "------------------" "-------"
  sort -t$'\t' -k1,1 -k2,2n "$RESULTS" | while IFS=$'\t' read -r h p s v; do
    printf '%-16s %-8s %-18s %s\n' "$h" "$p" "${s:--}" "${v:--}"
  done
} > "$SUMMARY"

cat "$SUMMARY"
note "saved: $SUMMARY"
