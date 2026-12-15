#!/usr/bin/env bash
# Walks the ticket lifecycle, all seven stages, through the two SPA reverse proxies exactly the
# way a browser would: every call goes to a UI's own origin under /svc/<service>/... and the
# UI's nginx forwards it over cluster DNS. Only the two UIs are port-forwarded.
#
#   scripts/walk-ticket-lifecycle.sh
#
# Environment: NAMESPACE (default sysops-d), KUBE_CONTEXT (optional), CUSTOMER_WEB_URL and
# IPHONE_WEB_URL (skip the port-forwards and use these origins instead), LOCATION (ticket
# location, default "Austin, TX"), KEEP_OPEN=1 (do not complete the ticket at stage 7).
set -euo pipefail

NAMESPACE="${NAMESPACE:-sysops-d}"
KUBE_CONTEXT="${KUBE_CONTEXT:-}"
LOCATION="${LOCATION:-Austin, TX}"
KEEP_OPEN="${KEEP_OPEN:-0}"
CUSTOMER_PORT="${CUSTOMER_PORT:-18081}"
IPHONE_PORT="${IPHONE_PORT:-18082}"

KUBECTL=(kubectl -n "$NAMESPACE")
if [[ -n "$KUBE_CONTEXT" ]]; then
  KUBECTL=(kubectl --context "$KUBE_CONTEXT" -n "$NAMESPACE")
fi

PIDS=()
cleanup() {
  for pid in "${PIDS[@]:-}"; do
    [[ -n "$pid" ]] && kill "$pid" 2>/dev/null || true
  done
}
trap cleanup EXIT

# ---- JSON helper: jq if present, python3 otherwise ---------------------------------------------
json_get() {  # json_get '<json>' '<key>'  (top-level key; "0.key" for first element of a list)
  local json="$1" key="$2"
  if command -v jq >/dev/null 2>&1; then
    if [[ "$key" == 0.* ]]; then
      printf '%s' "$json" | jq -r ".[0].${key#0.} // empty"
    else
      printf '%s' "$json" | jq -r ".${key} // empty"
    fi
  else
    printf '%s' "$json" | python3 -c '
import json, sys
key = sys.argv[1]
data = json.load(sys.stdin)
if key.startswith("0."):
    data = data[0] if data else {}
    key = key[2:]
value = data.get(key) if isinstance(data, dict) else None
print("" if value is None else value)' "$key"
  fi
}

json_len() {
  local json="$1"
  if command -v jq >/dev/null 2>&1; then
    printf '%s' "$json" | jq -r 'length'
  else
    printf '%s' "$json" | python3 -c 'import json, sys; print(len(json.load(sys.stdin)))'
  fi
}

# ---- reach the two UIs --------------------------------------------------------------------------
if [[ -z "${CUSTOMER_WEB_URL:-}" ]]; then
  "${KUBECTL[@]}" port-forward svc/customer-web "${CUSTOMER_PORT}:8080" >/dev/null 2>&1 &
  PIDS+=($!)
  CUSTOMER_WEB_URL="http://localhost:${CUSTOMER_PORT}"
fi
if [[ -z "${IPHONE_WEB_URL:-}" ]]; then
  "${KUBECTL[@]}" port-forward svc/iphone-web "${IPHONE_PORT}:8080" >/dev/null 2>&1 &
  PIDS+=($!)
  IPHONE_WEB_URL="http://localhost:${IPHONE_PORT}"
fi

wait_for() {
  local url="$1" tries=30
  until curl -sf -o /dev/null "$url"; do
    tries=$((tries - 1))
    if [[ $tries -le 0 ]]; then
      echo "Cannot reach $url" >&2
      exit 1
    fi
    sleep 1
  done
}
wait_for "$CUSTOMER_WEB_URL/actuator/health"
wait_for "$IPHONE_WEB_URL/actuator/health"

C="$CUSTOMER_WEB_URL/svc"
I="$IPHONE_WEB_URL/svc"
post() { curl -sf -X POST -H 'Content-Type: application/json' "$@"; }

poll() {  # poll <seconds> <description> <command...>: run command until its output is non-empty
  local seconds="$1" what="$2"
  shift 2
  local out=""
  for ((i = 0; i < seconds * 2; i++)); do
    out="$("$@" 2>/dev/null || true)"
    if [[ -n "$out" ]]; then
      printf '%s' "$out"
      return 0
    fi
    sleep 0.5
  done
  echo "Timed out after ${seconds}s waiting for: $what" >&2
  return 1
}

echo "The ticket lifecycle: seven stages through customer-web ($CUSTOMER_WEB_URL) and iphone-web ($IPHONE_WEB_URL)"
echo

