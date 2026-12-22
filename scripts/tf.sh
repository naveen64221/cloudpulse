#!/usr/bin/env bash
# Run Terraform with the short-lived credentials from `aws login`.
#   bash scripts/tf.sh init | plan | apply | destroy | output ...
# Terraform cannot always read `aws login` sessions directly, so we export the
# current temporary keys into this one process only (they expire in ~15 min and
# are never written to a file).
set -euo pipefail
cd "$(dirname "$0")/../infra"

creds="$(aws configure export-credentials --format env 2>/dev/null | tr -d '\r')" || {
  echo "Not logged in to AWS. Run:  aws login --region us-east-1" >&2
  exit 1
}
eval "$creds"
export AWS_REGION="${AWS_REGION:-us-east-1}"

exec terraform "$@"
