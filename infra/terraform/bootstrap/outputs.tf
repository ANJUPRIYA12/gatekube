output "state_bucket" {
  description = "Put this in the GitHub repository variable TF_STATE_BUCKET."
  value       = aws_s3_bucket.state.bucket
}

output "deploy_role_arn" {
  description = "Put this in the GitHub repository variable AWS_DEPLOY_ROLE_ARN."
  value       = aws_iam_role.deploy.arn
}

output "budget_names" {
  value = [aws_budgets_budget.monthly.name, aws_budgets_budget.project_total.name]
}
