#!/usr/bin/env bash
# ===========================================================================
# lib-scope.sh - scope enforcement + logging helpers.
# Sourced by every scan script. Sends NO traffic itself.
# ===========================================================================
# shellcheck shell=bash

set -euo pipefail

LIB_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd -- "$LIB_DIR/.." && pwd)"
SCOPE_FILE="${SCOPE_FILE:-$ROOT_DIR/scope.env}"
OUT_DIR="${OUT_DIR:-$ROOT_DIR/output}"
FINDINGS="${FINDINGS:-$ROOT_DIR/findings.md}"

# Canonical host list handed from 01-host-discovery.sh to 02-port-scan.sh.
HOSTLIST="${HOSTLIST:-$OUT_DIR/live-hosts.txt}"

die()  { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
note() { printf '[*] %s\n' "$*"; }
warn() { printf '[!] WARNING: %s\n' "$*" >&2; }

# --- scope loading ---------------------------------------------------------
scope_load() {
  [[ -f "$SCOPE_FILE" ]] || die "scope file not found: $SCOPE_FILE"
  # shellcheck source=/dev/null
  source "$SCOPE_FILE"

  [[ -n "${AUTHORISED_BY:-}" ]] || die "AUTHORISED_BY is blank in $SCOPE_FILE - cannot prove authorisation, refusing to run."
  [[ -n "${ENGAGEMENT_ID:-}" ]] || die "ENGAGEMENT_ID is blank in $SCOPE_FILE - refusing to run."
  [[ -n "${ALLOWED_CIDRS:-}" ]] || die "ALLOWED_CIDRS is blank in $SCOPE_FILE - no in-scope targets declared, refusing to run."
  [[ -n "${WINDOW_START:-}" && -n "${WINDOW_END:-}" ]] || die "WINDOW_START/WINDOW_END not set - engagement window unknown, refusing to run."

  # Rate / timing sanity caps (rule 3: nothing noisy by default).
  [[ "${MAX_RATE:-}"   =~ ^[0-9]+$ ]] || die "MAX_RATE must be an integer (packets/sec)."
  (( MAX_RATE > 0 && MAX_RATE <= 1000 )) || die "MAX_RATE=$MAX_RATE outside the sane 1..1000 pps bound; edit scope.env deliberately."
  [[ "${MAX_TIMING:-}" =~ ^[0-5]$ ]] || die "MAX_TIMING must be 0..5."
  (( MAX_TIMING <= 3 )) || die "MAX_TIMING=$MAX_TIMING refused: use -T0..-T3 only. High timing templates are disruptive."

  # Window check (GNU date).
  local now start end
  now=$(date +%s)
  start=$(date -d "$WINDOW_START" +%s 2>/dev/null) || die "cannot parse WINDOW_START='$WINDOW_START' (want ISO-8601, e.g. '2024-06-01 09:00')."
  end=$(date -d "$WINDOW_END"   +%s 2>/dev/null) || die "cannot parse WINDOW_END='$WINDOW_END'."
  (( now >= start )) || die "engagement window has not opened yet (starts $WINDOW_START)."
  (( now <= end ))   || die "engagement window CLOSED at $WINDOW_END - out of scope now. Do not run."

  note "scope OK  | authorised by: $AUTHORISED_BY | ref: $ENGAGEMENT_ID"
  note "window     | $WINDOW_START -> $WINDOW_END | rate cap ${MAX_RATE} pps | max -T${MAX_TIMING}"
  # NOTE: must be an "if", NOT a bare "[[ ... ]] && note ..." one-liner.
  # Under "set -e" a failed [[ ]] is the last command of the AND-list, so the
  # whole list returns 1 and the script dies silently with no error message.
  if [[ -n "${BLACKOUT:-}" ]]; then
    note "blackout   | $BLACKOUT"
  else
    note "blackout   | (none recorded)"
  fi
}

# --- IPv4 / CIDR maths (pure bash, no python dependency) -------------------
_ip2int() {
  local ip="$1"
  [[ "$ip" =~ ^([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})$ ]] || return 1
  local a="${BASH_REMATCH[1]}" b="${BASH_REMATCH[2]}" c="${BASH_REMATCH[3]}" d="${BASH_REMATCH[4]}"
  local o
  for o in "$a" "$b" "$c" "$d"; do (( o <= 255 )) || return 1; done
  echo $(( (a << 24) | (b << 16) | (c << 8) | d ))
}

_mask() { # prefix -> int mask
  local p="$1"
  if (( p == 0 )); then echo 0; else echo $(( (0xFFFFFFFF << (32 - p)) & 0xFFFFFFFF )); fi
}

_ip_in_cidr() { # <ip> <cidr> -> 0 if inside
  local ip_i net prefix mask net_i
  ip_i=$(_ip2int "$1") || return 1
  [[ "$2" =~ ^([0-9]{1,3}(\.[0-9]{1,3}){3})/([0-9]{1,2})$ ]] || return 1
  net="${BASH_REMATCH[1]}"; prefix="${BASH_REMATCH[3]}"
  (( prefix >= 0 && prefix <= 32 )) || return 1
  net_i=$(_ip2int "$net") || return 1
  mask=$(_mask "$prefix")
  (( (ip_i & mask) == (net_i & mask) ))
}

# Target is either a single IP ("10.0.0.5") or a CIDR ("10.0.0.0/24").
_ip_in_scope() {
  local ip="$1" c
  for c in ${DENIED_CIDRS:-}; do
    if _ip_in_cidr "$ip" "$c"; then return 1; fi
  done
  for c in ${ALLOWED_CIDRS:-}; do
    if _ip_in_cidr "$ip" "$c"; then return 0; fi
  done
  return 1
}

_cidr_in_scope() { # every address in target CIDR must be allowed and not denied
  local tgt="$1" net prefix tnet
  [[ "$tgt" =~ ^([0-9]{1,3}(\.[0-9]{1,3}){3})/([0-9]{1,2})$ ]] || return 1
  net="${BASH_REMATCH[1]}"; prefix="${BASH_REMATCH[3]}"
  (( prefix >= 8 && prefix <= 32 )) || { warn "target prefix /$prefix rejected (only /8../32 accepted)."; return 1; }
  tnet=$(_ip2int "$net") || return 1
  local c cn cpre cmask cnet omin omask
  for c in ${DENIED_CIDRS:-}; do
    [[ "$c" =~ ^([0-9]{1,3}(\.[0-9]{1,3}){3})/([0-9]{1,2})$ ]] || continue
    cn="${BASH_REMATCH[1]}"; cpre="${BASH_REMATCH[3]}"
    cnet=$(_ip2int "$cn") || continue
    # Two ranges overlap iff they agree under the SHORTER of the two prefixes.
    # Using the denied range's own mask here would miss e.g. target /24 vs a
    # denied /32 sitting inside it: the /32 mask hides the overlap entirely.
    omin=$(( cpre < prefix ? cpre : prefix ))
    omask=$(_mask "$omin")
    if (( (tnet & omask) == (cnet & omask) )); then
      warn "target $tgt overlaps DENIED range $c"; return 2
    fi
  done
  for c in ${ALLOWED_CIDRS:-}; do
    [[ "$c" =~ ^([0-9]{1,3}(\.[0-9]{1,3}){3})/([0-9]{1,2})$ ]] || continue
    cn="${BASH_REMATCH[1]}"; cpre="${BASH_REMATCH[3]}"
    cnet=$(_ip2int "$cn") || continue; cmask=$(_mask "$cpre")
    # allowed must fully contain target
    if (( cpre <= prefix )) && (( (tnet & cmask) == (cnet & cmask) )); then
      return 0
    fi
  done
  return 1
}

# Non-fatal scope check. Returns 0 if in scope, 1 if not. Never exits.
check_target_in_scope() {
  local t="${1:-}"
  [[ -n "$t" ]] || return 1
  if [[ "$t" == */* ]]; then
    local rc=0
    _cidr_in_scope "$t" || rc=$?
    (( rc == 0 )) && return 0 || return 1
  else
    _ip_in_scope "$t" && return 0 || return 1
  fi
}

# Fatal guard: call before ANY traffic.
require_target_in_scope() {
  local t="${1:-}"
  [[ -n "$t" ]] || die "no target given. usage: <ip|cidr>"
  if [[ "$t" == */* ]]; then
    local rc=0
    _cidr_in_scope "$t" || rc=$?
    (( rc == 0 )) || die "target range $t is NOT fully covered by ALLOWED_CIDRS in $SCOPE_FILE (or overlaps DENIED_CIDRS). Refusing to scan."
  else
    _ip_in_scope "$t" || die "target $t is NOT in ALLOWED_CIDRS in $SCOPE_FILE. Refusing to scan."
  fi
  note "target $t is in scope"
}

# --- host list handoff -----------------------------------------------------
# 01-host-discovery.sh writes HOSTLIST (canonical, always the latest run).
# 02-port-scan.sh reads it when called with no host arguments.
load_hostlist() {
  [[ -s "$HOSTLIST" ]] || die "no host list at $HOSTLIST - run 'sudo bash scripts/01-host-discovery.sh <cidr>' first, or pass an IP as an argument."
  mapfile -t HOSTS < <(grep -E '^[0-9]{1,3}(\.[0-9]{1,3}){3}$' "$HOSTLIST" | sort -u)
  (( ${#HOSTS[@]} > 0 )) || die "host list $HOSTLIST contains no valid IPv4 addresses."
  note "loaded ${#HOSTS[@]} host(s) from $HOSTLIST"
}

# --- logging ---------------------------------------------------------------
STAMP="$(date +%Y%m%d-%H%M%S)"
mkdir -p "$OUT_DIR"

# log_header <file> <command...> : timestamp, target, command -> log file
log_header() {
  local f="$1"; shift
  {
    printf '# ---------------------------------------------------------------\n'
    printf '# timestamp : %s\n' "$(date -Iseconds)"
    printf '# host      : %s\n' "$(hostname 2>/dev/null || echo unknown)"
    printf '# operator  : %s\n' "${SUDO_USER:-${USER:-unknown}}"
    printf '# authorised: %s (%s)\n' "$AUTHORISED_BY" "$ENGAGEMENT_ID"
    printf '# command   : %s\n' "$*"
    printf '# ---------------------------------------------------------------\n'
  } >> "$f"
}

append_finding() { # append_finding <text>
  mkdir -p "$(dirname -- "$FINDINGS")"
  [[ -f "$FINDINGS" ]] || printf '# Findings log\n\n' > "$FINDINGS"
  printf '%s\n' "$1" >> "$FINDINGS"
}
