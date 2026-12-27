# Offline tests (mocked AWS provider, plan only):  terraform init -backend=false && terraform test

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = {
      account_id = "123456789012"
    }
  }
  mock_data "aws_iam_policy_document" {
    defaults = {
      json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}"
    }
  }
}

variables {
  owner             = "tester"
  github_repository = "someone/gatekube"
  budget_email      = "alerts@example.com"
}

run "budgets_ignore_credits_and_alert_at_50_80_100" {
  command = plan

  assert {
    condition     = aws_budgets_budget.monthly.cost_types[0].include_credit == false && aws_budgets_budget.project_total.cost_types[0].include_credit == false
    error_message = "Budgets must exclude credits."
  }

  assert {
    condition     = aws_budgets_budget.monthly.cost_types[0].include_refund == false
    error_message = "Budgets must exclude refunds."
  }

  assert {
    condition     = toset([for n in aws_budgets_budget.monthly.notification : n.threshold if n.notification_type == "ACTUAL"]) == toset([50, 80, 100])
    error_message = "Monthly budget needs ACTUAL alerts at 50, 80 and 100 percent."
  }

  assert {
    condition     = aws_budgets_budget.project_total.limit_amount == "30.00"
    error_message = "Project total budget must be 30 USD."
  }
}

run "trust_is_limited_to_repo_environments" {
  command = plan

  assert {
    condition = local.github_subjects == [
      "repo:someone/gatekube:environment:aws",
      "repo:someone/gatekube:environment:aws-cleanup",
    ]
    error_message = "OIDC trust must name only this repository's aws environments."
  }
}

run "budget_over_30_rejected" {
  command = plan
  variables {
    budget_total_limit_usd = 50
  }
  expect_failures = [var.budget_total_limit_usd]
}

run "region_outside_india_rejected" {
  command = plan
  variables {
    region = "eu-west-1"
  }
  expect_failures = [var.region]
}
