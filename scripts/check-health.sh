#!/usr/bin/env bash
# =============================================================================
# Agent2TheWorld — Service Health Check
# Usage: ./scripts/check-health.sh [HOST]
# Default HOST: localhost (for local dev) or pass ALB URL for remote
# =============================================================================

set -euo pipefail

HOST="${1:-localhost}"
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m'

SERVICES=(
  "identity:8001"
  "credential:8002"
  "core-domain:8003"
  "system-generator:8004"
  "deployment:8005"
  "guardrail:8006"
  "observability:8007"
  "audit-governance:8008"
)

echo ""
echo "======================================"
echo "  Agent2TheWorld Health Check"
echo "  Host: $HOST"
echo "======================================"
echo ""

printf "%-22s %-12s %-12s\n" "SERVICE" "/health" "/ready"
printf "%-22s %-12s %-12s\n" "-------" "-------" "------"

PASS=0
FAIL=0

for entry in "${SERVICES[@]}"; do
  IFS=':' read -r name port <<< "$entry"

  # Check /health
  health_status=$(curl -sf -o /dev/null -w "%{http_code}" "http://${HOST}:${port}/health" 2>/dev/null || echo "000")
  if [ "$health_status" = "200" ]; then
    health_display="${GREEN}OK${NC}"
    ((PASS++))
  else
    health_display="${RED}FAIL (${health_status})${NC}"
    ((FAIL++))
  fi

  # Check /ready
  ready_status=$(curl -sf -o /dev/null -w "%{http_code}" "http://${HOST}:${port}/ready" 2>/dev/null || echo "000")
  if [ "$ready_status" = "200" ]; then
    ready_display="${GREEN}OK${NC}"
  else
    ready_display="${YELLOW}NOT READY (${ready_status})${NC}"
  fi

  printf "%-22s %-22b %-22b\n" "$name" "$health_display" "$ready_display"
done

echo ""
echo "--------------------------------------"
echo -e "Total: ${GREEN}${PASS} healthy${NC}, ${RED}${FAIL} failed${NC} (of ${#SERVICES[@]})"
echo ""

if [ "$FAIL" -gt 0 ]; then
  exit 1
fi
