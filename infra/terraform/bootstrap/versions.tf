# Bootstrap: applied ONCE, by hand, with the user's own admin credentials (see docs/aws.md).
# Local state on purpose: this stack creates the remote-state bucket itself.
# Versions checked 2026-12-26 on releases.hashicorp.com (terraform 1.17.3, aws provider 6.75.0).
terraform {
  required_version = ">= 1.10, < 2.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      project = "gatekube"
      owner   = var.owner
      stack   = "bootstrap"
    }
  }
}
