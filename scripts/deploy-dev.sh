#!/usr/bin/env bash
# =============================================================================
# Agent2TheWorld — Deploy Dev Environment
#
# Prerequisites:
#   1. AWS CLI configured with appropriate credentials
#   2. CDK stacks deployed (see scripts/bootstrap-aws.sh)
#   3. At least one CodeBuild run completed (images in ECR)
#
# Usage: ./scripts/deploy-dev.sh [build|deploy|status|logs|all]
# =============================================================================

set -euo pipefail

ENV_NAME="${ENV_NAME:-dev}"
AWS_REGION="${AWS_REGION:-us-west-2}"
CLUSTER="a2tw-${ENV_NAME}"
CODEBUILD_PROJECT="a2tw-service-build"

SERVICES=(
  identity
  credential
  core-domain
  system-generator
  deployment
  guardrail
  observability
  audit-governance
)

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

cmd_build() {
  echo -e "${YELLOW}Triggering CodeBuild...${NC}"

  COMMIT=$(git rev-parse HEAD)
  SHORT=$(git rev-parse --short HEAD)

  BUILD_ID=$(aws codebuild start-build \
    --project-name "$CODEBUILD_PROJECT" \
    --source-version "$COMMIT" \
    --environment-variables-override \
      "name=ENV_NAME,value=$ENV_NAME,type=PLAINTEXT" \
      "name=IMAGE_TAG,value=$ENV_NAME-$SHORT,type=PLAINTEXT" \
    --query 'build.id' --output text \
    --region "$AWS_REGION")

  echo -e "${GREEN}Build started: $BUILD_ID${NC}"
  echo "Monitor at: https://${AWS_REGION}.console.aws.amazon.com/codesuite/codebuild/projects/${CODEBUILD_PROJECT}/build/${BUILD_ID}"
  echo ""

  echo "Waiting for build to complete..."
  while true; do
    STATUS=$(aws codebuild batch-get-builds --ids "$BUILD_ID" \
      --query 'builds[0].buildStatus' --output text \
      --region "$AWS_REGION")

    case $STATUS in
      SUCCEEDED)
        echo -e "${GREEN}Build succeeded!${NC}"
        return 0
        ;;
      FAILED|FAULT|TIMED_OUT|STOPPED)
        echo -e "${RED}Build failed: $STATUS${NC}"
        return 1
        ;;
      *)
        echo -n "."
        sleep 10
        ;;
    esac
  done
}

cmd_deploy() {
  echo -e "${YELLOW}Deploying all services to ECS cluster: $CLUSTER${NC}"

  for svc in "${SERVICES[@]}"; do
    echo "  Deploying $svc..."
    aws ecs update-service \
      --cluster "$CLUSTER" \
      --service "$svc" \
      --force-new-deployment \
      --no-cli-pager \
      --region "$AWS_REGION" > /dev/null
  done

  echo ""
  echo "Waiting for services to stabilize..."
  aws ecs wait services-stable \
    --cluster "$CLUSTER" \
    --services "${SERVICES[@]}" \
    --region "$AWS_REGION"

  echo -e "${GREEN}All services stable!${NC}"
}

cmd_status() {
  echo -e "${YELLOW}ECS Service Status — Cluster: $CLUSTER${NC}"
  echo ""
  printf "%-22s %-10s %-10s %-12s\n" "SERVICE" "DESIRED" "RUNNING" "STATUS"
  printf "%-22s %-10s %-10s %-12s\n" "-------" "-------" "-------" "------"

  for svc in "${SERVICES[@]}"; do
    INFO=$(aws ecs describe-services \
      --cluster "$CLUSTER" \
      --services "$svc" \
      --query 'services[0].{desired:desiredCount,running:runningCount,status:status}' \
      --output json \
      --region "$AWS_REGION" 2>/dev/null || echo '{"desired":"-","running":"-","status":"NOT FOUND"}')

    DESIRED=$(echo "$INFO" | python3 -c "import sys,json; print(json.load(sys.stdin)['desired'])")
    RUNNING=$(echo "$INFO" | python3 -c "import sys,json; print(json.load(sys.stdin)['running'])")
    STATUS=$(echo "$INFO" | python3 -c "import sys,json; print(json.load(sys.stdin)['status'])")

    if [ "$RUNNING" = "$DESIRED" ] && [ "$STATUS" = "ACTIVE" ]; then
      printf "%-22s %-10s ${GREEN}%-10s${NC} ${GREEN}%-12s${NC}\n" "$svc" "$DESIRED" "$RUNNING" "$STATUS"
    else
      printf "%-22s %-10s ${RED}%-10s${NC} ${YELLOW}%-12s${NC}\n" "$svc" "$DESIRED" "$RUNNING" "$STATUS"
    fi
  done

  echo ""

  # Show ALB DNS
  ALB_DNS=$(aws cloudformation describe-stacks \
    --stack-name "A2TW-${ENV_NAME}-ECS" \
    --query 'Stacks[0].Outputs[?OutputKey==`AlbDnsName`].OutputValue' \
    --output text \
    --region "$AWS_REGION" 2>/dev/null || echo "N/A")
  echo -e "ALB DNS: ${GREEN}${ALB_DNS}${NC}"
}

cmd_logs() {
  SVC="${2:-identity}"
  echo "Tailing logs for $SVC..."
  aws logs tail "/ecs/a2tw-${ENV_NAME}/${SVC}" --follow --since 5m --region "$AWS_REGION"
}

cmd_all() {
  cmd_build
  cmd_deploy
  cmd_status
}

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

case "${1:-all}" in
  build)  cmd_build ;;
  deploy) cmd_deploy ;;
  status) cmd_status ;;
  logs)   cmd_logs "$@" ;;
  all)    cmd_all ;;
  *)
    echo "Usage: $0 [build|deploy|status|logs <service>|all]"
    echo ""
    echo "Commands:"
    echo "  build   - Trigger CodeBuild to build Docker images"
    echo "  deploy  - Force new deployment on all ECS services"
    echo "  status  - Show current ECS service status"
    echo "  logs    - Tail CloudWatch logs for a service"
    echo "  all     - Build + deploy + status (default)"
    exit 1
    ;;
esac
