# Offline tests: mocked AWS provider, `terraform test` runs plan only. No credentials, no cost.
#   terraform init -backend=false && terraform test

mock_provider "aws" {
  mock_data "aws_iam_policy_document" {
    defaults = {
      json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}"
    }
  }
  mock_data "aws_caller_identity" {
    defaults = {
      account_id = "123456789012"
      arn        = "arn:aws:iam::123456789012:role/gatekube-github-deploy"
    }
  }
  mock_data "aws_iam_session_context" {
    defaults = {
      issuer_arn = "arn:aws:iam::123456789012:role/gatekube-github-deploy"
    }
  }
  mock_data "aws_partition" {
    defaults = {
      partition  = "aws"
      dns_suffix = "amazonaws.com"
    }
  }
  override_data {
    target = data.aws_availability_zones.available
    values = {
      names = ["ap-south-2a", "ap-south-2b", "ap-south-2c"]
    }
  }
}
mock_provider "tls" {}
mock_provider "time" {}

variables {
  region             = "ap-south-2"
  session_id         = "test1"
  session_expires_at = "2027-01-10T14:00:00Z"
  owner              = "tester"
}

run "two_fixed_m7i_flex_nodes_and_no_nat" {
  command = plan

  assert {
    condition     = length(module.vpc.natgw_ids) == 0
    error_message = "No NAT gateway may be created."
  }

  assert {
    condition     = length(module.vpc.private_subnets) == 0 && length(module.vpc.public_subnets) == 2
    error_message = "Expected exactly two public subnets and no private subnets."
  }

  assert {
    condition     = output.node_group_scaling == "min=2 max=2 desired=2 type=m7i-flex.large"
    error_message = "Node group must be fixed at 2 x m7i-flex.large."
  }

  assert {
    condition     = module.eks.kms_key_arn == null && module.eks.cloudwatch_log_group_name == null
    error_message = "No KMS key and no CloudWatch log group (both cost money)."
  }

  assert {
    condition     = local.tags["session-expires-at"] == "2027-01-10T14:00:00Z" && local.tags.project == "gatekube"
    error_message = "Session tags missing."
  }
}

run "rejects_other_regions" {
  command = plan
  variables {
    region = "us-east-1"
  }
  expect_failures = [var.region]
}

run "rejects_other_instance_types" {
  command = plan
  variables {
    node_instance_type = "m7i.large"
  }
  expect_failures = [var.node_instance_type]
}

run "rejects_more_nodes" {
  command = plan
  variables {
    node_count = 3
  }
  expect_failures = [var.node_count]
}

run "mumbai_fallback_is_allowed" {
  command = plan
  variables {
    region = "ap-south-1"
  }
  override_data {
    target = data.aws_availability_zones.available
    values = {
      names = ["ap-south-1a", "ap-south-1b"]
    }
  }
}
