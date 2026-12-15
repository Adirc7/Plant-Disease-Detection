#!/usr/bin/env bash
# One-time AWS setup for the Leaf Disease Check app. Run it in AWS CloudShell (or anywhere with the AWS CLI v2):
#     bash aws_setup_dynamodb.sh
# Safe to run again: existing resources are kept and settings are refreshed.
#
# It creates:
#   1. DynamoDB table (on-demand billing) + index for "newest predictions first"
#   2. Vercel registered as an OpenID Connect identity provider -> no AWS keys are stored anywhere
#   3. IAM role that ONLY this Vercel project (production + preview) can use, allowed ONLY on this one table
set -euo pipefail

REGION="${REGION:-ap-southeast-2}"                         # Sydney: allowed by this AWS account; Vercel runs in syd1 (vercel.json)
TABLE="${TABLE:-plant-disease-predictions}"
TEAM="${TEAM:-adithya-bandaras-projects-a0f7f30e}"         # Vercel team slug (from the Vercel URL)
PROJECT="${PROJECT:-plant-disease-detection}"               # Vercel project name
ROLE="${ROLE:-plant-disease-vercel}"

ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
ISSUER="oidc.vercel.com/$TEAM"
AUDIENCE="https://vercel.com/$TEAM"
echo "AWS account $ACCOUNT, region $REGION"

# 1. DynamoDB table -------------------------------------------------------------------------------
if aws dynamodb describe-table --region "$REGION" --table-name "$TABLE" >/dev/null 2>&1; then
  echo "[1/3] Table $TABLE already exists"
else
  aws dynamodb create-table --region "$REGION" --table-name "$TABLE" \
    --billing-mode PAY_PER_REQUEST \
    --attribute-definitions AttributeName=id,AttributeType=S AttributeName=gsi_pk,AttributeType=S \
                            AttributeName=created_at,AttributeType=S \
    --key-schema AttributeName=id,KeyType=HASH \
    --global-secondary-indexes '[{"IndexName":"by_created_at","KeySchema":[{"AttributeName":"gsi_pk","KeyType":"HASH"},{"AttributeName":"created_at","KeyType":"RANGE"}],"Projection":{"ProjectionType":"ALL"}}]' \
    --tags Key=project,Value=leaf-disease-check >/dev/null
  aws dynamodb wait table-exists --region "$REGION" --table-name "$TABLE"
  echo "[1/3] Created table $TABLE"
fi

# 2. Trust Vercel's OIDC tokens -------------------------------------------------------------------
PROVIDER_ARN="arn:aws:iam::$ACCOUNT:oidc-provider/$ISSUER"
if aws iam get-open-id-connect-provider --open-id-connect-provider-arn "$PROVIDER_ARN" >/dev/null 2>&1; then
  echo "[2/3] Vercel identity provider already registered"
else
  aws iam create-open-id-connect-provider --url "https://$ISSUER" --client-id-list "$AUDIENCE" >/dev/null
  echo "[2/3] Registered Vercel ($ISSUER) as identity provider"
fi

# 3. Role for the app: who may use it (trust policy) and what it may do (permissions) ---------------
TRUST=$(cat <<EOF
{"Version": "2012-10-17", "Statement": [{
  "Effect": "Allow",
  "Principal": {"Federated": "$PROVIDER_ARN"},
  "Action": "sts:AssumeRoleWithWebIdentity",
  "Condition": {"StringEquals": {
    "$ISSUER:aud": "$AUDIENCE",
    "$ISSUER:sub": ["owner:$TEAM:project:$PROJECT:environment:production",
                    "owner:$TEAM:project:$PROJECT:environment:preview"]}}}]}
EOF
)
POLICY=$(cat <<EOF
{"Version": "2012-10-17", "Statement": [{
  "Effect": "Allow",
  "Action": ["dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:GetItem", "dynamodb:Query",
             "dynamodb:Scan", "dynamodb:DescribeTable"],
  "Resource": ["arn:aws:dynamodb:$REGION:$ACCOUNT:table/$TABLE",
               "arn:aws:dynamodb:$REGION:$ACCOUNT:table/$TABLE/index/*"]}]}
EOF
)
if aws iam get-role --role-name "$ROLE" >/dev/null 2>&1; then
  aws iam update-assume-role-policy --role-name "$ROLE" --policy-document "$TRUST"
  echo "[3/3] Updated role $ROLE"
else
  aws iam create-role --role-name "$ROLE" --assume-role-policy-document "$TRUST" \
    --description "Leaf Disease Check on Vercel: read/write the predictions table" >/dev/null
  echo "[3/3] Created role $ROLE"
fi
aws iam put-role-policy --role-name "$ROLE" --policy-name dynamodb-predictions --policy-document "$POLICY"
ROLE_ARN=$(aws iam get-role --role-name "$ROLE" --query Role.Arn --output text)

cat <<EOF

Done. Add these three values in Vercel -> project -> Settings -> Environment Variables
(none of them is a secret), then redeploy:

  DYNAMODB_TABLE   = $TABLE
  DYNAMODB_REGION  = $REGION
  AWS_ROLE_ARN     = $ROLE_ARN
EOF