# ---- Stage 1: register a customer, update the profile ------------------------------------------
STAMP="$(date +%H%M%S)"
CUSTOMER="$(post "$C/registration/customers" -d "{\"name\":\"Walk Customer $STAMP\",\"city\":\"Austin\",\"state\":\"TX\",\"email\":\"walk-$STAMP@example.com\"}")"
CUSTOMER_ID="$(json_get "$CUSTOMER" id)"
[[ -n "$CUSTOMER_ID" ]] || { echo "registration failed: $CUSTOMER" >&2; exit 1; }
UPDATED="$(curl -sf -X PUT -H 'Content-Type: application/json' "$C/profile/customers/$CUSTOMER_ID" -d '{"city":"Austin","state":"TX"}')"
echo "Stage 1/7  Register customer / update profile: customer $CUSTOMER_ID ($(json_get "$UPDATED" name), $(json_get "$UPDATED" city), $(json_get "$UPDATED" state))"

# ---- Stage 2: create a ticket ------------------------------------------------------------------
TICKET="$(post "$C/ticket-creation/tickets" -d "{\"customer_id\":\"$CUSTOMER_ID\",\"description\":\"Laptop will not boot ($STAMP)\",\"location\":\"$LOCATION\"}")"
TICKET_KEY="$(json_get "$TICKET" ticket_key)"
[[ -n "$TICKET_KEY" ]] || { echo "ticket creation failed: $TICKET" >&2; exit 1; }
echo "Stage 2/7  Create ticket: key $TICKET_KEY stored in customer-db (status $(json_get "$TICKET" status)), ticket.created published"

# ---- Stage 3: assignment (asynchronous, via the broker) ----------------------------------------
assigned_view() {
  local view
  view="$(curl -sf "$C/ticket-completion/tickets/$TICKET_KEY" || true)"
  [[ -n "$view" ]] || return 0
  local status
  status="$(json_get "$view" status)"
  if [[ "$status" == "ASSIGNED" || "$status" == "UNASSIGNED" ]]; then
    printf '%s' "$view"
  fi
}
VIEW="$(poll 60 "assignment-service to process ticket.created" assigned_view)"
STATUS="$(json_get "$VIEW" status)"
EXPERT_ID="$(json_get "$VIEW" expertId)"
if [[ "$STATUS" == "UNASSIGNED" ]]; then
  echo "Stage 3/7  Assignment: ticket $TICKET_KEY is UNASSIGNED: the expert pool is exhausted."
  echo "           Complete open tickets from the handset SPA to free experts, or reinstall for a fresh pool."
  exit 1
fi
echo "Stage 3/7  Assignment: ticketing-db holds ticket $TICKET_KEY, status $STATUS, expert $EXPERT_ID; expert.assigned published"

# ---- Stage 4: notification to the customer -----------------------------------------------------
notifications() {
  local list
  list="$(curl -sf "$C/notification/notifications?ticketKey=$TICKET_KEY" || true)"
  [[ -n "$list" && "$(json_len "$list")" -ge 2 ]] && printf '%s' "$list" || true
}
NOTES="$(poll 60 "notification-service to process expert.assigned" notifications)"
echo "Stage 4/7  Notification: customer emailed (stub) at $(json_get "$NOTES" 0.recipient)"

# ---- Stage 5: ticket routed to the expert's device ---------------------------------------------
if command -v jq >/dev/null 2>&1; then
  DEVICE="$(printf '%s' "$NOTES" | jq -r '.[] | select(.kind=="EXPERT_DEVICE") | .recipient' | head -1)"
else
  DEVICE="$(printf '%s' "$NOTES" | python3 -c 'import json,sys; print(next((n["recipient"] for n in json.load(sys.stdin) if n["kind"]=="EXPERT_DEVICE"), ""))')"
fi
echo "Stage 5/7  Ticket routing: ticket $TICKET_KEY routed to the expert's device (stub email $DEVICE)"

# ---- Stage 6: expert status ----------------------------------------------------------------------
EXPERT="$(curl -sf "$C/assignment/experts/$EXPERT_ID")"
echo "Stage 6/7  Expert status: $EXPERT_ID ($(json_get "$EXPERT" name), $(json_get "$EXPERT" location)) is $(json_get "$EXPERT" status)"

# ---- Stage 7: completion from the handset --------------------------------------------------------
if [[ "$KEEP_OPEN" == "1" ]]; then
  echo "Stage 7/7  Ticket completion: skipped (KEEP_OPEN=1); complete $TICKET_KEY from $IPHONE_WEB_URL"
  exit 0
fi
DONE="$(post "$I/ticket-completion/tickets/$TICKET_KEY/complete")"
EXPERT_AFTER="$(curl -sf "$I/assignment/experts/$EXPERT_ID")"
echo "Stage 7/7  Ticket completion: ticket $TICKET_KEY is $(json_get "$DONE" status); expert $EXPERT_ID is $(json_get "$EXPERT_AFTER" status) again"
echo
echo "The ticket lifecycle completed for ticket $TICKET_KEY (customer $CUSTOMER_ID, expert $EXPERT_ID)."
