#!/usr/bin/env bash
# Offline checks for both Terraform stacks: fmt, init (no backend), validate, test (mocked AWS).
# Needs no AWS credentials and creates nothing. Needs registry.terraform.io + github.com access.
set -euo pipefail
cd "$(dirname "$0")/../infra/terraform"
terraform fmt -check -recursive
for stack in bootstrap cluster; do
  echo "== $stack"
  (cd "$stack" && terraform init -backend=false -input=false >/dev/null && terraform validate && terraform test)
done
