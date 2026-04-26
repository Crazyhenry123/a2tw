#!/usr/bin/env bash
# One-time bootstrap for the a2tw-tool-lambda-build CodeBuild project.
#
# Usage:
#   services/deployment/codebuild/bootstrap-tool-lambda-codebuild.sh \
#       <aws_account_id> <region> <source_bucket>
#
# Creates / updates:
#   - IAM role   a2tw-tool-lambda-codebuild-role   (CodeBuild + lambda:Create/Update + s3:Get/Put + logs)
#   - IAM role   a2tw-dept-tool-execution-role     (Lambda runtime exec role, minimal)
#   - CodeBuild  a2tw-tool-lambda-build            (uses tool-lambda-buildspec.yml)
#
# DOES NOT auto-run. Read + tailor the policies before invoking.
# Relies on aws-cli v2 + jq.

set -euo pipefail

if [[ $# -ne 3 ]]; then
  echo "usage: $0 <aws_account_id> <region> <source_bucket>" >&2
  exit 64
fi

ACCOUNT_ID="$1"
REGION="$2"
SOURCE_BUCKET="$3"

CB_ROLE=a2tw-tool-lambda-codebuild-role
EXEC_ROLE=a2tw-dept-tool-execution-role
PROJECT=a2tw-tool-lambda-build
BUILDSPEC_PATH="services/deployment/codebuild/tool-lambda-buildspec.yml"

if [[ ! -f "$BUILDSPEC_PATH" ]]; then
  echo "error: run this script from the repo root (missing $BUILDSPEC_PATH)" >&2
  exit 2
fi

TRUST_CB=$(cat <<EOF
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": {"Service": "codebuild.amazonaws.com"},
    "Action": "sts:AssumeRole"
  }]
}
EOF
)

CB_POLICY=$(cat <<EOF
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"],
      "Resource": "arn:aws:logs:${REGION}:${ACCOUNT_ID}:log-group:/aws/codebuild/${PROJECT}*"
    },
    {
      "Sid": "ReadToolArtifactsOnly",
      "Effect": "Allow",
      "Action": ["s3:GetObject"],
      "Resource": "arn:aws:s3:::${SOURCE_BUCKET}/tool-artifacts/*"
    },
    {
      "Sid": "ReadWriteToolBuilds",
      "Effect": "Allow",
      "Action": ["s3:PutObject", "s3:GetObject"],
      "Resource": "arn:aws:s3:::${SOURCE_BUCKET}/tool-builds/*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "lambda:GetFunction",
        "lambda:CreateFunction",
        "lambda:UpdateFunctionCode",
        "lambda:UpdateFunctionConfiguration",
        "lambda:TagResource",
        "lambda:PublishVersion",
        "lambda:GetFunctionConfiguration"
      ],
      "Resource": "arn:aws:lambda:${REGION}:${ACCOUNT_ID}:function:a2tw-dept-tool-*"
    },
    {
      "Effect": "Allow",
      "Action": ["iam:PassRole"],
      "Resource": "arn:aws:iam::${ACCOUNT_ID}:role/${EXEC_ROLE}"
    }
  ]
}
EOF
)

TRUST_LAMBDA=$(cat <<EOF
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": {"Service": "lambda.amazonaws.com"},
    "Action": "sts:AssumeRole"
  }]
}
EOF
)

EXEC_POLICY=$(cat <<EOF
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Action": ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"],
    "Resource": "arn:aws:logs:${REGION}:${ACCOUNT_ID}:log-group:/aws/lambda/a2tw-dept-tool-*"
  }]
}
EOF
)

create_role() {
  local role="$1" trust="$2" policy="$3" policy_name="$4"
  if aws iam get-role --role-name "$role" >/dev/null 2>&1; then
    echo "[iam] role $role exists; updating trust + inline policy"
    aws iam update-assume-role-policy --role-name "$role" --policy-document "$trust" >/dev/null
  else
    echo "[iam] creating role $role"
    aws iam create-role --role-name "$role" --assume-role-policy-document "$trust" >/dev/null
  fi
  aws iam put-role-policy --role-name "$role" --policy-name "$policy_name" --policy-document "$policy"
}

create_role "$CB_ROLE"   "$TRUST_CB"     "$CB_POLICY"   "${CB_ROLE}-inline"
create_role "$EXEC_ROLE" "$TRUST_LAMBDA" "$EXEC_POLICY" "${EXEC_ROLE}-inline"

# Wait for IAM propagation. AWS recommends 10-15s for global propagation;
# 12s is the conservative middle.
sleep 12

CB_ROLE_ARN="arn:aws:iam::${ACCOUNT_ID}:role/${CB_ROLE}"
BUILDSPEC_BODY=$(cat "$BUILDSPEC_PATH")

PROJECT_JSON=$(jq -n \
  --arg name       "$PROJECT" \
  --arg buildspec  "$BUILDSPEC_BODY" \
  --arg role       "$CB_ROLE_ARN" \
  --arg bucket     "$SOURCE_BUCKET" \
  '{
    name: $name,
    source: {type: "S3", location: ($bucket + "/tool-artifacts/"), buildspec: $buildspec},
    artifacts: {type: "NO_ARTIFACTS"},
    environment: {
      type: "LINUX_CONTAINER",
      image: "aws/codebuild/standard:7.0",
      computeType: "BUILD_GENERAL1_SMALL",
      privilegedMode: false
    },
    serviceRole: $role,
    timeoutInMinutes: 20,
    queuedTimeoutInMinutes: 30
  }')

# aws-cli's `file:///dev/stdin` doesn't reliably parse streamed JSON on
# macOS, so write to a real tempfile instead.
PROJECT_JSON_FILE=$(mktemp /tmp/a2tw-tool-lambda-codebuild.XXXXXX.json)
trap 'rm -f "$PROJECT_JSON_FILE"' EXIT
echo "$PROJECT_JSON" > "$PROJECT_JSON_FILE"

if aws codebuild batch-get-projects --names "$PROJECT" --query 'projects[0].name' --output text 2>/dev/null | grep -q "$PROJECT"; then
  echo "[codebuild] updating project $PROJECT"
  aws codebuild update-project --cli-input-json "file://$PROJECT_JSON_FILE" >/dev/null
else
  echo "[codebuild] creating project $PROJECT"
  aws codebuild create-project --cli-input-json "file://$PROJECT_JSON_FILE" >/dev/null
fi

echo "---"
echo "Set these env vars on the deployment service:"
echo "  A2TW_TOOL_LAMBDA_EXECUTION_ROLE_ARN=arn:aws:iam::${ACCOUNT_ID}:role/${EXEC_ROLE}"
echo "  A2TW_TOOL_LAMBDA_BUILD_OUTPUT_BUCKET=${SOURCE_BUCKET}"
echo "  A2TW_ORG_AWS_ACCOUNT_IDS=${ACCOUNT_ID}"
echo "  A2TW_TOOL_CODER_BUCKET=${SOURCE_BUCKET}          (for system_generator)"
