#!/bin/bash
# LocalStack initialization script for Agent2TheWorld
# Creates S3 buckets, EventBridge bus, SQS queues, and DynamoDB tables

set -e

echo "=== Initializing LocalStack resources ==="

# S3 Buckets
echo "Creating S3 buckets..."
awslocal s3 mb s3://a2tw-artifacts 2>/dev/null || true
awslocal s3 mb s3://a2tw-avatars 2>/dev/null || true
awslocal s3 mb s3://a2tw-proposals 2>/dev/null || true

# EventBridge
echo "Creating EventBridge event bus..."
awslocal events create-event-bus --name a2tw-events 2>/dev/null || true

# SQS Queues
echo "Creating SQS queues..."
awslocal sqs create-queue --queue-name a2tw-build-requests 2>/dev/null || true
awslocal sqs create-queue --queue-name a2tw-scan-requests 2>/dev/null || true
awslocal sqs create-queue --queue-name a2tw-notifications 2>/dev/null || true

# KMS Key
echo "Creating KMS key..."
awslocal kms create-key --description "a2tw-credential-key" 2>/dev/null || true

echo "=== LocalStack initialization complete ==="
