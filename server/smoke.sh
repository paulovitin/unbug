#!/bin/sh
# Smoke test against a running Unbug server.
#
#   ./smoke.sh                          tests http://127.0.0.1:8787
#   ./smoke.sh http://127.0.0.1:PORT    tests another local port
#   ./smoke.sh https://unbug.tech       tests the public address
#
# If the server has SKILLS_TOKEN set, export PROMPT_SERVER_TOKEN first.

BASE="${1:-http://127.0.0.1:8787}"
BASE="${BASE%/}"
fail=0

req() {
  if [ -n "${PROMPT_SERVER_TOKEN:-}" ]; then
    curl -sS -m 15 -H "Authorization: Bearer $PROMPT_SERVER_TOKEN" "$@"
  else
    curl -sS -m 15 "$@"
  fi
}

pass() { printf 'ok    %s\n' "$1"; }
flunk() { printf 'FAIL  %s\n' "$1"; fail=1; }

# expect_body NAME NEEDLE URL: the body must contain NEEDLE
expect_body() {
  body=$(req "$3" 2>/dev/null) || body=""
  case "$body" in
    *"$2"*) pass "$1" ;;
    *) flunk "$1: \"$2\" not found at $3" ;;
  esac
}

# expect_code NAME CODE [curl args]: the status must be CODE
expect_code() {
  name=$1; want=$2; shift 2
  code=$(req -o /dev/null -w '%{http_code}' "$@" 2>/dev/null) || code="000"
  if [ "$code" = "$want" ]; then pass "$name"; else flunk "$name: got $code, wanted $want"; fi
}

# expect_refused NAME [curl args]: anything except success
expect_refused() {
  name=$1; shift
  code=$(req -o /dev/null -w '%{http_code}' "$@" 2>/dev/null) || code="000"
  case "$code" in
    2*) flunk "$name: got $code, wanted a refusal" ;;
    *) pass "$name ($code)" ;;
  esac
}

echo "Testing $BASE"
expect_code    "health check"                 200 "$BASE/healthz"
expect_body    "index lists the skills"       "## Skills" "$BASE/"
expect_body    "index links to prove-and-prune" "/s/prove-and-prune" "$BASE/"
expect_body    "prove-and-prune skill"        "LEDGER.md" "$BASE/s/prove-and-prune"
expect_body    "short alias"                  "LEDGER.md" "$BASE/prove-and-prune"
expect_body    "index tells the agent to ask" "ask which skill to run" "$BASE/"
expect_body    "index asks for no install"    "Nothing has to be installed" "$BASE/"
expect_code    "unknown skill is 404"         404 "$BASE/s/does-not-exist"
expect_refused "path traversal"               --path-as-is "$BASE/s/prove-and-prune/../../server/server.py"
expect_refused "encoded path traversal"       "$BASE/s/prove-and-prune/%2e%2e/%2e%2e/server/server.py"
expect_refused "template folder is private"   "$BASE/s/_template"
expect_refused "POST"                         -X POST -d x=1 "$BASE/"
expect_refused "PUT"                          -X PUT -d x=1 "$BASE/s/prove-and-prune"
expect_refused "DELETE"                       -X DELETE "$BASE/s/prove-and-prune"

case "$BASE" in
  https://*)
    # From the outside, the links in the index must use the public address.
    expect_body "index uses the public address" "$BASE/s/prove-and-prune" "$BASE/"
    plain="http://${BASE#https://}"
    code=$(curl -sS -m 15 -o /dev/null -w '%{http_code}' "$plain/" 2>/dev/null) || code="000"
    case "$code" in
      301|302|307|308|000) pass "plain HTTP is redirected or closed ($code)" ;;
      *) flunk "plain HTTP answered $code: make it redirect to HTTPS (in Cloudflare: Always Use HTTPS)" ;;
    esac
    ;;
esac

if [ "$fail" -eq 0 ]; then echo "All checks passed."; else echo "Some checks FAILED."; fi
exit "$fail"
