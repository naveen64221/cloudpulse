#!/usr/bin/env bash
# Run the checker right now instead of waiting for the 5-minute schedule.
#   bash scripts/run-check.sh
set -euo pipefail
fn="${1:-cloudpulse-checker}"
out="$(mktemp)"
aws lambda invoke --region "${AWS_REGION:-us-east-1}" --function-name "$fn" "$out" >/dev/null
cat "$out" | tr -d '\r'
echo
rm -f "$out"
