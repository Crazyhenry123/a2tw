#!/usr/bin/env bash
# =============================================================================
# Agent2TheWorld — Bootstrap AWS Dev Environment
#
# This script deploys all CDK stacks needed for the dev environment.
# Run once to set up infrastructure, then use deploy-dev.sh for code deploys.
#
# Prerequisites:
#   1. AWS CLI configured: aws sts get-caller-identity
#   2. CDK bootstrapped: cd cdk && npx cdk bootstrap
#   3. Node.js 18+ installed
#
# Usage: ./scripts/bootstrap-aws.sh [envName] [githubOwner] [githubRepo]
# =============================================================================

set -euo pipefail

ENV_NAME="${1:-dev}"
GITHUB_OWNER="${2:-your-org}"
GITHUB_REPO="${3:-agent2theWorld}"
CDK_DIR="$(cd "$(dirname "$0")/../../agent2theworld/cdk" 2>/dev/null || cd "$(dirname "$0")/../cdk" 2>/dev/null && pwd)"

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

echo -e "${YELLOW}=== Agent2TheWorld AWS Bootstrap ===${NC}"
echo "Environment: $ENV_NAME"
echo "CDK Directory: $CDK_DIR"
echo "GitHub: $GITHUB_OWNER/$GITHUB_REPO"
echo ""

# Verify AWS credentials
echo "Checking AWS credentials..."
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
REGION=$(aws configure get region || echo "us-west-2")
echo -e "Account: ${GREEN}$ACCOUNT${NC}, Region: ${GREEN}$REGION${NC}"
echo ""

# Navigate to CDK directory
cd "$CDK_DIR"

# Install dependencies if needed
if [ ! -d "node_modules" ] || [ "package.json" -nt "node_modules" ]; then
  echo "Installing CDK dependencies..."
  npm install
fi

# Build TypeScript
echo "Building CDK..."
npm run build

# Bootstrap CDK (idempotent)
echo "Bootstrapping CDK..."
npx cdk bootstrap "aws://$ACCOUNT/$REGION"

# Deploy stacks in dependency order
echo ""
echo -e "${YELLOW}Deploying infrastructure stacks...${NC}"
echo "This will take 15-25 minutes on first run."
echo ""

# Phase 1: Foundation (already exists, but deploy to ensure consistency)
echo "--- Phase 1: Networking + Security ---"
npx cdk deploy Agent2TheWorld-Networking Agent2TheWorld-Security \
  --require-approval never \
  --context envName="$ENV_NAME"

# Phase 2: ECR + Database
echo ""
echo "--- Phase 2: ECR + Database ---"
npx cdk deploy "A2TW-${ENV_NAME}-ECR" "A2TW-${ENV_NAME}-Database" \
  --require-approval never \
  --context envName="$ENV_NAME" \
  --context githubOwner="$GITHUB_OWNER" \
  --context githubRepo="$GITHUB_REPO"

# Phase 3: CodeBuild (needs ECR)
echo ""
echo "--- Phase 3: CodeBuild ---"
npx cdk deploy "A2TW-${ENV_NAME}-CodeBuild" \
  --require-approval never \
  --context envName="$ENV_NAME" \
  --context githubOwner="$GITHUB_OWNER" \
  --context githubRepo="$GITHUB_REPO"

# Phase 4: ECS (needs ECR + Database)
echo ""
echo "--- Phase 4: ECS Fargate ---"
npx cdk deploy "A2TW-${ENV_NAME}-ECS" \
  --require-approval never \
  --context envName="$ENV_NAME" \
  --context githubOwner="$GITHUB_OWNER" \
  --context githubRepo="$GITHUB_REPO"

# Phase 5: Monitoring
echo ""
echo "--- Phase 5: Monitoring ---"
npx cdk deploy "A2TW-${ENV_NAME}-Monitoring" \
  --require-approval never \
  --context envName="$ENV_NAME" \
  --context githubOwner="$GITHUB_OWNER" \
  --context githubRepo="$GITHUB_REPO"

# Run DB init
echo ""
echo -e "${YELLOW}Initializing database schemas...${NC}"
echo "NOTE: You need to run init-schemas.sql against the Aurora cluster."
echo "Get the endpoint from CDK output above, then run:"
echo "  psql -h <aurora-endpoint> -U <username> -d agent2theworld -f scripts/init-schemas.sql"
echo "  (Credentials are in AWS Secrets Manager)"

echo ""
echo -e "${GREEN}=== Bootstrap Complete ===${NC}"
echo ""
echo "Next steps:"
echo "  1. Push code to trigger CodeBuild, or run: ./scripts/deploy-dev.sh build"
echo "  2. Deploy to ECS: ./scripts/deploy-dev.sh deploy"
echo "  3. Check status: ./scripts/deploy-dev.sh status"
echo ""

# Print key outputs
ALB_DNS=$(aws cloudformation describe-stacks \
  --stack-name "A2TW-${ENV_NAME}-ECS" \
  --query 'Stacks[0].Outputs[?OutputKey==`AlbDnsName`].OutputValue' \
  --output text 2>/dev/null || echo "pending first deployment")
echo -e "ALB Endpoint: ${GREEN}http://${ALB_DNS}${NC}"
echo -e "Dashboard:    ${GREEN}https://${REGION}.console.aws.amazon.com/cloudwatch/home#dashboards:name=a2tw-${ENV_NAME}${NC}"
