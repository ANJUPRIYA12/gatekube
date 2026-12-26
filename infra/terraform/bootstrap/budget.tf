# Created FIRST (brief: "Create a budget alert first, set to ignore credits").
# Apply it alone before anything else:  terraform apply -target=aws_budgets_budget.monthly -target=aws_budgets_budget.project_total
#
# include_credit = false makes the budget measure what usage would cost *before* the free-plan
# credits are applied, so the alert fires on real consumption even while credits pay the bill.
# Budgets without actions cost $0.00 (AWS Price List, AWSBudgets offer, checked 2026-12-26).

locals {
  budget_cost_types = {
    include_credit             = false
    include_refund             = false
    include_discount           = true
    include_other_subscription = true
    include_recurring          = true
    include_subscription       = true
    include_support            = true
    include_tax                = true
    include_upfront            = true
    use_amortized              = false
    use_blended                = false
  }
}

resource "aws_budgets_budget" "monthly" {
  name              = "gatekube-monthly"
  budget_type       = "COST"
  limit_amount      = format("%.2f", var.budget_monthly_limit_usd)
  limit_unit        = "USD"
  time_unit         = "MONTHLY"
  time_period_start = "${var.budget_start}_00:00"

  cost_types {
    include_credit             = local.budget_cost_types.include_credit
    include_refund             = local.budget_cost_types.include_refund
    include_discount           = local.budget_cost_types.include_discount
    include_other_subscription = local.budget_cost_types.include_other_subscription
    include_recurring          = local.budget_cost_types.include_recurring
    include_subscription       = local.budget_cost_types.include_subscription
    include_support            = local.budget_cost_types.include_support
    include_tax                = local.budget_cost_types.include_tax
    include_upfront            = local.budget_cost_types.include_upfront
    use_amortized              = local.budget_cost_types.use_amortized
    use_blended                = local.budget_cost_types.use_blended
  }

  dynamic "notification" {
    for_each = [50, 80, 100]
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = "ACTUAL"
      subscriber_email_addresses = [var.budget_email]
    }
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.budget_email]
  }
}

# Whole-project tracker: one budget period covering the life of the credits.
# UNVERIFIED: how AWS Budgets treats an ANNUALLY budget whose period is set with an explicit
# end date (docs.aws.amazon.com was unreachable when this was written). The monthly budget
# above is the primary alarm; check this one in the console after apply (docs/aws.md step 2).
resource "aws_budgets_budget" "project_total" {
  name              = "gatekube-project-total"
  budget_type       = "COST"
  limit_amount      = format("%.2f", var.budget_total_limit_usd)
  limit_unit        = "USD"
  time_unit         = "ANNUALLY"
  time_period_start = "${var.budget_start}_00:00"
  time_period_end   = "${var.budget_end}_00:00"

  cost_types {
    include_credit             = local.budget_cost_types.include_credit
    include_refund             = local.budget_cost_types.include_refund
    include_discount           = local.budget_cost_types.include_discount
    include_other_subscription = local.budget_cost_types.include_other_subscription
    include_recurring          = local.budget_cost_types.include_recurring
    include_subscription       = local.budget_cost_types.include_subscription
    include_support            = local.budget_cost_types.include_support
    include_tax                = local.budget_cost_types.include_tax
    include_upfront            = local.budget_cost_types.include_upfront
    use_amortized              = local.budget_cost_types.use_amortized
    use_blended                = local.budget_cost_types.use_blended
  }

  dynamic "notification" {
    for_each = [50, 80, 100]
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = "ACTUAL"
      subscriber_email_addresses = [var.budget_email]
    }
  }
}
