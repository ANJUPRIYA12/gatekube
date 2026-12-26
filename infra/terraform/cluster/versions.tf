# One 4-hour demo session = one apply + one destroy of this stack (docs/decisions/0041).
# Versions checked 2026-12-26: terraform 1.17.3 and providers on releases.hashicorp.com,
# module tags via `git ls-remote` on github.com (registry.terraform.io was unreachable).
terraform {
  required_version = ">= 1.10, < 2.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
    tls = {
      source  = "hashicorp/tls"
      version = "~> 4.4"
    }
    time = {
      source  = "hashicorp/time"
      version = "~> 0.14"
    }
  }

  # Partial config: bucket/key/region are passed with -backend-config by the workflow.
  backend "s3" {
    use_lockfile = true
    encrypt      = true
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = local.tags
  }
}
